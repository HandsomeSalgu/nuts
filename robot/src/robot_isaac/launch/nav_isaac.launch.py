"""Isaac 장면에서 저장한 지도로 Nav2 를 띄운다 (AMCL 위치 추정).

moveit_isaac.launch.py 가 떠 있는 상태에서 실행한다.
로봇이 원점에서 출발해야 AMCL 초기 위치가 맞는다.
  ros2 launch robot_isaac nav_isaac.launch.py
  ros2 launch robot_isaac nav_isaac.launch.py map:=<지도 yaml>
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.substitutions import LaunchConfiguration

SHARE = get_package_share_directory("robot_isaac")


def generate_launch_description():
    nav2 = get_package_share_directory("nav2_bringup")
    bringup = os.path.join(nav2, "launch", "bringup_launch.py")
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "map",
                default_value=os.path.join(SHARE, "maps", "factory.yaml"),
                description="지도 yaml (slam_isaac.launch.py 로 만든 것)",
            ),
            IncludeLaunchDescription(
                bringup,
                launch_arguments={
                    "map": LaunchConfiguration("map"),
                    "params_file": os.path.join(SHARE, "config", "nav2_isaac.yaml"),
                    "use_sim_time": "true",
                    "autostart": "true",
                }.items(),
            ),
        ]
    )
