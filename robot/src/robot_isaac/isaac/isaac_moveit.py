"""Isaac Sim 6.2 장면: 우리 로봇 URDF + 공장 월드(SDF) + ros2_control + 스트리밍.

ros2_control 의 ControllerManager 는 Isaac 안에서 돈다.

Isaac Sim 컨테이너 안에서 실행한다 (scripts/isaac_up.sh 가 컨테이너를 만든다).
  ./python.sh /tmp/robot/isaac_moveit.py --headless
VM 쪽에서 launch/moveit_isaac.launch.py 를 띄우면 MoveIt 궤적이 이 팔을 움직인다.
관절 게인은 명령을 거의 그대로 따라가게 둔 값이다 (실물 게인 아님, Docs/SIMULATOR.md 6장).
"""

# Isaac Sim 모듈은 SimulationApp 을 만든 뒤에만 import 할 수 있다
# ruff: noqa: E402

import argparse
import math
import os
import shutil
import sys
import xml.etree.ElementTree as ET

from isaacsim import SimulationApp

parser = argparse.ArgumentParser()
parser.add_argument("--headless", action="store_true")
parser.add_argument("--root", default="/tmp/robot", help="URDF·메쉬·컨트롤러 YAML이 있는 폴더")
parser.add_argument(
    "--world",
    default="robot_description/worlds/factory.sdf",
    help="월드 SDF (--root 기준 상대 경로 가능, 빈 문자열이면 월드 없이 로봇만)",
)
parser.add_argument(
    "--public-ip",
    default=os.environ.get("ISAAC_PUBLIC_IP", ""),
    help="스트리밍 클라이언트가 접속할 VM 주소 (예: Tailscale IP, 비우면 Isaac 기본값)",
)
parser.add_argument("--joint-stiffness", type=float, help="팔 관절 강성 (기본 JOINT_STIFFNESS)")
parser.add_argument("--joint-damping", type=float, help="팔 관절 감쇠 (기본 JOINT_DAMPING)")
parser.add_argument(
    "--spawn",
    default=os.environ.get("ISAAC_SPAWN", ""),
    help="로봇 시작 자세 'x,y,yaw' (월드 m, rad). 비우면 월드 원점",
)
parser.add_argument(
    "--side-camera",
    action="store_true",
    default=os.environ.get("ISAAC_SIDE_CAMERA", "") == "1",
    help="조종 화면용 측면 카메라 /sim/side_view/image_raw (렌더 부하가 늘어 기본은 끔)",
)
parser.add_argument(
    "--render-hz",
    type=float,
    default=float(os.environ.get("ISAAC_RENDER_HZ", "0") or 0),
    help="⚠️ 실험: 앱 갱신(렌더) 주기 [Hz]. 0 이면 기본 (물리와 같은 60 Hz). "
    "OnPlaybackTick 그래프(ros2_control·차체 구동·/clock·센서)도 이 주기로 돈다",
)
args, _ = parser.parse_known_args()
simulation_app = SimulationApp({"headless": args.headless, "hide_ui": False})

import isaacsim.core.experimental.utils.app as app_utils

if args.headless:
    simulation_app.set_setting("/app/window/drawMouse", True)
    if args.public_ip:
        # 영상(UDP)을 받을 주소. 이 값이 클라이언트에서 닿지 않으면 접속은 돼도 화면이 검다
        simulation_app.set_setting("/app/livestream/publicEndpointAddress", args.public_ip)
    app_utils.enable_extension("omni.kit.livestream.app")
app_utils.enable_extension("isaacsim.ros2.core")
app_utils.enable_extension("isaacsim.ros2.bridge")
app_utils.enable_extension("isaacsim.ros2.control")
# ROS 2 Simulation Interfaces 표준 서비스 (/get_entity_state·/set_entity_state 등). auto_demo 가
# 녹화 전에 볼트·태양광을 옮길 때 쓴다 (scene:=true)
app_utils.enable_extension("isaacsim.ros2.sim_control")
app_utils.enable_extension("isaacsim.asset.importer.urdf")
simulation_app.update()

import carb
import isaacsim.core.experimental.utils.stage as stage_utils
import omni.graph.core as og
import usdrt.Sdf
from isaacsim.asset.importer.urdf import URDFImporter, URDFImporterConfig
from isaacsim.core.experimental.objects import DistantLight, DomeLight, GroundPlane
from isaacsim.core.rendering_manager import RenderingManager, ViewportManager
from isaacsim.core.simulation_manager import SimulationManager
from pxr import Gf, PhysxSchema, Usd, UsdGeom, UsdPhysics, UsdShade
from sdf_world import add_world

