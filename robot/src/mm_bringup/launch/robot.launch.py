"""실물 로봇 전체를 한 번에 띄운다 (프로세스 통합).
Pi 가 켜지면 systemd 사용자 서비스 robot/rpi/systemd/mm-robot.service 가 이것을 띄워,
사람이 ssh 로 들어가지 않아도 서버(MQTT·영상 중계)와 조종 화면(rosbridge)이 바로 붙는다
(robot/rpi/README.md '자동 시작').

  ros2 launch mm_bringup robot.launch.py              # 전체 (서비스와 같음)
  ros2 launch mm_bringup robot.launch.py base:=false  # 차체 빼고 (차체 MCU 가 꺼져 있을 때)

띄우는 것
  팔 (robot_moveit_config teleop_real.launch.py, arm:=true): hardware:=real,
     손목 카메라·터치 이동·머리 카메라. robot_state_publisher(차체·센서까지 든 전체 모델),
     ros2_control, teleop_node, touch_target, 녹화기, web_video_server(:8080), rosbridge(:9090).
     ⚠️ 팔 토크는 부팅 때 꺼져 있고 첫 조종 세션 시작 때 켜진다 (-207 팔 토크 MR, 사람 검토 대상)
  차체 (base.launch.py, base:=true): base_bridge. MCU 는 DISABLED 로 시작한다 (켜기는 /base/enable).
     모델 TF 는 팔 launch 가 내므로 description:=false (팔을 빼면 차체 launch 가 낸다)
  서버 연결 (mm_connectivity mqtt_bridge, mqtt:=true): 지시·상태 MQTT. 단계 실행은 아직 stub (-63).
     비밀번호는 환경 변수 MQTT_PASSWORD (서비스는 ~/.config/mm/robot.env 에서 읽는다)

인자
  arm:=true  base:=true  mqtt:=true
  mount:=vehicle  팔 작업 공간 (mm_teleop README 질문 24). 팔을 작업대에 두었으면 bench

한 부분이 죽어도 나머지는 그대로 둔다. 차체 MCU 가 빠졌다고 전체를 끄면 들고 있던 팔이 힘을 잃는다
(바퀴는 MCU 의 명령 끊김 정지로 선다). 그래서 차체는 exit_on_bridge_error:=false 로 띄운다.
LiDAR·SLAM·Nav2 는 아직 넣지 않는다 (-65·-66 실물 시험 뒤).
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    GroupAction,
    IncludeLaunchDescription,
    OpaqueFunction,
)
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

# 팔 launch 에 넘기는 값 (mount 는 인자로 받는다). 팔과 차체 launch 가 둘 다 port 인자를 쓰므로
# 포트를 따로 적어 넘기고, include 를 범위 그룹(scoped)에 넣어 한쪽 인자가 다른 쪽으로
# 새지 않게 한다 (새면 차체 브리지가 팔 서보 버스를 연다)
ARM_ARGS = {
    "hardware": "real",
    # ⚠️ 토크를 첫 세션 시작 때 켜는 것은 joint 입력에서만 한다 (tcp 는 launch 때 켠다)
    "input": "joint",
    "camera": "true",
    "touch": "true",
    "head_camera": "true",
    "port": "/dev/servo_bus",
}
BASE_PORT = "/dev/base_mcu"
MOUNTS = ("bench", "vehicle")


def _flag(context, name: str) -> bool:
    value = LaunchConfiguration(name).perform(context).lower()
    if value not in ("true", "false"):
        raise RuntimeError(f"{name}:={value} 거부: true 또는 false")
    return value == "true"


def _include(package: str, name: str, arguments: dict) -> GroupAction:
    source = PythonLaunchDescriptionSource(
        os.path.join(get_package_share_directory(package), "launch", name)
    )
    return GroupAction(
        [IncludeLaunchDescription(source, launch_arguments=arguments.items())], scoped=True
    )


def _parts(context):
    arm, base, mqtt = (_flag(context, name) for name in ("arm", "base", "mqtt"))
    mount = LaunchConfiguration("mount").perform(context)
    if mount not in MOUNTS:
        raise RuntimeError(f"mount:={mount} 거부: {', '.join(MOUNTS)} 중 하나")
    actions = []
    if arm:
        actions.append(
            _include("robot_moveit_config", "teleop_real.launch.py", {**ARM_ARGS, "mount": mount})
        )
    if base:
        base_args = {
            "port": BASE_PORT,
            "description": "false" if arm else "true",
            "exit_on_bridge_error": "false",
        }
        actions.append(_include("mm_bringup", "base.launch.py", base_args))
    if mqtt:
        config = os.path.join(
            get_package_share_directory("mm_connectivity"), "config", "mqtt_bridge.yaml"
        )
        actions.append(
            Node(
                package="mm_connectivity",
                executable="mqtt_bridge.py",
                parameters=[config],
                output="screen",
            )
        )
    return actions


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "arm", default_value="true", description="팔·카메라·조종 화면 연결"
            ),
            DeclareLaunchArgument("base", default_value="true", description="차체 base_bridge"),
            DeclareLaunchArgument("mqtt", default_value="true", description="서버 MQTT 브릿지"),
            DeclareLaunchArgument(
                "mount", default_value="vehicle", description="팔 작업 공간: bench | vehicle"
            ),
            OpaqueFunction(function=_parts),
        ]
    )
