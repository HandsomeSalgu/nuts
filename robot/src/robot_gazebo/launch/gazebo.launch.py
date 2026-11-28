"""Gazebo(Harmonic)에 모델을 띄우고 ROS 2와 연결한다.

ros2 launch robot_gazebo gazebo.launch.py                 # 전체 로봇, 화면 없이 (기본)
ros2 launch robot_gazebo gazebo.launch.py model:=arm      # 팔 단독 (world 고정)
ros2 launch robot_gazebo gazebo.launch.py model:=ros2_control  # 팔을 ros2_control로
ros2 launch robot_gazebo gazebo.launch.py gui:=true       # Gazebo 화면 포함
ros2 launch robot_gazebo gazebo.launch.py rosbridge:=true # WebSocket 9090 (roslibpy 등)
ros2 launch robot_gazebo gazebo.launch.py world:=<경로>   # 다른 월드 (기본: so101_light.sdf)
# 화면 없이 카메라 녹화 (render 그룹 권한 필요). 센서 시스템이 있는 월드면
# --headless-rendering을 자동으로 붙인다:
ros2 launch robot_gazebo gazebo.launch.py world:=<factory_capture.sdf 경로>

팔 관절 명령 (model:=robot|arm): /so101/<관절>/cmd_pos (std_msgs/Float64, rad), 상태: /joint_states
팔 관절 명령 (model:=ros2_control): Gazebo 안의 controller_manager가 받음.
  제어기 띄우기·MoveIt 연결은 moveit_gazebo.launch.py
차체 (model:=robot|ros2_control): /cmd_vel (geometry_msgs/Twist) 입력, /odom 출력
LiDAR (model:=robot|ros2_control): /scan (sensor_msgs/LaserScan, 프레임 lidar_link)
  월드에 센서 시스템이 있어야 나온다 (factory.sdf)
"""

import os
import re

import xacro
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    AppendEnvironmentVariable,
    DeclareLaunchArgument,
    IncludeLaunchDescription,
    OpaqueFunction,
)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]
# model 인자 -> (xacro 파일, Gazebo 엔티티 이름, 팔 관절을 토픽(cmd_pos)으로 움직이는지)
MODELS = {
    "robot": ("robot.gazebo.urdf.xacro", "mobile_manipulator", True),
    "arm": ("so101_arm_standalone.gazebo.urdf.xacro", "so101", True),
    "ros2_control": ("robot.ros2_control.gazebo.urdf.xacro", "mobile_manipulator", False),
}


def _sim(context):
    xacro_file, entity, arm_topics = MODELS[LaunchConfiguration("model").perform(context)]
    robot_description = xacro.process_file(
        os.path.join(get_package_share_directory("robot_gazebo"), "urdf", xacro_file)
    ).toxml()

    # 월드는 MoveIt 도달성 검사(reach_check.py)도 읽으므로 robot_description에 둔다
    world = LaunchConfiguration("world").perform(context) or os.path.join(
        get_package_share_directory("robot_description"), "worlds", "so101_light.sdf"
    )
    with open(world) as f:
        world_sdf = f.read()
    world_name = re.search(r'<world\s+name="([^"]+)"', world_sdf).group(1)

    gz_args = f"-r {world}"
    gz_extra = LaunchConfiguration("gz_extra").perform(context)
    if LaunchConfiguration("gui").perform(context).lower() != "true":
        gz_args = f"-s {gz_args}"
        # 렌더링 센서(LiDAR·카메라)는 화면 없이도 렌더링이 필요하다 (render 그룹 권한 필요)
        if "gz-sim-sensors-system" in world_sdf and "--headless-rendering" not in gz_extra:
            gz_extra = f"--headless-rendering {gz_extra}".strip()
    if gz_extra:
        gz_args = f"{gz_extra} {gz_args}"

    # ros2_control 모드에서는 /joint_states를 joint_state_broadcaster가 낸다
    joint_state = f"/world/{world_name}/model/{entity}/joint_state"
    bridge_args = ["/clock@rosgraph_msgs/msg/Clock[gz.msgs.Clock"]
    if arm_topics:
        bridge_args += [f"{joint_state}@sensor_msgs/msg/JointState[gz.msgs.Model"]
        bridge_args += [f"/so101/{j}/cmd_pos@std_msgs/msg/Float64]gz.msgs.Double" for j in JOINTS]
    if entity == "mobile_manipulator":
        bridge_args += [
            "/cmd_vel@geometry_msgs/msg/Twist]gz.msgs.Twist",
            "/odom@nav_msgs/msg/Odometry[gz.msgs.Odometry",
            "/scan@sensor_msgs/msg/LaserScan[gz.msgs.LaserScan",
        ]

    return [
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(
                    get_package_share_directory("ros_gz_sim"), "launch", "gz_sim.launch.py"
                )
            ),
            launch_arguments={"gz_args": gz_args}.items(),
        ),
        Node(
            package="robot_state_publisher",
            executable="robot_state_publisher",
            # publish_frequency 기본값(20 Hz)이면 /tf가 20 Hz 이하로 묶여 원격 시각화가 끊겨 보인다
            parameters=[
                {
                    "robot_description": robot_description,
                    "use_sim_time": True,
                    "publish_frequency": 50.0,
                }
            ],
            output="screen",
        ),
        Node(
            package="ros_gz_sim",
            executable="create",
            arguments=["-topic", "robot_description", "-name", entity, "-z", "0.0"],
            output="screen",
        ),
        Node(
            package="ros_gz_bridge",
            executable="parameter_bridge",
            arguments=bridge_args,
            remappings=[(joint_state, "/joint_states")],
            output="screen",
        ),
    ]


def generate_launch_description():
    pkg_share = get_package_share_directory("robot_description")
    rosbridge = IfCondition(LaunchConfiguration("rosbridge"))

    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "model", default_value="robot", choices=list(MODELS), description="띄울 모델"
            ),
            DeclareLaunchArgument("gui", default_value="false", description="Gazebo 화면 표시"),
            DeclareLaunchArgument(
                "world", default_value="", description="월드 SDF 경로 (기본: so101_light.sdf)"
            ),
            DeclareLaunchArgument(
                "rosbridge", default_value="false", description="rosbridge WebSocket(9090) 실행"
            ),
            DeclareLaunchArgument(
                "gz_extra",
                default_value="",
                description="gz sim 추가 인자 (예: --headless-rendering)",
            ),
            # package://robot_description/... 메쉬 경로를 Gazebo가 찾도록 한다
            AppendEnvironmentVariable("GZ_SIM_RESOURCE_PATH", os.path.dirname(pkg_share)),
            OpaqueFunction(function=_sim),
            Node(
                package="rosbridge_server",
                executable="rosbridge_websocket",
                parameters=[{"port": 9090, "use_sim_time": True}],
                condition=rosbridge,
                output="screen",
            ),
            Node(
                package="rosapi",
                executable="rosapi_node",
                parameters=[{"use_sim_time": True}],
                condition=rosbridge,
            ),
        ]
    )