URDF = os.path.join(args.root, "mobile_manipulator.urdf")
USD_DIR = os.path.join(args.root, "usd")
CONTROLLER_YAML = os.path.join(args.root, "ros2_controllers.yaml")
ROBOT_PRIM = "/World/mobile_manipulator"
# 실물 측정 전까지는 명령을 거의 그대로 따라가게 둔다 (Docs/SIMULATOR.md 6장).
# 10/30 plan_check 끝 오차 최대: 100/10 30.8 mrad, 1000/10 2.2, 1000/40 10.6, 10000/100 2.1
JOINT_STIFFNESS = 1000.0
JOINT_DAMPING = 10.0
# STS3215 C018(12V) 무부하 속도 0.222 s/60° ≈ 4.7 rad/s (Gazebo cmd_max 와 같은 값)
ARM_JOINTS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper")
ARM_MAX_VELOCITY = 4.7  # [rad/s]

# 차체 주행. 실기는 /cmd_vel → base_bridge → base_fw 이고,
# 여기서는 Isaac 그래프가 대신한다.
# 치수는 robot_description/urdf/base.xacro 의 실물 CAD 값.
# ⚠️ 임시값: 나머지는 실기 robot.yaml 이 없어 고른 값 (README 확인 필요 목록)
WHEEL_JOINTS = ("left_wheel_joint", "right_wheel_joint")
WHEEL_RADIUS = 0.03375  # [m]
WHEEL_SEPARATION = 0.247  # [m]
BASE_MAX_LINEAR = 0.3  # [m/s]
BASE_MAX_ANGULAR = 1.0  # [rad/s]
BASE_MAX_ACCEL = 0.5  # [m/s^2]
BASE_MAX_ANGULAR_ACCEL = 2.0  # [rad/s^2]
WHEEL_DAMPING = 100.0  # [N·m·s/rad] 바퀴 속도 추종 이득 (base_fw 속도 PI 루프 대신)
WHEEL_MAX_TORQUE = 2.0  # [N·m]
# 볼 캐스터 근사. 0 이면 정지 중에도 차체가 0.2 mm/s 로 밀렸다 (물리 주기·솔버로는 안 잡힘:
# 120 Hz·반복 32/4 1.9 mm/11 s, 240 Hz·64/8 0.5 mm). 10/30 0.01·0.02·0.05 모두 밀림 0,
# 회전 오도메트리 방향 오차가 1.31°·1.75°·2.85° 로 커져 가장 작은 0.01 을 쓴다
CASTER_FRICTION = 0.01
PHYSICS_DT = 1.0 / 60.0  # [s]

# LiDAR: CygLiDAR D1 2D 모드.
# Gazebo robot_gazebo/urdf/sensors.gazebo.xacro 와 같은 사양
LIDAR_FRAME = "lidar_link"  # 장착 위치는 URDF 에서 읽는다 (fixed_frame_offset)
LIDAR_STEP_DEG = 0.75
LIDAR_RANGE_M = (0.2, 8.0)
LIDAR_RATE_HZ = 15
# 센서 틱이 회전수와 같으면(15) 스캔이 세 번에 한 번 빠져 10 Hz 가 됐다.
# 2배(30)에서 15.00 Hz (10/30)
LIDAR_TICK_HZ = 2 * LIDAR_RATE_HZ
LIDAR_RANGE_ACCURACY_M = 0.01  # ⚠️ 가정 (Gazebo 잡음 표준편차와 같은 값, 실측 전)
ARTICULATION_SOLVER_ITERATIONS = (32, 1)  # (위치, 속도) PhysX 반복 횟수

# 손목 카메라: RealSense D405 컬러 대신. 실기 realsense2_camera 와 같은 토픽.
# 위치는 URDF wrist_camera_optical_frame (robot.urdf.xacro wrist_cam_*).
# 11/02 HW 조립 STL 로 정합해 확정
WRIST_CAMERA_PARENT = "wrist_link"
WRIST_CAMERA_FRAME = "wrist_camera_optical_frame"
# 공구(툴체인저·비트)가 붙는 강체.
# merge_fixed_joints 로 so101_gripper_link 가 주축 출력 링크에 합쳐진다
TOOL_LINK = "gripper_link"
WORLD_PRIM = "/World/factory"  # sdf_world.add_world 기본 root
WRIST_CAMERA_TOPIC = "wrist/color/image_raw"
WRIST_CAMERA_SIZE = (640, 480)  # #82 형식
# ⚠️ D405 사양 시야 87° × 58°(16:10 기준)의 가로값. 640×480(4:3)에서 실제 시야는 다를 수 있다.
# 실물 camera_info 의 fx 로 바꾼다: HFOV = 2·atan(640 / (2·fx))
WRIST_CAMERA_HFOV_DEG = 87.0
WRIST_CAMERA_CLIP_M = (0.03, 5.0)

