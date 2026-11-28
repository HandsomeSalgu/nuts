"""실물 Nav2 주행: 저장한 지도 위에서 위치를 추정하고 목표까지 간다.

  ros2 launch mm_bringup nav.launch.py map:=$HOME/maps/room.yaml
  ros2 launch mm_bringup nav.launch.py map:=... foxglove:=true   # PC Foxglove 로 보기
  ros2 run mm_bringup nav_target.py save home                      # 지금 위치를 이름으로
  ros2 run mm_bringup nav_target.py go eq-lin-01.dock              # 이름으로 이동

인자
  map:=<지도 yaml>     필수. slam.launch.py 로 만들고 map_saver_cli 로 저장한 것
  base:=true           base.launch.py (base_bridge) 를 같이 띄운다. base_port:=/dev/base_mcu
  lidar:=true          d2_driver (/scan). port:=/dev/lidar.
                       드라이버가 오류로 끝나면 launch 도 끝낸다
  description:=true    robot_state_publisher (팔 launch 가 이미 내면 false)
  foxglove:=false      foxglove_bridge (:8765)
설정은 config/nav2.yaml (Nav2 1.3.13 Jazzy).
Pi 에 최소 묶음만 깔려 nav2_bringup 없이 노드를 직접 띄운다.
명령 흐름: controller·behavior → cmd_vel_nav → velocity_smoother → cmd_vel_smoothed
           → collision_monitor → cmd_vel → base_bridge (⚠️ collision_monitor 는 사람 검토 대상)
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    IncludeLaunchDescription,
    RegisterEventHandler,
    Shutdown,
)
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.substitutions import Command, FindExecutable, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

SHARE = get_package_share_directory("mm_bringup")
PARAMS = os.path.join(SHARE, "config", "nav2.yaml")
BT_XML = os.path.join(SHARE, "config", "bt", "navigate_no_backup.xml")
MODEL = os.path.join(get_package_share_directory("robot_description"), "urdf", "robot.urdf.xacro")
LOCALIZATION = ["map_server", "amcl"]
NAVIGATION = [
    "controller_server",
    "smoother_server",
    "planner_server",
    "behavior_server",
    "velocity_smoother",
    "collision_monitor",
    "bt_navigator",
    "waypoint_follower",
]


def _driver_exit(event, context):
    # /scan 없이 Nav2 만 떠 있지 않게 한다 (slam.launch.py 와 같은 이유)
    if event.returncode != 0:
        return Shutdown(reason=f"d2_driver 종료 (코드 {event.returncode})")
    return None


def _nav2_nodes():
    to_nav = [("cmd_vel", "cmd_vel_nav")]
    return [
        Node(
            package="nav2_map_server",
            executable="map_server",
            name="map_server",
            output="screen",
            parameters=[PARAMS, {"yaml_filename": LaunchConfiguration("map")}],
        ),
        Node(
            package="nav2_amcl",
            executable="amcl",
            name="amcl",
            output="screen",
            parameters=[PARAMS],
        ),
        Node(
            package="nav2_lifecycle_manager",
            executable="lifecycle_manager",
            name="lifecycle_manager_localization",
            output="screen",
            parameters=[{"autostart": True, "node_names": LOCALIZATION}],
        ),
        Node(
            package="nav2_controller",
            executable="controller_server",
            output="screen",
            parameters=[PARAMS],
            remappings=to_nav,
        ),
        Node(
            package="nav2_smoother",
            executable="smoother_server",
            output="screen",
            parameters=[PARAMS],
        ),
        Node(
            package="nav2_planner",
            executable="planner_server",
            output="screen",
            parameters=[PARAMS],
        ),
        Node(
            package="nav2_behaviors",
            executable="behavior_server",
            output="screen",
            parameters=[PARAMS],
            remappings=to_nav,
        ),
        Node(
            package="nav2_bt_navigator",
            executable="bt_navigator",
            output="screen",
            parameters=[PARAMS, {"default_nav_to_pose_bt_xml": BT_XML}],
        ),
        Node(
            package="nav2_waypoint_follower",
            executable="waypoint_follower",
            output="screen",
            parameters=[PARAMS],
        ),
        Node(
            package="nav2_velocity_smoother",
            executable="velocity_smoother",
            output="screen",
            parameters=[PARAMS],
            remappings=to_nav,  # cmd_vel_nav 를 받아 cmd_vel_smoothed 로 낸다
        ),
        Node(
            package="nav2_collision_monitor",
            executable="collision_monitor",
            output="screen",
            parameters=[PARAMS],  # cmd_vel_smoothed → cmd_vel (⚠️ 사람 검토)
        ),
        Node(
            package="nav2_lifecycle_manager",
            executable="lifecycle_manager",
            name="lifecycle_manager_navigation",
            output="screen",
            parameters=[{"autostart": True, "node_names": NAVIGATION}],
        ),
    ]


def generate_launch_description():
    description = ParameterValue(
        Command([FindExecutable(name="xacro"), " ", MODEL]), value_type=str
    )
    driver = Node(
        package="mm_drivers",
        executable="d2_driver.py",
        name="d2_driver",
        output="screen",
        parameters=[{"port": LaunchConfiguration("port")}],
        condition=IfCondition(LaunchConfiguration("lidar")),
    )
    return LaunchDescription(
        [
            DeclareLaunchArgument("map", description="지도 yaml (slam.launch.py + map_saver_cli)"),
            DeclareLaunchArgument(
                "base", default_value="true", description="base.launch.py 를 띄움"
            ),
            DeclareLaunchArgument(
                "base_port", default_value="/dev/base_mcu", description="NUCLEO #2 포트"
            ),
            DeclareLaunchArgument("lidar", default_value="true", description="d2_driver 를 띄움"),
            DeclareLaunchArgument("port", default_value="/dev/lidar", description="LiDAR(D2) 포트"),
            DeclareLaunchArgument(
                "description", default_value="true", description="robot_state_publisher 를 띄움"
            ),
            DeclareLaunchArgument(
                "foxglove", default_value="false", description="foxglove_bridge 실행 (:8765)"
            ),
            Node(
                package="robot_state_publisher",
                executable="robot_state_publisher",
                parameters=[{"robot_description": description}],
                condition=IfCondition(LaunchConfiguration("description")),
            ),
            driver,
            RegisterEventHandler(OnProcessExit(target_action=driver, on_exit=_driver_exit)),
            IncludeLaunchDescription(
                os.path.join(SHARE, "launch", "base.launch.py"),
                launch_arguments={
                    "description": "false",
                    "port": LaunchConfiguration("base_port"),
                }.items(),
                condition=IfCondition(LaunchConfiguration("base")),
            ),
            *_nav2_nodes(),
            Node(
                package="foxglove_bridge",
                executable="foxglove_bridge",
                parameters=[{"port": 8765, "send_buffer_limit": 50000000, "use_compression": True}],
                condition=IfCondition(LaunchConfiguration("foxglove")),
            ),
        ]
    )
