"""MoveIt 2 + Isaac Sim: Isaac 안의 ControllerManager에 제어기를 올리고 move_group을 실행한다.

ros2 launch robot_isaac moveit_isaac.launch.py
ros2 launch robot_isaac moveit_isaac.launch.py rosbridge:=true foxglove:=true  # 원격 확인
ros2 run robot_moveit_config plan_check.py plan

# 이번 주 MVP: MQTT 지시 → 팔 단순 수리 (Isaac 을 ISAAC_SPAWN=0.925,0,0 으로 띄운 상태)
ros2 launch robot_isaac moveit_isaac.launch.py mission:=true spawn:=0.925,0,0

# 조종 클라이언트 (mission 과 같이 못 켬): 관절 목표 입구·기록기·Servo.
# 브라우저 robot/tools/teleop_web/index.html 이 rosbridge 로 붙는다
ros2 launch robot_isaac moveit_isaac.launch.py teleop:=true rosbridge:=true

ros2_control_node는 띄우지 않는다 (Isaac Sim의 isaacsim.ros2.control이 ControllerManager를 가진다).
spawner는 Isaac이 다 뜰 때까지 기다린다 (VM 부팅 직후에는 1~2분 걸림).
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder

CONTROLLERS = ["joint_state_broadcaster", "arm_controller", "gripper_controller"]
CM_TIMEOUT = "300"  # [s]


def spawn_nodes(context):
    """world → odom 고정 TF(스폰 자세)와, mission:=true 면 팔 액션 서버 + MQTT 지시 실행 노드,
    teleop:=true 면 관절 목표 입구. 둘 다 같은 팔 제어기에 명령하므로 같이 켜지 않는다.

    /odom 은 로봇 시작 자세에서 0 이므로 스폰하면 world 와 어긋난다. 월드 마커는 world 로 낸다.
    """
    spawn = LaunchConfiguration("spawn").perform(context)
    x, y, yaw = (str(float(v)) for v in spawn.split(","))
    sim_time = {"use_sim_time": True}
    nodes = [
        Node(
            package="tf2_ros",
            executable="static_transform_publisher",
            arguments=["--x", x, "--y", y, "--yaw", yaw, "--frame-id", "world"]
            + ["--child-frame-id", "odom"],
            parameters=[sim_time],
        )
    ]
    mission = LaunchConfiguration("mission").perform(context).lower() == "true"
    teleop = LaunchConfiguration("teleop").perform(context).lower() == "true"
    if mission and teleop:
        raise RuntimeError("mission:=true 와 teleop:=true 는 같은 팔 제어기를 써서 같이 켤 수 없음")
    if teleop:
        recorder_config = os.path.join(
            get_package_share_directory("mm_connectivity"), "config", "recorder.yaml"
        )
        nodes += [
            Node(
                package="mm_connectivity",
                executable="joint_target_relay.py",
                parameters=[{"profile": "sim"}, sim_time],
                output="screen",
            ),
            # 시연 에피소드 기록기 (실물과 공용, 출처만 sim)
            Node(
                package="mm_connectivity",
                executable="recorder.py",
                parameters=[recorder_config, {"source": "sim"}, sim_time],
                output="screen",
            ),
            # 브라우저 키보드 TCP 조종: /ee_servo/twist → ee_twist_to_joint → Servo →
            # /servo/joint_command → servo_to_joint_target → /teleop/joint_target
            IncludeLaunchDescription(
                os.path.join(
                    get_package_share_directory("robot_moveit_config"),
                    "launch",
                    "servo.launch.py",
                ),
                launch_arguments={"command_out_topic": "/servo/joint_command"}.items(),
            ),
            Node(
                package="mm_connectivity",
                executable="servo_to_joint_target.py",
                parameters=[sim_time],
                output="screen",
            ),
            # 손목 영상 HTTP MJPEG (조종자가 모델과 같은 화면을 보고 시연한다).
            # http://<VM>:8080/stream?topic=/wrist/color/image_raw
            Node(
                package="web_video_server",
                executable="web_video_server",
                parameters=[{"port": 8080}, sim_time],
            ),
        ]
    if mission:
        config = os.path.join(
            get_package_share_directory("robot_isaac"), "config", "sim_mission.yaml"
        )
        # 브로커·로봇 ID 를 바꾸는 덮어쓰기 파일 (예: dev 서버). 비밀번호는 MQTT_PASSWORD 로만
        extra = LaunchConfiguration("mission_config").perform(context)
        nodes += [
            Node(
                package="robot_moveit_config",
                executable="ee_goal_server.py",
                parameters=[sim_time],
                output="screen",
            ),
            Node(
                package="robot_isaac",
                executable="sim_mission.py",
                parameters=[config, *([extra] if extra else []), {"spawn": spawn}],
                output="screen",
            ),
        ]
    return nodes


def generate_launch_description():
    moveit_config = (
        MoveItConfigsBuilder("mobile_manipulator", package_name="robot_moveit_config")
        .robot_description(file_path="config/mobile_manipulator.urdf.xacro")
        .robot_description_semantic(file_path="config/mobile_manipulator.srdf")
        .robot_description_kinematics(file_path="config/kinematics.yaml")
        .joint_limits(file_path="config/joint_limits.yaml")
        .trajectory_execution(file_path="config/moveit_controllers.yaml")
        .planning_pipelines(pipelines=["ompl"])
        .to_moveit_configs()
    )
    sim_time = {"use_sim_time": True}
    rosbridge = IfCondition(LaunchConfiguration("rosbridge"))

    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "rosbridge", default_value="false", description="rosbridge WebSocket(9090) 실행"
            ),
            DeclareLaunchArgument(
                "foxglove", default_value="false", description="foxglove_bridge 실행 (:8765)"
            ),
            DeclareLaunchArgument(
                "spawn",
                default_value="0,0,0",
                description="Isaac 로봇 시작 자세 'x,y,yaw' (isaac_up.sh ISAAC_SPAWN 과 같게)",
            ),
            DeclareLaunchArgument(
                "mission",
                default_value="false",
                description="MQTT 지시 실행(sim_mission.py) + 팔 액션 서버(ee_goal_server.py)",
            ),
            DeclareLaunchArgument(
                "mission_config",
                default_value="",
                description="sim_mission.yaml 위에 덮어쓸 파라미터 파일 (dev 서버 접속 등)",
            ),
            DeclareLaunchArgument(
                "teleop",
                default_value="false",
                description="조종 클라이언트 관절 목표 입구 + 시연 기록기(recorder)",
            ),
            OpaqueFunction(function=spawn_nodes),
            DeclareLaunchArgument(
                "world_markers",
                default_value="true",
                description="공장 월드 SDF를 /world_markers(MarkerArray)로 내보내기",
            ),
            Node(
                package="robot_state_publisher",
                executable="robot_state_publisher",
                parameters=[moveit_config.robot_description, sim_time],
                output="screen",
            ),
            *[
                Node(
                    package="controller_manager",
                    executable="spawner",
                    arguments=[name, "--controller-manager-timeout", CM_TIMEOUT],
                )
                for name in CONTROLLERS
            ],
            Node(
                package="moveit_ros_move_group",
                executable="move_group",
                parameters=[moveit_config.to_dict(), sim_time],
                output="screen",
            ),
            # 실기 base_bridge 의 오도메트리 대신 (바퀴 각도 적분 → /odom/wheel, 임시로 /odom·TF)
            Node(
                package="robot_isaac",
                executable="wheel_odom.py",
                parameters=[sim_time],
            ),
            # Isaac 의 한 바퀴 스캔에서 정면 ±60° 만 잘라 /scan (실기 d2_driver 대신)
            Node(
                package="robot_isaac",
                executable="scan_crop.py",
                parameters=[sim_time],
            ),
            Node(
                package="robot_isaac",
                executable="world_markers.py",
                parameters=[{"frame_id": "world"}, sim_time],
                condition=IfCondition(LaunchConfiguration("world_markers")),
            ),
            Node(
                package="rosbridge_server",
                executable="rosbridge_websocket",
                parameters=[{"port": 9090}, sim_time],
                condition=rosbridge,
            ),
            Node(
                package="rosapi",
                executable="rosapi_node",
                parameters=[sim_time],
                condition=rosbridge,
            ),
            Node(
                package="foxglove_bridge",
                executable="foxglove_bridge",
                # Tailscale 중계(지연 ~100ms)로 볼 때 대기열이 넘치지 않게 버퍼를 늘리고 압축한다
                parameters=[
                    {"port": 8765, "send_buffer_limit": 50000000, "use_compression": True},
                    sim_time,
                ],
                condition=IfCondition(LaunchConfiguration("foxglove")),
            ),
        ]
    )