# 측면 카메라 (조종 화면 보조, 시뮬 전용): 차체에 붙어 팔을 오른쪽 옆에서 본다.
# 녹화 대상이 아니다 (mm_connectivity recorder.yaml 토픽에 없음). 위치는 arm_base_link 기준 [m]
SIDE_CAMERA_TOPIC = "sim/side_view/image_raw"
SIDE_CAMERA_FRAME = "side_view_optical_frame"  # TF 없음 (보기 전용)
SIDE_CAMERA_SIZE = (480, 360)  # 보기 전용이라 작게 (렌더 부하)
SIDE_CAMERA_HFOV_DEG = 70.0
SIDE_CAMERA_EYE = (0.20, -0.80, 0.30)  # 팔 오른쪽 옆 조금 위
SIDE_CAMERA_TARGET = (0.20, 0.0, 0.10)  # 팔이 볼트에 닿는 앞쪽 공간
SIDE_CAMERA_FRAME_SKIP = 3  # 네 틱에 한 번 발행 (60 Hz 틱 → 약 15 Hz 시뮬 시간)


def import_robot() -> str:
    # 이전 결과가 있으면 가져오기 도구가 번호 붙은 새 폴더를 만들므로 지우고 시작한다
    shutil.rmtree(USD_DIR, ignore_errors=True)
    config = URDFImporterConfig()
    config.urdf_path = URDF
    config.usd_path = USD_DIR
    config.fix_base = False  # 차체는 바퀴로 주행한다
    # deck_link·ee_mount_link 에 inertial 이 없어, 합치지 않으면 팔이 아티큘레이션에서 끊긴다
    config.merge_fixed_joints = True
    config.override_joint_stiffness = args.joint_stiffness or JOINT_STIFFNESS
    config.override_joint_damping = args.joint_damping or JOINT_DAMPING
    return URDFImporter(config).import_urdf()


def limit_arm_velocity(stage) -> int:
    """팔 관절에 서보 최대 속도를 건다. PhysX 회전 관절의 단위는 deg/s 다."""
    count = 0
    for prim in stage.Traverse():
        if prim.GetName() in ARM_JOINTS and prim.IsA(UsdPhysics.RevoluteJoint):
            joint = PhysxSchema.PhysxJointAPI.Apply(prim)
            joint.CreateMaxJointVelocityAttr(math.degrees(ARM_MAX_VELOCITY))
            count += 1
    return count


def setup_wheels(stage) -> int:
    """바퀴 관절을 속도 구동으로 바꾼다 (위치 강성 0).

    가져오기 도구가 모든 관절에 팔 게인을 넣으므로 바퀴만 다시 설정한다.
    """
    count = 0
    for prim in stage.Traverse():
        if prim.GetName() in WHEEL_JOINTS and prim.IsA(UsdPhysics.RevoluteJoint):
            drive = UsdPhysics.DriveAPI.Apply(prim, "angular")
            drive.CreateStiffnessAttr().Set(0.0)
            # USD 회전 구동 이득은 도(deg) 단위다 (가져오기 도구도 10 → 0.1745 로 바꿔 넣는다)
            drive.CreateDampingAttr().Set(math.radians(WHEEL_DAMPING))
            drive.CreateMaxForceAttr().Set(WHEEL_MAX_TORQUE)
            count += 1
    return count


def slippery_casters(stage) -> int:
    """캐스터 충돌 형상에 마찰이 아주 작은 재질(CASTER_FRICTION)을 붙인다 (볼 캐스터 근사)."""
    material = UsdShade.Material.Define(stage, "/World/Physics/CasterMaterial")
    friction = UsdPhysics.MaterialAPI.Apply(material.GetPrim())
    friction.CreateStaticFrictionAttr(CASTER_FRICTION)
    friction.CreateDynamicFrictionAttr(CASTER_FRICTION)
    # 바닥 마찰과 평균을 내지 않고 작은 쪽을 쓴다
    PhysxSchema.PhysxMaterialAPI.Apply(material.GetPrim()).CreateFrictionCombineModeAttr("min")
    # merge_fixed_joints 로 캐스터 링크가 루트에 합쳐져 이름이 사라진다.
    # 로봇의 구 형상은 캐스터뿐이다
    count = 0
    for prim in Usd.PrimRange(stage.GetPrimAtPath(ROBOT_PRIM)):
        if prim.IsA(UsdGeom.Sphere) and prim.HasAPI(UsdPhysics.CollisionAPI):
            binding = UsdShade.MaterialBindingAPI.Apply(prim)
            binding.Bind(material, UsdShade.Tokens.weakerThanDescendants, "physics")
            count += 1
    return count


def add_lights() -> None:
    # USD 조명 기본 밝기(1)로는 화면이 거의 검다. 값은 보기 편한 정도로 고른 것 (Gazebo sun 대응)
    DomeLight("/World/DomeLight").set_intensities(1000.0)
    DistantLight("/World/Sun").set_intensities(3000.0)


