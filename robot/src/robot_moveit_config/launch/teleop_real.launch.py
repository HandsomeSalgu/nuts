"""실물 팔 조종 구성.

시뮬과 같은 조종 페이지·Servo·관절 목표 입구·녹화기를 실물 팔 제어기에 붙인다.

  ros2 launch robot_moveit_config teleop_real.launch.py              # mock 하드웨어 (PC 에서 확인)
  ros2 launch robot_moveit_config teleop_real.launch.py camera:=true # 손목 카메라(D405)도 녹화
  ros2 launch robot_moveit_config teleop_real.launch.py camera:=true camera_driver:=false
      # 영상 토픽을 다른 노드가 낼 때 (PC 확인용 가짜 영상 등)
  ros2 launch robot_moveit_config teleop_real.launch.py camera:=true head_camera:=true
      # 머리 카메라(C920, 차체 고정)도 녹화 (-194, ACT v2 입력)
  ros2 launch robot_moveit_config teleop_real.launch.py camera:=true touch:=true
      # 손목 영상 터치 이동 (-68): 깊이도 켜고 touch_target(/teleop/locate, /teleop/aim)을 띄운다
  ros2 launch robot_moveit_config teleop_real.launch.py touch:=true point_approach:=keep ...
      # 터치 이동을 11/11 방식(지금 기울기로 점 앞)으로. 높은 점에도 닿는다 (-185)
  ros2 launch robot_moveit_config teleop_real.launch.py touch:=true point_approach:=above ...
      # 지금 기울기로 점 바로 위(point_standoff)까지 간 뒤 그 자리에서 공구를 수직으로 숙인다
      # (-185). point_standoff:=0.01 이면 1 cm 위
  ros2 launch robot_moveit_config teleop_real.launch.py touch:=true point_standoff:=0.01 ...
      # 터치 이동이 점에서 1 cm 앞(vertical 이면 1 cm 위)에 멈춘다. 기본 0.03 (-185)
  ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real_readonly  # 실물 읽기만 (RPi)
  ros2 launch robot_moveit_config teleop_real.launch.py mount:=vehicle
      # 팔을 차체에 단 뒤: 베이스 아래까지 내려가고 차체·LiDAR 는 금지 상자로 막는다 (-68 질문 24)
  ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real           # 실물 조종 (RPi)

브라우저 robot/tools/teleop_web/index.html 이 rosbridge(9090)로 붙는다. 조종 페이지는 /teleop/mode
(real:mock 등)를 읽어 실물 구성임을 표시한다.

  조종 페이지 → /ee_servo/twist → ee_twist_to_joint → Servo → /servo/joint_command
    → servo_to_joint_target → /teleop/joint_target → joint_target_relay (profile real)
    → arm_controller (관절 1~4, 위치) / wrench_controller (5번 렌치, 속도로 위치 목표 추종)
    → ros2_control 하드웨어 (hardware 인자)
  관절 조작: /teleop/command → mm_teleop teleop_node
    → /teleop/joint_target (위와 같은 입구).
    teleop_node 는 /teleop/start 부터 /teleop/end 까지 관절 1~4 목표를 50 Hz 로 낸다
    (mm_teleop README)

input (질문 8): 두 입력이 같은 /teleop/joint_target 에 목표를 내면 서로 덮어써
팔이 흔들리므로 하나만 띄운다.
  joint (기본)  관절 조작 teleop_node.
                Servo 경로(move_group, Servo, servo_to_joint_target)는 안 띄움
  tcp           조종 페이지 TCP 조작(Servo 경로). teleop_node 는 안 띄움

5번(wrist_roll, 렌치)은 이 구성에서만 범위가 ±20바퀴다
(mobile_manipulator_real.urdf.xacro spindle_turns, 가정값). 실물 드라이버(-172)가 여러 바퀴
이어 붙인 위치를 내기 때문이다. continuous 는 JTC 가 짧은 쪽으로 감아 거꾸로 돌 수 있어 쓰지 않는다.
Servo 출력의 롤은 servo_to_joint_target 이 빼고, 렌치 목표는 조종 페이지의 조이기·풀기만 보낸다.

손목 카메라(camera:=true): realsense2_camera 가 D405 색 영상만 640×480 30fps 로
/wrist/color/image_raw 에 낸다 (깊이·점구름·정렬 끔, -82·설계 문서 표).
녹화는 image_transport 압축(JPEG) 토픽 /wrist/color/image_raw/compressed 로 한다
(원본은 약 27 MB/s 라 Pi 저장 공간이 금방 찬다, 변환기는 둘 다 읽는다).
카메라 좌표계(wrist_camera_optical_frame)는 URDF 가 내므로 realsense TF 는 끈다.

머리 카메라(head_camera:=true, -194): 차체에 고정한 C920 을 mm_drivers mjpeg_camera 가
MJPEG 640×480 30fps 로 받아, 카메라가 압축한 JPEG 를 풀지 않고
/head_camera/image_raw/compressed 에 낸다 (손목과 같은 크기, -82 데이터셋 약속.
-207: 풀고 다시 압축하던 usb_cam 대신). 녹화는 손목처럼 이 압축 토픽.
/head_camera/image_raw(bgr8)는 구독자가 있을 때만 풀어서 낸다 (웹 mjpeg 형식).
시연마다 밝기·초점이 바뀌지 않게 자동 초점·노출·화이트밸런스를 끈다 (HEAD_CAMERA_CONTROLS,
값은 현장 조명에서 정한다). 카메라가 열린 뒤 v4l2-ctl 로 직접 쓴다
(usb_cam 0.8 의 자동 조절 파라미터는 옛 v4l2 이름이라 C920 에 안 먹었다, 11/13 RPi
'unknown control'). 좌표계(head_camera_optical_frame)는 아직 URDF 에 없다 (영상 학습에만 쓴다).

웹 영상(web_video_server 8080): 조종·관제 화면이 type=ros_compressed 로 부르면
(프런트 VITE_ROBOT_VIDEO_TYPE, 서버 ROBOT_VIDEO_TYPE) 녹화용 압축 토픽({토픽}/compressed)의 JPEG 를
다시 압축하지 않고 넘긴다. type=mjpeg(기본)는 원본 영상을 받아 다시 압축해 Pi CPU 를 더 쓴다
(11/17 web_video_server 한 코어의 28~41%). 압축 토픽이 없는 가짜 영상(camera_driver:=false)은
mjpeg 로 본다.

터치 이동(touch:=true, -68, mm_teleop README 질문 18~23): 깊이를 켜고 색 영상에 맞춘다.
깊이는 D405 848×480 30fps (최대 1280×720 과 같은 16:9 화각, -207 Pi CPU 줄이기),
색은 위와 같이 640×480 그대로 (-82 데이터셋 약속).
맞춘 깊이는 색 해상도로 /wrist/aligned_depth_to_color/image_raw 에 나온다 (Pi 에서 코어 하나 정도).
mm_teleop touch_target 이 화소 → 점(/teleop/locate)과 공구가 향한 곳(/teleop/aim)을 내고,
움직임은 teleop_node 의 SPACE_POINT 로 한다 (input:=joint 일 때만 teleop_node 가 뜬다).
읽기 전용(hardware:=real_readonly)에서도 /teleop/locate 는 된다 (작업대 정확도 재기, 질문 22).

hardware:
  mock (기본)    mock_components/GenericSystem. PC 에서 경로 확인
  real_readonly  실물 드라이버 so101_hardware (-172), 버스에 아무것도 쓰지 않는다 (토크 안 켬).
                 joint_state_broadcaster 만 띄워 /joint_states 를 낸다. 조종 명령은 팔에 안 간다
  real           실물 드라이버로 조종. ⚠️ input:=joint(기본)이면 토크 없이 띄우고
                 첫 세션 시작 때 켠다 (아래 '팔 켜기'). input:=tcp 는 예전처럼 launch 때 켠다
실물 경로의 속도/범위 제한은 드라이버(so101_real.ros2_control.xacro 의 '⚠️ 사람 확인' 값)가 건다.
명령 끊김 시 정지(servo.yaml incoming_command_timeout 실기 값), 5번 PID 이득
(ros2_controllers_real.yaml)은 아직 mock 값이다: hardware:=real 은 담당자가 이 값들을 확인한 뒤 쓴다
(-160 설명: "실물 팔 경로의 속도·관절 범위 제한, 클라이언트 끊김 시 정지는 담당자가 정한다").

⚠️ 안전 로직 (사람 검토 대상) 팔 켜기 (11/17 HW 결정 "부팅 때 끔, 세션 시작 때 켬"):
hardware:=real input:=joint 이면 ros2_control 부품 So101Arm 을 토크 없이(inactive) 띄우고
(hardware_components_initial_state.inactive), arm_controller·wrench_controller 도
꺼 둔 채(--inactive) 띄운다. joint_state_broadcaster 는 켜서 /joint_states 는 계속 나온다
(inactive 부품도 읽는다).
첫 /teleop/start 가 teleop_node 에서 부품 → 제어기 순서로 켠다 (mm_teleop teleop_power.py).
세션이 끝나도 끄지 않고, launch 를 끝낼 때 지금처럼 토크가 꺼진다. Pi 를 켜면 바로 띄우는
자동 시작에서 팔이 힘을 받지 않게 하려는 것이다.
⚠️ 서보 전원이 없어 부품 설정이 실패해도 controller_manager 를 끝내지 않는다
(shutdown_on_initial_state_failure false, 11/17 임시 조치). 부품은 unconfigured 로 남고,
teleop_node 가 서보가 답할 때 다시 설정해 붙인다 (mm_teleop teleop_power.py '다시 붙이기').

move_group 은 Servo 의 planning scene 주인으로만 띄운다 (input:=tcp 일 때만)
(servo.yaml is_primary_planning_scene_monitor false). 계획 실행용 제어기 설정
(moveit_controllers.yaml)은 시뮬 5축 기준이라 실물 구성에서는 실행하지 않는다.
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    IncludeLaunchDescription,
    OpaqueFunction,
    TimerAction,
)
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder

MOCK = "mock_components/GenericSystem"
REAL = "so101_hardware/SO101SystemHardware"
INPUTS = ("joint", "tcp")  # input 인자 (질문 8)
MOUNTS = ("bench", "vehicle")  # mount 인자: 작업 공간 설정 (mm_teleop README 질문 24)
# hardware 인자 → (플러그인, read_only, /teleop/mode)
HARDWARE = {
    MOCK: (MOCK, True, "real:mock"),
    "mock": (MOCK, True, "real:mock"),
    "real_readonly": (REAL, True, "real:readonly"),
    "real": (REAL, False, "real"),
}
CONTROLLERS = ["joint_state_broadcaster", "arm_controller", "wrench_controller"]
# ⚠️ 안전 로직 (사람 검토 대상): 첫 세션에 켜는 팔 부품 (mobile_manipulator_real.urdf.xacro 의
# so101_real_ros2_control name). 그 명령 인터페이스를 쓰는 제어기는 CONTROLLERS[1:]
ARM_COMPONENT = "So101Arm"
# joint_target_relay 실물 안전망 (질문 9, HW 결정)
RELAY_MAX_VELOCITY = 0.45  # [rad/s] 이동 시간 계산용. 서보 자체 한계(0.46 rad/s)에 맞춤
RELAY_MAX_JUMP = 0.2  # [rad] 측정 위치에서 이보다 먼 목표는 버린다 (mm_teleop 앞섬 제한 0.1 + 여유)
# camera:=false 면 영상 없이 녹화한다 (확인용. 변환기는 영상이 있어야 변환한다)
RECORD_TOPICS = ["/teleop/joint_target", "/joint_states"]
IMAGE_TOPIC = "/wrist/color/image_raw"  # 조종 화면 미리보기 (web_video_server)
RECORD_IMAGE_TOPIC = IMAGE_TOPIC + "/compressed"  # 녹화 (JPEG, image_transport compressed)
# realsense2_camera 4.58 (D405). 이름 wrist·이름공간 없음 → /wrist/color/image_raw,
# frame_id wrist_color_optical_frame (URDF 의 wrist_camera_optical_frame 에 그대로 붙인다)
CAMERA_PARAMS = {
    "camera_name": "wrist",
    "camera_namespace": "",
    "enable_color": True,
    # D405 는 색 영상도 깊이 모듈이 낸다. 다른 기종을 꽂아도 같은 해상도가 되게 둘 다 둔다
    "depth_module.color_profile": "640,480,30",
    "rgb_camera.color_profile": "640,480,30",
    "enable_depth": False,
    "enable_infra1": False,
    "enable_infra2": False,
    "enable_gyro": False,
    "enable_accel": False,
    "pointcloud.enable": False,
    "align_depth.enable": False,
    "publish_tf": False,
}
# 머리 카메라 C920 (-194). 장치는 udev 고정 이름 (-52).
# mm_drivers mjpeg_camera (-207): 카메라 JPEG 를 풀지 않고 압축 토픽으로 낸다.
# usb_cam 0.8.1 은 풀어서(mjpeg2rgb) 내고 image_transport 가 녹화·웹용으로
# 다시 압축했다 (11/17 usb_cam 한 코어의 23 %). 풀지 않는 raw_mjpeg 는 0.8.1 에서 안 된다:
# 노드가 "mjpeg" 이름일 때만 압축 토픽으로 내는데 그 이름은 형식 목록에 없고,
# raw_mjpeg 는 JPEG 바이트를 Image 로 낸다
# (upstream issue #346·#389, 고친 PR #378·#394 는 11/17 아직 안 합쳐짐)
HEAD_IMAGE_TOPIC = "/head_camera/image_raw"
RECORD_HEAD_IMAGE_TOPIC = HEAD_IMAGE_TOPIC + "/compressed"
HEAD_CAMERA_PARAMS = {
    "video_device": "/dev/head_camera",
    "frame_id": "head_camera_optical_frame",
    # C920 MJPEG 640x480 30fps (11/13 v4l2-ctl --list-formats-ext). YUYV 는 USB 대역폭이
    # 커서 손목 카메라·서보 버스와 같은 허브에서 피한다
    "width": 640,
    "height": 480,
    "fps": 30.0,
}
# 시연마다 같은 영상이 되게 자동 조절을 끈다 (v4l2-ctl 이름, 11/13 `v4l2-ctl -l` 로 확인).
# 자동을 먼저 꺼야 수동 값이 써진다 (켜진 채 쓰면 Permission denied). ⚠️ 값은 현장 조명에서 정한다
# (exposure_time_absolute 단위 100 us, 333 이하여야 30fps. 156 = C920 기본값. focus 0 = 가장 먼 곳)
HEAD_CAMERA_CONTROLS = (
    "focus_automatic_continuous=0,auto_exposure=1,exposure_dynamic_framerate=0,"
    "white_balance_automatic=0",
    # brightness 50: usb_cam 이 시작할 때 쓰던 값 (C920 기본 128). 11/16 화면 비교에서 나아 고정
    "focus_absolute=0,exposure_time_absolute=156,white_balance_temperature=5000,brightness=50",
)
HEAD_CAMERA_CONTROL_DELAY = 3.0  # [s] mjpeg_camera 가 장치를 열고 형식을 정한 뒤
# touch:=true 일 때 CAMERA_PARAMS 위에 덮는다 (README 질문 21)
TOUCH_CAMERA_PARAMS = {
    "enable_depth": True,
    # 11/17 1280×720 일 때 realsense 가 코어 하나의 41 %. 맞춘 결과는 색 해상도(640×480)라
    # 848×480 이면 깊이 화소 간격이 색과 거의 같다. fps 는 색과 같은 30 (D405 는 색·깊이가 한 센서)
    "depth_module.depth_profile": "848,480,30",
    "align_depth.enable": True,
}


def teleop_config(mount, approach="", standoff="", forward=""):
    """mm_teleop/config/teleop.yaml: 범위 설정(joint_min/joint_max, 작업대·차체 시험에서 잰 값),
    작업 공간, 터치 이동 standoff. mount:=vehicle 이면 mount_vehicle.yaml 을 위에 덮는다
    (높이 하한을 바닥까지, 차체·LiDAR 금지 상자, 질문 24). teleop_node 와 touch_target 이
    같이 받는다. approach 를 주면 터치 이동 방식(point_approach: vertical / keep / above)을,
    standoff 를 주면 점에서 멈출 거리(point_standoff [m])를, forward 를 주면 목표를 앞으로 미는
    보정(point_forward [m])을 위에 덮는다 (-185).
    그 노드를 띄울 때만 찾는다 (input:=tcp 이고 touch 가 아니면 mm_teleop 이 없어도 된다)."""
    config = os.path.join(get_package_share_directory("mm_teleop"), "config")
    files = [os.path.join(config, "teleop.yaml")]
    if mount == "vehicle":
        files.append(os.path.join(config, "mount_vehicle.yaml"))
    if approach:
        files.append({"point_approach": approach})
    if standoff:
        try:
            files.append({"point_standoff": float(standoff)})
        except ValueError:
            raise RuntimeError(f"point_standoff:={standoff} 거부: 숫자 [m] 여야 한다") from None
    if forward:
        try:
            files.append({"point_forward": float(forward)})
        except ValueError:
            raise RuntimeError(f"point_forward:={forward} 거부: 숫자 [m] 여야 한다") from None
    return files


def servo_nodes(moveit_config, pkg_share):
    """조종 페이지 TCP 조작 경로 (input:=tcp): move_group(Servo 의 planning scene 주인), Servo,
    Servo 출력 → /teleop/joint_target."""
    return [
        Node(
            package="moveit_ros_move_group",
            executable="move_group",
            parameters=[moveit_config.to_dict(), {"publish_robot_description_semantic": True}],
            output="screen",
        ),
        IncludeLaunchDescription(
            os.path.join(pkg_share, "launch", "servo.launch.py"),
            launch_arguments={
                "command_out_topic": "/servo/joint_command",
                "use_sim_time": "false",
            }.items(),
        ),
        Node(
            package="mm_connectivity",
            executable="servo_to_joint_target.py",
            output="screen",
        ),
    ]


def launch_setup(context):
    hardware = LaunchConfiguration("hardware").perform(context)
    if hardware not in HARDWARE:
        raise RuntimeError(f"hardware:={hardware} 거부: {', '.join(HARDWARE)} 중 하나")
    plugin, read_only, mode = HARDWARE[hardware]
    teleop_input = LaunchConfiguration("input").perform(context)
    if teleop_input not in INPUTS:
        raise RuntimeError(f"input:={teleop_input} 거부: {', '.join(INPUTS)} 중 하나")
    camera = LaunchConfiguration("camera").perform(context).lower() == "true"
    camera_driver = LaunchConfiguration("camera_driver").perform(context).lower() == "true"
    touch = LaunchConfiguration("touch").perform(context).lower() == "true"
    head_camera = LaunchConfiguration("head_camera").perform(context).lower() == "true"
    if touch and not camera:
        raise RuntimeError("touch:=true 는 camera:=true 가 필요하다 (손목 깊이 영상)")
    mount = LaunchConfiguration("mount").perform(context)
    point_approach = LaunchConfiguration("point_approach").perform(context)
    point_standoff = LaunchConfiguration("point_standoff").perform(context)
    point_forward = LaunchConfiguration("point_forward").perform(context)
    if mount not in MOUNTS:
        raise RuntimeError(f"mount:={mount} 거부: {', '.join(MOUNTS)} 중 하나")
    pkg_share = get_package_share_directory("robot_moveit_config")
    calibration_file = LaunchConfiguration("calibration_file").perform(context)
    if plugin == REAL:
        if not calibration_file:
            # colcon 을 robot/ 에서 돌렸을 때 pkg_share 는
            # robot/install/robot_moveit_config/share/robot_moveit_config
            calibration_file = os.path.normpath(
                os.path.join(pkg_share, "..", "..", "..", "..", "config", "arm_calibration.yaml")
            )
        if not os.path.isfile(calibration_file):
            raise RuntimeError(
                f"보정 파일이 없다: {calibration_file} (calibration_file:=.../arm_calibration.yaml)"
            )
    moveit_config = (
        MoveItConfigsBuilder("mobile_manipulator", package_name="robot_moveit_config")
        .robot_description(
            file_path="config/mobile_manipulator_real.urdf.xacro",
            mappings={
                "hardware": plugin,
                "read_only": str(read_only).lower(),
                "port": LaunchConfiguration("port").perform(context),
                "calibration_file": calibration_file,
            },
        )
        .robot_description_semantic(file_path="config/mobile_manipulator.srdf")
        .robot_description_kinematics(file_path="config/kinematics.yaml")
        .joint_limits(file_path="config/joint_limits.yaml")
        .planning_pipelines(pipelines=["ompl"])
        .to_moveit_configs()
    )
    recorder_config = os.path.join(
        get_package_share_directory("mm_connectivity"), "config", "recorder.yaml"
    )
    topics = (
        RECORD_TOPICS
        + ([RECORD_IMAGE_TOPIC] if camera else [])
        + ([RECORD_HEAD_IMAGE_TOPIC] if head_camera else [])
    )

    # ⚠️ 안전 로직 (사람 검토 대상): 실물 관절 조작이면 팔을 토크 없이 띄우고
    # 첫 세션에 켠다 (docstring '팔 켜기')
    power_on_session = plugin == REAL and not read_only and teleop_input == "joint"
    initial_state = (
        [
            {
                "hardware_components_initial_state.inactive": [ARM_COMPONENT],
                # 서보 전원이 늦어도 controller_manager 는 남는다 (teleop_node 가 나중에 붙인다)
                "hardware_components_initial_state.shutdown_on_initial_state_failure": False,
            }
        ]
        if power_on_session
        else []
    )
    power_params = (
        [{"hardware_component": ARM_COMPONENT, "activate_controllers": CONTROLLERS[1:]}]
        if power_on_session
        else []
    )

    nodes = [
        Node(
            package="robot_state_publisher",
            executable="robot_state_publisher",
            parameters=[moveit_config.robot_description],
            output="screen",
        ),
        Node(
            package="controller_manager",
            executable="ros2_control_node",
            parameters=[
                os.path.join(pkg_share, "config", "ros2_controllers_real.yaml"),
                *initial_state,
            ],
            remappings=[("~/robot_description", "/robot_description")],
            output="screen",
        ),
        *[
            Node(
                package="controller_manager",
                executable="spawner",
                # 토크 없이 띄울 때는 명령 제어기를 설정만 해 둔다 (켜는 것은 teleop_node)
                arguments=[name, "--inactive"] if power_on_session and i > 0 else [name],
            )
            # 읽기 전용은 명령 제어기를 띄우지 않는다 (명령이 팔에 가지 않으니 조종해도 소용없다)
            for i, name in enumerate(
                CONTROLLERS[:1] if plugin == REAL and read_only else CONTROLLERS
            )
        ],
        Node(
            package="mm_connectivity",
            executable="joint_target_relay.py",
            parameters=[
                {
                    "profile": "real",
                    "mode": mode,
                    "max_velocity": RELAY_MAX_VELOCITY,
                    "max_jump": RELAY_MAX_JUMP,
                }
            ],
            output="screen",
        ),
        Node(
            package="mm_connectivity",
            executable="recorder.py",
            parameters=[
                recorder_config,
                {"source": "real", "topics": topics, "require_all": True},
            ],
            output="screen",
        ),
        Node(
            package="rosbridge_server",
            executable="rosbridge_websocket",
            parameters=[{"port": int(LaunchConfiguration("rosbridge_port").perform(context))}],
        ),
        Node(package="rosapi", executable="rosapi_node"),
    ]
    # 입력은 하나만 띄운다 (질문 8)
    if teleop_input == "tcp":
        nodes += servo_nodes(moveit_config, pkg_share)
    else:
        # 관절·TCP·터치 이동 (-68). 세션 동안 /teleop/joint_target 을 낸다.
        nodes.append(
            Node(
                package="mm_teleop",
                executable="teleop_node.py",
                parameters=[
                    *teleop_config(mount, point_approach, point_standoff, point_forward),
                    *power_params,
                ],
                output="screen",
            )
        )
    if camera or head_camera:
        nodes.append(
            Node(
                package="web_video_server",
                executable="web_video_server",
                parameters=[{"port": 8080}],
            )
        )
    if touch:
        nodes.append(
            Node(
                package="mm_teleop",
                executable="touch_target.py",
                parameters=teleop_config(mount, point_approach, point_standoff, point_forward),
                output="screen",
            )
        )
    if camera and camera_driver:
        nodes += [
            Node(
                package="realsense2_camera",
                executable="realsense2_camera_node",
                name="wrist",
                namespace="",
                parameters=[{**CAMERA_PARAMS, **(TOUCH_CAMERA_PARAMS if touch else {})}],
                output="screen",
            ),
            # realsense 영상 좌표계 → URDF 카메라 좌표계
            # (둘 다 렌즈 중심 광학 좌표라 같은 자세로 둔다)
            Node(
                package="tf2_ros",
                executable="static_transform_publisher",
                arguments=[
                    "--frame-id",
                    "wrist_camera_optical_frame",
                    "--child-frame-id",
                    "wrist_color_optical_frame",
                ],
            ),
        ]
    if head_camera:
        nodes.append(
            Node(
                package="mm_drivers",
                executable="mjpeg_camera.py",
                name="mjpeg_camera",
                namespace="head_camera",
                parameters=[HEAD_CAMERA_PARAMS],
                output="screen",
            )
        )
        nodes.append(
            TimerAction(
                period=HEAD_CAMERA_CONTROL_DELAY,
                actions=[
                    ExecuteProcess(
                        cmd=[
                            "sh",
                            "-c",
                            " && ".join(
                                f"v4l2-ctl -d {HEAD_CAMERA_PARAMS['video_device']} "
                                f"--set-ctrl={controls}"
                                for controls in HEAD_CAMERA_CONTROLS
                            ),
                        ],
                        output="screen",
                    )
                ],
            )
        )
    return nodes


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "hardware",
                default_value=MOCK,
                description="mock(기본), real_readonly(실물 읽기만), real(실물 조종)",
            ),
            DeclareLaunchArgument(
                "input",
                default_value="joint",
                description=(
                    "joint(기본, 관절 조작 teleop_node), tcp(조종 페이지 TCP 조작, Servo). "
                    "하나만 띄운다"
                ),
            ),
            DeclareLaunchArgument(
                "port",
                default_value="/dev/servo_bus",
                description="실물 서보 버스 (hardware:=real*). Pi udev 규칙의 고정 이름",
            ),
            DeclareLaunchArgument(
                "calibration_file",
                default_value="",
                description="robot/config/arm_calibration.yaml 경로 (비우면 워크스페이스에서 찾음)",
            ),
            DeclareLaunchArgument(
                "rosbridge_port",
                default_value="9090",
                description="rosbridge WebSocket 포트 (시뮬과 같은 PC 에서 띄우면 바꾼다)",
            ),
            DeclareLaunchArgument(
                "camera",
                default_value="false",
                description=(
                    f"손목 카메라: 영상({RECORD_IMAGE_TOPIC})도 녹화하고 "
                    "web_video_server(8080) 실행"
                ),
            ),
            DeclareLaunchArgument(
                "camera_driver",
                default_value="true",
                description=(
                    "camera:=true 일 때 realsense2_camera(D405)를 띄운다. "
                    "false 면 영상 토픽을 다른 노드가 낸다"
                ),
            ),
            DeclareLaunchArgument(
                "head_camera",
                default_value="false",
                description=(
                    f"머리 카메라(C920, mjpeg_camera): 영상({RECORD_HEAD_IMAGE_TOPIC})도 녹화하고 "
                    "web_video_server(8080) 실행 (-194)"
                ),
            ),
            DeclareLaunchArgument(
                "touch",
                default_value="false",
                description=(
                    "손목 영상 터치 이동 (camera:=true 필요): 깊이를 켜고 "
                    "touch_target(/teleop/locate, /teleop/aim)을 띄운다"
                ),
            ),
            DeclareLaunchArgument(
                "point_approach",
                default_value="",
                description=(
                    "터치 이동 방식: 비우면 teleop.yaml (vertical, 공구 수직으로 점 위), "
                    "keep (지금 기울기로 점 앞, 11/11 방식, 높은 점에도 닿음), "
                    "above (지금 기울기로 점 바로 위까지 간 뒤 수직으로 숙임)"
                ),
            ),
            DeclareLaunchArgument(
                "point_forward",
                default_value="",
                description=(
                    "터치 이동 vertical/above 목표를 앞(팔에서 먼 쪽)으로 미는 보정 [m]: "
                    "비우면 teleop.yaml (0). -0.03 ~ 0.03 밖이면 노드가 시작을 거부한다"
                ),
            ),
            DeclareLaunchArgument(
                "point_standoff",
                default_value="",
                description=(
                    "터치 이동이 점에서 멈출 거리 [m]: 비우면 teleop.yaml (0.03). "
                    "0.01~0.10 밖이면 노드가 시작을 거부한다"
                ),
            ),
            DeclareLaunchArgument(
                "mount",
                default_value="bench",
                description=(
                    "작업 공간: bench(기본, 작업대 위 팔만: 높이 하한 2 cm), vehicle(차체에 단 팔: "
                    "베이스 아래 바닥 2 cm 위까지, 차체·LiDAR 금지 상자). mm_teleop config 참고"
                ),
            ),
            OpaqueFunction(function=launch_setup),
        ]
    )
