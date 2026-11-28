"""MoveIt 2 + Gazebo: MoveIt이 계획한 궤적으로 Gazebo 팔을 움직인다.

ros2 launch robot_gazebo moveit_gazebo.launch.py                  # 화면 없이 (기본: 공장 월드)
ros2 launch robot_gazebo moveit_gazebo.launch.py foxglove:=true   # Lichtblick 원격 확인 (:8765)

robot_moveit_config/demo.launch.py와 같은 제어기·move_group을 쓰고, 하드웨어만 mock 대신 Gazebo다.
controller_manager는 Gazebo 안(gz_ros2_control)에서 돌므로 ros2_control_node를 띄우지 않는다.
계획·실행 확인: ros2 run robot_moveit_config plan_check.py plan
시연: ros2 run robot_moveit_config reach_demo.py --touch 3
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder

CONTROLLERS = ["joint_state_broadcaster", "arm_controller", "gripper_controller"]


def generate_launch_description():
    world = os.path.join(get_package_share_directory("robot_description"), "worlds", "factory.sdf")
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

    return LaunchDescription(
        [
            DeclareLaunchArgument("world", default_value=world, description="월드 SDF 경로"),
            DeclareLaunchArgument(
                "foxglove", default_value="false", description="foxglove_bridge 실행 (:8765)"
            ),
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(
                    os.path.join(
                        get_package_share_directory("robot_gazebo"), "launch", "gazebo.launch.py"
                    )
                ),
                launch_arguments={
                    "model": "ros2_control",
                    "world": LaunchConfiguration("world"),
                }.items(),
            ),
            # Gazebo가 모델을 스폰해 controller_manager가 뜰 때까지 기다린다
            Node(
                package="controller_manager",
                executable="spawner",
                arguments=[*CONTROLLERS, "--controller-manager-timeout", "120"],
                parameters=[{"use_sim_time": True}],
            ),
            Node(
                package="moveit_ros_move_group",
                executable="move_group",
                parameters=[
                    moveit_config.to_dict(),
                    {"publish_robot_description_semantic": True, "use_sim_time": True},
                ],
                output="screen",
            ),
            Node(
                package="foxglove_bridge",
                executable="foxglove_bridge",
                parameters=[{"port": 8765, "use_sim_time": True}],
                condition=IfCondition(LaunchConfiguration("foxglove")),
            ),
        ]
    )