def build_control_graph() -> None:
    keys = og.Controller.Keys
    og.Controller.edit(
        {"graph_path": "/ROS2ControlGraph", "evaluator_name": "execution"},
        {
            keys.CREATE_NODES: [
                ("OnPlaybackTick", "omni.graph.action.OnPlaybackTick"),
                ("ReadSimTime", "isaacsim.core.nodes.IsaacReadSimulationTime"),
                ("PublishClock", "isaacsim.ros2.bridge.ROS2PublishClock"),
                ("ROS2ControlManager", "isaacsim.ros2.control.ROS2ControlManager"),
            ],
            keys.CONNECT: [
                ("OnPlaybackTick.outputs:tick", "PublishClock.inputs:execIn"),
                ("ReadSimTime.outputs:simulationTime", "PublishClock.inputs:timeStamp"),
                ("OnPlaybackTick.outputs:tick", "ROS2ControlManager.inputs:execIn"),
            ],
            keys.SET_VALUES: [
                ("ROS2ControlManager.inputs:targetPrim", [usdrt.Sdf.Path(ROBOT_PRIM)]),
                ("ROS2ControlManager.inputs:controllerConfig", CONTROLLER_YAML),
                ("ROS2ControlManager.inputs:namespace", ""),
                # VM 의 robot_state_publisher 가 /robot_description 을 내므로 여기서는 끈다
                ("ROS2ControlManager.inputs:publishRobotDescription", False),
            ],
        },
    )


def place_robot(stage, spawn: str) -> None:
    """로봇을 월드의 (x, y, yaw) 에 둔다. 재생 전에 불러야 물리가 이 자세에서 시작한다.

    /odom 과 /sim/ground_truth 는 시작 자세 기준이라 스폰해도 0 에서 시작한다.
    """
    x, y, yaw = (float(v) for v in spawn.split(","))
    xform = UsdGeom.Xformable(stage.GetPrimAtPath(ROBOT_PRIM))
    xform.ClearXformOpOrder()
    xform.AddTranslateOp().Set(Gf.Vec3d(x, y, 0.0))
    xform.AddRotateZOp().Set(math.degrees(yaw))
    print(f"[SETUP] robot spawn x={x} y={y} yaw={yaw}", flush=True)


def articulation_root(stage) -> str:
    """로봇 아티큘레이션 루트 경로.

    차체를 고정하지 않으면 차체 링크(base_footprint)가 루트가 된다.
    """
    for prim in Usd.PrimRange(stage.GetPrimAtPath(ROBOT_PRIM)):
        if prim.HasAPI(UsdPhysics.ArticulationRootAPI):
            return str(prim.GetPath())
    raise RuntimeError(f"{ROBOT_PRIM} 아래에 아티큘레이션 루트가 없다")


def keep_wheels_out_of_ros2_control() -> None:
    """ros2_control(IsaacSimSystem)이 바퀴를 상태만 보고하는 관절로 잡게 한다.

    IsaacSimSystem 은 targetPrim 아래 구동(DriveAPI)이 있는 관절을 모두 명령 관절로 잡아, 바퀴에도
    아무 제어기도 쓰지 않는 명령 인터페이스가 생긴다. Isaac 에는 forward_command_controller 가 없어
    바퀴를 ros2_control 로 돌릴 수도 없으므로, 바퀴 명령은 이 장면의 주행 그래프 한 곳만 쓰게 한다.
    ⚠️ 확장 내부 함수(urdf_synth._detect_command_kind)를 바꿔 끼운다. Isaac 버전을 올리면 확인한다.
    """
    import isaacsim.ros2.control.urdf_synth as urdf_synth

    detect = urdf_synth._detect_command_kind

    def detect_without_wheels(joint_prim):
        return None if joint_prim.GetName() in WHEEL_JOINTS else detect(joint_prim)

    urdf_synth._detect_command_kind = detect_without_wheels


def _floats(origin, key: str) -> list:
    text = origin.get(key) if origin is not None else None
    return [float(v) for v in (text or "0 0 0").split()]


def fixed_frame_offset(parent: str, child: str) -> tuple:
    """URDF 의 고정 관절을 따라 parent 기준 child 프레임의 (위치, 쿼터니언 wxyz) 를 구한다.

    merge_fixed_joints 로 질량 없는 프레임 링크(lidar_link 등)는 Isaac 장면에서 사라진다.
    센서처럼 그 프레임에 무언가를 달아야 하면 URDF 에서 위치를 읽어
    합쳐진 링크 아래에 둔다.
    """
    # 최상위 <joint> 만 본다 (<ros2_control> 안의 <joint> 는 인터페이스 선언이다)
    joints = {j.find("child").get("link"): j for j in ET.parse(URDF).getroot().findall("joint")}
    chain, link = [], child
    while link != parent:
        joint = joints[link]
        if joint.get("type") != "fixed":
            raise ValueError(f"{parent} → {child} 사이에 고정이 아닌 관절 {joint.get('name')}")
        chain.append(joint)
        link = joint.find("parent").get("link")
    pose = Gf.Matrix4d(1.0)
    for joint in reversed(chain):
        origin = joint.find("origin")
        xyz, rpy = _floats(origin, "xyz"), _floats(origin, "rpy")
        # URDF rpy 는 고정축 X→Y→Z 회전 (R = Rz·Ry·Rx). Gf 는 행 벡터라 곱하는 순서가 반대다
        rot = (
            Gf.Rotation(Gf.Vec3d(1, 0, 0), math.degrees(rpy[0]))
            * Gf.Rotation(Gf.Vec3d(0, 1, 0), math.degrees(rpy[1]))
            * Gf.Rotation(Gf.Vec3d(0, 0, 1), math.degrees(rpy[2]))
        )
        pose = Gf.Matrix4d().SetRotate(rot).SetTranslateOnly(Gf.Vec3d(*xyz)) * pose
    quat = pose.ExtractRotationQuat()
    xyz = tuple(pose.ExtractTranslation())
    return xyz, (quat.GetReal(), *quat.GetImaginary())


