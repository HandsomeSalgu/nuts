"""MoveIt 2 데모: 모의 하드웨어(ros2_control) + move_group + RViz.

ros2 launch robot_moveit_config demo.launch.py                  # RViz 포함
ros2 launch robot_moveit_config demo.launch.py rviz:=false      # 화면 없이 (집 노트북 과열 방지)
ros2 launch robot_moveit_config demo.launch.py foxglove:=true   # Lichtblick 원격 확인 (:8765)

계획·실행 확인: ros2 run robot_moveit_config plan_check.py plan
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder

CONTROLLERS = ["joint_state_broadcaster", "arm_controller", "gripper_controller"]


def generate_launch_description():
    pkg_share = get_package_share_directory("robot_moveit_config")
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
            parameters=[os.path.join(pkg_share, "config", "ros2_controllers.yaml")],
            remappings=[("~/robot_description", "/robot_description")],
            output="screen",
        ),
        *[
            Node(package="controller_manager", executable="spawner", arguments=[name])
            for name in CONTROLLERS
        ],
        Node(
            package="moveit_ros_move_group",
            executable="move_group",
            parameters=[moveit_config.to_dict(), {"publish_robot_description_semantic": True}],
            output="screen",
        ),
        Node(
            package="rviz2",
            executable="rviz2",
            arguments=["-d", os.path.join(pkg_share, "config", "moveit.rviz")],
            parameters=[
                moveit_config.robot_description,
                moveit_config.robot_description_semantic,
                moveit_config.robot_description_kinematics,
                moveit_config.planning_pipelines,
                moveit_config.joint_limits,
            ],
            condition=IfCondition(LaunchConfiguration("rviz")),
        ),
        Node(
            package="foxglove_bridge",
            executable="foxglove_bridge",
            parameters=[{"port": 8765}],
            condition=IfCondition(LaunchConfiguration("foxglove")),
        ),
    ]
    return LaunchDescription(
        [
            DeclareLaunchArgument("rviz", default_value="true", description="RViz 실행"),
            DeclareLaunchArgument(
                "foxglove", default_value="false", description="foxglove_bridge 실행 (:8765)"
            ),
            *nodes,
        ]
    )
