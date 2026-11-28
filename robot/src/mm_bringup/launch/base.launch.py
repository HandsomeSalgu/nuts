"""실물 차체: base_bridge (NUCLEO #2 ↔ /odom/wheel·/cmd_vel) 를 띄운다.

  ros2 launch mm_bringup base.launch.py                    # 차체만 (+ 모델 TF)
  ros2 launch mm_bringup base.launch.py port:=/dev/pts/5   # 가짜 MCU (mm_drivers fake_base_mcu.py)
  ros2 run mm_drivers base_teleop_key.py                   # 키보드 조종 (다른 터미널)

인자
  port:=/dev/base_mcu  NUCLEO #2 포트
  description:=true    robot_state_publisher 로 모델 TF 를 낸다.
                       팔 launch·slam.launch.py 가 이미 내면 false
  foxglove:=false      foxglove_bridge(:8765)
  exit_on_bridge_error:=true  브리지가 오류로 끝나면(포트 오류·끊김) launch 도 끝낸다.
                       robot.launch.py(자동 시작)는 false: 차체 때문에 팔까지 끄지 않는다
설정은 config/base.yaml.
slam.launch.py odom:=wheel 은 이 launch 를 description:=false 로 같이 띄운다.
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, RegisterEventHandler, Shutdown
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.substitutions import Command, FindExecutable, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue

CONFIG = os.path.join(get_package_share_directory("mm_bringup"), "config", "base.yaml")
MODEL = os.path.join(get_package_share_directory("robot_description"), "urdf", "robot.urdf.xacro")


def _bridge_exit(event, context):
    # MCU 없이 다른 노드만 떠 있지 않게 한다 (포트 오류·연결 끊김이면 종료 코드 1).
    # Ctrl-C 로 끝날 때(0)는 launch 가 이미 끝나는 중이라 다시 끝내지 않는다
    if event.returncode != 0:
        return Shutdown(reason=f"base_bridge 종료 (코드 {event.returncode})")
    return None


def generate_launch_description():
    description = ParameterValue(
        Command([FindExecutable(name="xacro"), " ", MODEL]), value_type=str
    )
    bridge = Node(
        package="mm_drivers",
        executable="base_bridge.py",
        name="base_bridge",
        output="screen",
        parameters=[CONFIG, {"port": LaunchConfiguration("port")}],
    )
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "port", default_value="/dev/base_mcu", description="NUCLEO #2 포트"
            ),
            DeclareLaunchArgument(
                "description", default_value="true", description="robot_state_publisher 를 띄움"
            ),
            DeclareLaunchArgument(
                "foxglove", default_value="false", description="foxglove_bridge 실행 (:8765)"
            ),
            DeclareLaunchArgument(
                "exit_on_bridge_error",
                default_value="true",
                description="base_bridge 가 오류로 끝나면 launch 도 끝냄",
            ),
            bridge,
            # exit_on_bridge_error:=false(로봇 전체 launch)면 걸지 않는다: 차체 때문에 팔까지 끄면
            # 들고 있던 팔이 힘을 잃는다 (바퀴는 MCU 명령 끊김으로 선다). 조건은 launch 때 본다
            RegisterEventHandler(
                OnProcessExit(target_action=bridge, on_exit=_bridge_exit),
                condition=IfCondition(LaunchConfiguration("exit_on_bridge_error")),
            ),
            Node(
                package="robot_state_publisher",
                executable="robot_state_publisher",
                parameters=[{"robot_description": description}],
                condition=IfCondition(LaunchConfiguration("description")),
            ),
            Node(
                package="foxglove_bridge",
                executable="foxglove_bridge",
                parameters=[{"port": 8765, "send_buffer_limit": 50000000, "use_compression": True}],
                condition=IfCondition(LaunchConfiguration("foxglove")),
            ),
        ]
    )