def add_lidar(stage, root: str) -> str:
    """차체 링크 아래에 2D 회전형 RTX LiDAR 를 만든다 (채널 1개, 한 바퀴를 LIDAR_STEP_DEG 간격)."""
    from isaacsim.sensors.experimental.rtx import Lidar

    path = f"{root}/lidar"
    xyz, quat = fixed_frame_offset("base_footprint", LIDAR_FRAME)
    print(f"[SETUP] {LIDAR_FRAME} at {xyz}", flush=True)
    core = "omni:sensor:Core:"
    emitter = core + "emitterState:s001:"
    attributes = {
        core + "scanType": "ROTARY",
        core + "rayType": "IDEALIZED",
        core + "scanRateBaseHz": LIDAR_RATE_HZ,
        # 점 간격 = 360° × 회전수 / 발사 주기 (LaserScan 각도 간격도 이 값으로 정해진다)
        core + "patternFiringRateHz": round(360.0 / LIDAR_STEP_DEG * LIDAR_RATE_HZ),
        core + "reportRateBaseHz": round(360.0 / LIDAR_STEP_DEG * LIDAR_RATE_HZ),
        core + "numberOfEmitters": 1,
        core + "numberOfChannels": 1,
        core + "maxReturns": 1,
        core + "nearRangeM": LIDAR_RANGE_M[0],
        core + "farRangeM": LIDAR_RANGE_M[1],
        core + "rangeAccuracyM": LIDAR_RANGE_ACCURACY_M,
        core + "azimuthErrorStd": 0.0,
        core + "elevationErrorStd": 0.0,
        # 시야(±60°)는 센서에서 자르지 않는다. 유효 방위각을 360° 보다 좁히면(0°~120°, 300°~60°,
        # 오프셋 0·300°) Isaac 6.2 LaserScan 발행이 한 번도 나오지 않았다 (10/30).
        # 한 바퀴를 내고 scan_crop.py 가 정면 ±60° 를 자른다
        core + "validStartAzimuthDeg": 0.0,
        core + "validEndAzimuthDeg": 360.0,
        core + "startAzimuthOffsetDeg": 0.0,  # ROS 0° = 차체 정면 (+x)
        emitter + "azimuthDeg": [0.0],
        emitter + "elevationDeg": [0.0],
        emitter + "channelId": [1],
        emitter + "fireTimeNs": [0],
        emitter + "distanceCorrectionM": [0.0],
        emitter + "emitterPeakPowerW": [0.0],
        emitter + "focalDistM": [0.0],
        emitter + "focalSlope": [0.0],
        emitter + "horOffsetM": [0.0],
        emitter + "vertOffsetM": [0.0],
    }
    # 새 prim 에는 Core 속성이 없어 쓸 수 없으므로, NVIDIA 예제 2D 회전형 자산을 불러와 덮어쓴다
    Lidar.create(
        path,
        config="Example_Rotary_2D",
        tick_rate=LIDAR_TICK_HZ,
        attributes=attributes,
        translations=[xyz],
        orientations=[quat],  # 월드 기준이지만 로봇이 원점·정면으로 시작하므로 차체 기준과 같다
    )
    for prim in Usd.PrimRange(stage.GetPrimAtPath(path)):
        if prim.GetTypeName() == "OmniLidar":
            return str(prim.GetPath())
    raise RuntimeError(f"{path} 아래에 OmniLidar 가 없다")


def build_lidar_graph(lidar: str) -> None:
    """LiDAR 한 바퀴 → /isaac/scan_full (LaserScan, 프레임 lidar_link).

    scan_crop.py 가 정면 시야만 잘라 /scan 으로 낸다 (실기 d2_driver 출력과 같은 모양).
    """
    keys = og.Controller.Keys
    og.Controller.edit(
        {"graph_path": "/LidarGraph", "evaluator_name": "execution"},
        {
            keys.CREATE_NODES: [
                ("Tick", "omni.graph.action.OnPlaybackTick"),
                ("RenderProduct", "isaacsim.core.nodes.IsaacCreateRenderProduct"),
                ("Scan", "isaacsim.ros2.bridge.ROS2RtxLidarHelper"),
            ],
            keys.CONNECT: [
                ("Tick.outputs:tick", "RenderProduct.inputs:execIn"),
                ("RenderProduct.outputs:execOut", "Scan.inputs:execIn"),
                ("RenderProduct.outputs:renderProductPath", "Scan.inputs:renderProductPath"),
            ],
            keys.SET_VALUES: [
                ("RenderProduct.inputs:cameraPrim", [usdrt.Sdf.Path(lidar)]),
                ("Scan.inputs:type", "laser_scan"),
                ("Scan.inputs:topicName", "isaac/scan_full"),
                ("Scan.inputs:frameId", "lidar_link"),
            ],
        },
    )


