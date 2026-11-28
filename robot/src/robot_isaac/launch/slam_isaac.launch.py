"""Isaac 장면에서 slam_toolbox 로 지도를 만든다.

moveit_isaac.launch.py 가 떠 있는 상태에서 실행하고, 로봇을 /cmd_vel 로 움직인 뒤 지도를 저장한다.
  ros2 launch robot_isaac slam_isaac.launch.py
  ros2 run nav2_map_server map_saver_cli -f <경로>/factory --ros-args -p use_sim_time:=true
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription

SLAM_PARAMS = os.path.join(get_package_share_directory("robot_isaac"), "config", "slam_isaac.yaml")


def generate_launch_description():
    online_async = os.path.join(
        get_package_share_directory("slam_toolbox"), "launch", "online_async_launch.py"
    )
    return LaunchDescription(
        [
            IncludeLaunchDescription(
                online_async,
                launch_arguments={"slam_params_file": SLAM_PARAMS, "use_sim_time": "true"}.items(),
            )
        ]
    )
