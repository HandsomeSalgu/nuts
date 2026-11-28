"""RViz로 모델 확인: robot_state_publisher + joint_state_publisher_gui + rviz2.

ros2 launch robot_description display.launch.py              # 전체 로봇 (차체 + 팔)
ros2 launch robot_description display.launch.py model:=arm    # 팔 단독
"""

import os

import xacro
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

MODELS = {
    "robot": ("robot.urdf.xacro", "base_footprint"),
    "arm": ("so101_arm_standalone.urdf.xacro", "world"),
}


def _nodes(context):
    pkg_share = get_package_share_directory("robot_description")
    xacro_file, fixed_frame = MODELS[LaunchConfiguration("model").perform(context)]
    path = os.path.join(pkg_share, "urdf", xacro_file)
    robot_description = xacro.process_file(path).toxml()
    return [
        Node(
            package="robot_state_publisher",
            executable="robot_state_publisher",
            parameters=[{"robot_description": robot_description}],
            output="screen",
        ),
        Node(package="joint_state_publisher_gui", executable="joint_state_publisher_gui"),
        Node(
            package="rviz2",
            executable="rviz2",
            arguments=[
                "-d",
                os.path.join(pkg_share, "config", "so101.rviz"),
                "--fixed-frame",
                fixed_frame,
            ],
        ),
    ]


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "model", default_value="robot", choices=list(MODELS), description="표시할 모델"
            ),
            OpaqueFunction(function=_nodes),
        ]
    )