def find_link_prim(stage, link: str) -> str:
    """URDF 링크 이름으로 Isaac 장면의 강체 prim 경로를 찾는다."""
    for prim in Usd.PrimRange(stage.GetPrimAtPath(ROBOT_PRIM)):
        if prim.GetName() == link and prim.HasAPI(UsdPhysics.RigidBodyAPI):
            return str(prim.GetPath())
    raise RuntimeError(f"{ROBOT_PRIM} 아래에 강체 {link} 가 없다")


def filter_tool_vs_targets(stage) -> int:
    """공구 강체와 설비 체결 대상(*_target_link) 충돌 형상 사이의 충돌만 끈다.

    비트 끝이 볼트 머리 홈에 들어가는데, 충돌 형상은 홈 없는 원기둥이라 그대로 두면 겹쳐서
    팔과 차체를 밀어낸다. 볼트 움직임은 auto_demo 가 손목 각도로 계산해 옮긴다.
    거른 형상 수를 돌려준다."""
    tool = find_link_prim(stage, TOOL_LINK)
    count = 0
    for prim in Usd.PrimRange(stage.GetPrimAtPath(WORLD_PRIM)):
        parent = prim.GetParent()
        if prim.HasAPI(UsdPhysics.CollisionAPI) and parent.GetName().endswith("_target_link"):
            UsdPhysics.FilteredPairsAPI.Apply(prim).CreateFilteredPairsRel().AddTarget(tool)
            count += 1
    return count


def add_wrist_camera(stage) -> str:
    """wrist_link 아래에 카메라 prim 을 단다 (링크와 같이 움직인다).

    USD 카메라는 -Z 를 보고 +Y 가 위다. ROS 광학 프레임(z 앞, y 아래)을 x축으로 180° 돌린 것과 같다.
    """
    link = find_link_prim(stage, WRIST_CAMERA_PARENT)
    xyz, (w, x, y, z) = fixed_frame_offset(WRIST_CAMERA_PARENT, WRIST_CAMERA_FRAME)
    optical = Gf.Matrix4d().SetRotate(Gf.Quatd(w, Gf.Vec3d(x, y, z)))
    optical.SetTranslateOnly(Gf.Vec3d(*xyz))
    flip = Gf.Matrix4d().SetRotate(Gf.Rotation(Gf.Vec3d(1, 0, 0), 180.0))
    camera = UsdGeom.Camera.Define(stage, f"{link}/wrist_camera")
    UsdGeom.Xformable(camera).AddTransformOp().Set(flip * optical)  # Gf 는 행 벡터: 오른쪽이 먼저
    width, height = WRIST_CAMERA_SIZE
    aperture = 20.955  # [mm] USD 기본 가로 조리개. 초점 거리로 시야를 맞춘다
    camera.CreateHorizontalApertureAttr(aperture)
    camera.CreateVerticalApertureAttr(aperture * height / width)
    camera.CreateFocalLengthAttr(aperture / (2 * math.tan(math.radians(WRIST_CAMERA_HFOV_DEG) / 2)))
    camera.CreateClippingRangeAttr(Gf.Vec2f(*WRIST_CAMERA_CLIP_M))
    print(f"[SETUP] wrist camera under {link} at {tuple(round(v, 4) for v in xyz)}", flush=True)
    return str(camera.GetPath())


def add_side_camera(stage, root: str) -> str:
    """차체(아티큘레이션 루트 = base_footprint) 아래에 팔을 옆에서 보는 카메라를 단다."""
    arm, _ = fixed_frame_offset("base_footprint", "arm_base_link")
    eye = Gf.Vec3d(*arm) + Gf.Vec3d(*SIDE_CAMERA_EYE)
    target = Gf.Vec3d(*arm) + Gf.Vec3d(*SIDE_CAMERA_TARGET)
    # SetLookAt 은 부모 → 카메라 변환(뷰 행렬)이라 역행렬이 카메라 자세다
    # (-Z 가 target, +Y 가 위)
    pose = Gf.Matrix4d().SetLookAt(eye, target, Gf.Vec3d(0, 0, 1)).GetInverse()
    camera = UsdGeom.Camera.Define(stage, f"{root}/side_camera")
    UsdGeom.Xformable(camera).AddTransformOp().Set(pose)
    width, height = SIDE_CAMERA_SIZE
    aperture = 20.955
    camera.CreateHorizontalApertureAttr(aperture)
    camera.CreateVerticalApertureAttr(aperture * height / width)
    camera.CreateFocalLengthAttr(aperture / (2 * math.tan(math.radians(SIDE_CAMERA_HFOV_DEG) / 2)))
    camera.CreateClippingRangeAttr(Gf.Vec2f(0.05, 10.0))
    print(f"[SETUP] side camera under {root} at {tuple(round(v, 3) for v in eye)}", flush=True)
    return str(camera.GetPath())


def build_camera_graph(
    camera: str,
    graph: str = "/WristCameraGraph",
    size: tuple = WRIST_CAMERA_SIZE,
    topic: str = WRIST_CAMERA_TOPIC,
    frame: str = WRIST_CAMERA_FRAME,
    frame_skip: int = 0,
) -> None:
    """카메라 → ROS Image rgb8. 기본값은 손목 카메라 (/wrist/color/image_raw)."""
    width, height = size
    keys = og.Controller.Keys
    og.Controller.edit(
        {"graph_path": graph, "evaluator_name": "execution"},
        {
            keys.CREATE_NODES: [
                ("Tick", "omni.graph.action.OnPlaybackTick"),
                ("RenderProduct", "isaacsim.core.nodes.IsaacCreateRenderProduct"),
                ("Rgb", "isaacsim.ros2.bridge.ROS2CameraHelper"),
            ],
            keys.CONNECT: [
                ("Tick.outputs:tick", "RenderProduct.inputs:execIn"),
                ("RenderProduct.outputs:execOut", "Rgb.inputs:execIn"),
                ("RenderProduct.outputs:renderProductPath", "Rgb.inputs:renderProductPath"),
            ],
            keys.SET_VALUES: [
                ("RenderProduct.inputs:cameraPrim", [usdrt.Sdf.Path(camera)]),
                ("RenderProduct.inputs:width", width),
                ("RenderProduct.inputs:height", height),
                ("Rgb.inputs:type", "rgb"),
                ("Rgb.inputs:topicName", topic),
                ("Rgb.inputs:frameId", frame),
                ("Rgb.inputs:frameSkipCount", frame_skip),
            ],
        },
    )


def build_drive_graph(root: str) -> None:
    """/cmd_vel → 차동 구동 → 바퀴 속도, 바퀴 관절 각도 → /isaac/joint_states.

    /isaac/joint_states 는 wheel_odom.py 가 적분한다. /sim/ground_truth 는 Isaac 의 실제 차체
    위치로, 오도메트리 오차를 재는 데만 쓴다 (실기에는 없음).
    """
    keys = og.Controller.Keys
    robot = [usdrt.Sdf.Path(root)]
    og.Controller.edit(
        {"graph_path": "/BaseDriveGraph", "evaluator_name": "execution"},
        {
            keys.CREATE_NODES: [
                ("Tick", "omni.graph.action.OnPlaybackTick"),
                ("SimTime", "isaacsim.core.nodes.IsaacReadSimulationTime"),
                ("Twist", "isaacsim.ros2.bridge.ROS2SubscribeTwist"),
                ("Linear", "omni.graph.nodes.BreakVector3"),
                ("Angular", "omni.graph.nodes.BreakVector3"),
                ("Diff", "isaacsim.robot.wheeled_robots.DifferentialController"),
                ("Wheels", "isaacsim.core.nodes.IsaacArticulationController"),
                ("JointState", "isaacsim.ros2.bridge.ROS2PublishJointState"),
                ("TruePose", "isaacsim.core.nodes.IsaacComputeOdometry"),
                ("TrueOdom", "isaacsim.ros2.bridge.ROS2PublishOdometry"),
            ],
            keys.CONNECT: [
                ("Tick.outputs:tick", "Twist.inputs:execIn"),
                ("Twist.outputs:linearVelocity", "Linear.inputs:tuple"),
                ("Twist.outputs:angularVelocity", "Angular.inputs:tuple"),
                # 명령이 올 때만이 아니라 매 스텝 돌려야 가속 제한이 적용된다
                ("Tick.outputs:tick", "Diff.inputs:execIn"),
                ("Tick.outputs:deltaSeconds", "Diff.inputs:dt"),
                ("Linear.outputs:x", "Diff.inputs:linearVelocity"),
                ("Angular.outputs:z", "Diff.inputs:angularVelocity"),
                ("Tick.outputs:tick", "Wheels.inputs:execIn"),
                ("Diff.outputs:velocityCommand", "Wheels.inputs:velocityCommand"),
                ("Tick.outputs:tick", "JointState.inputs:execIn"),
                ("SimTime.outputs:simulationTime", "JointState.inputs:timeStamp"),
                ("Tick.outputs:tick", "TruePose.inputs:execIn"),
                ("TruePose.outputs:execOut", "TrueOdom.inputs:execIn"),
                ("TruePose.outputs:position", "TrueOdom.inputs:position"),
                ("TruePose.outputs:orientation", "TrueOdom.inputs:orientation"),
                ("TruePose.outputs:linearVelocity", "TrueOdom.inputs:linearVelocity"),
                ("TruePose.outputs:angularVelocity", "TrueOdom.inputs:angularVelocity"),
                ("SimTime.outputs:simulationTime", "TrueOdom.inputs:timeStamp"),
            ],
            keys.SET_VALUES: [
                ("Twist.inputs:topicName", "cmd_vel"),
                ("Diff.inputs:wheelRadius", WHEEL_RADIUS),
                ("Diff.inputs:wheelDistance", WHEEL_SEPARATION),
                ("Diff.inputs:maxLinearSpeed", BASE_MAX_LINEAR),
                ("Diff.inputs:maxAngularSpeed", BASE_MAX_ANGULAR),
                ("Diff.inputs:maxAcceleration", BASE_MAX_ACCEL),
                ("Diff.inputs:maxDeceleration", BASE_MAX_ACCEL),
                ("Diff.inputs:maxAngularAcceleration", BASE_MAX_ANGULAR_ACCEL),
                ("Wheels.inputs:targetPrim", robot),
                ("Wheels.inputs:jointNames", list(WHEEL_JOINTS)),
                ("JointState.inputs:targetPrim", robot),
                ("JointState.inputs:topicName", "isaac/joint_states"),
                ("TruePose.inputs:chassisPrim", robot),
                ("TrueOdom.inputs:topicName", "sim/ground_truth"),
                ("TrueOdom.inputs:odomFrameId", "odom"),
                ("TrueOdom.inputs:chassisFrameId", "base_footprint"),
            ],
        },
    )


def main() -> int:
    usd_path = import_robot()
    print(f"[SETUP] imported {usd_path}", flush=True)

    stage_utils.create_new_stage()
    stage_utils.set_stage_units(meters_per_unit=1.0)
    stage_utils.add_reference_to_stage(usd_path=usd_path, path=ROBOT_PRIM)
    stage = stage_utils.get_current_stage()
    stage.GetPrimAtPath(ROBOT_PRIM).GetVariantSets().GetVariantSet("Physics").SetVariantSelection(
        "physx"
    )
    print(f"[SETUP] arm velocity limit on {limit_arm_velocity(stage)} joints", flush=True)
    wheels, casters = setup_wheels(stage), slippery_casters(stage)
    print(f"[SETUP] wheel drives {wheels}, slippery casters {casters}", flush=True)
    if args.spawn:
        place_robot(stage, args.spawn)
    if args.world:
        # 기본은 Gazebo 와 같이 로봇을 월드 원점에 둔다 (--spawn 으로 바꿀 수 있다)
        world = add_world(stage, os.path.join(args.root, args.world))
        print(f"[SETUP] world {args.world}: {world} models", flush=True)
        filtered = filter_tool_vs_targets(stage)
        print(f"[SETUP] tool vs bolt collisions off: {filtered} shapes", flush=True)
    for make in (lambda: GroundPlane("/World/GroundPlane"), add_lights):
        try:
            make()
        except Exception as exc:  # 바닥·조명은 없어도 제어 확인에는 지장 없음
            carb.log_warn(f"[SETUP] skipped: {exc}")
    simulation_app.update()
    ViewportManager.set_camera_view(
        "/OmniverseKit_Persp", eye=[1.2, 1.2, 0.9], target=[0.0, 0.0, 0.3]
    )

    keep_wheels_out_of_ros2_control()
    build_control_graph()
    root = articulation_root(stage)
    solver = PhysxSchema.PhysxArticulationAPI.Apply(stage.GetPrimAtPath(root))
    solver.CreateSolverPositionIterationCountAttr(ARTICULATION_SOLVER_ITERATIONS[0])
    solver.CreateSolverVelocityIterationCountAttr(ARTICULATION_SOLVER_ITERATIONS[1])
    print(f"[SETUP] articulation root {root}, solver {ARTICULATION_SOLVER_ITERATIONS}", flush=True)
    build_drive_graph(root)
    lidar = add_lidar(stage, root)
    build_lidar_graph(lidar)
    print(f"[SETUP] lidar {lidar}", flush=True)
    build_camera_graph(add_wrist_camera(stage))
    if args.side_camera:
        build_camera_graph(
            add_side_camera(stage, root),
            graph="/SideCameraGraph",
            size=SIDE_CAMERA_SIZE,
            topic=SIDE_CAMERA_TOPIC,
            frame=SIDE_CAMERA_FRAME,
            frame_skip=SIDE_CAMERA_FRAME_SKIP,
        )
    SimulationManager.setup_simulation(dt=PHYSICS_DT, device="cpu")
    if args.render_hz > 0:
        # 앱 한 번 갱신에 시뮬 시간 1/render_hz 만큼 나아가고,
        # 물리는 그 사이 PHYSICS_DT 로 여러 번 돈다
        RenderingManager.set_dt(1.0 / args.render_hz)
        print(f"[SETUP] render {args.render_hz} Hz, physics {1 / PHYSICS_DT:.0f} Hz", flush=True)
    app_utils.play()
    print("[SETUP] playing; start moveit_isaac.launch.py on the VM", flush=True)

    try:
        while simulation_app.is_running():
            simulation_app.update()
    except KeyboardInterrupt:
        pass

    app_utils.stop()
    simulation_app.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
