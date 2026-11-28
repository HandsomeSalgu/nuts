"""실물 로봇 SLAM: slam_toolbox 로 지도를 만든다.

  ros2 launch mm_bringup slam.launch.py                  # odom:=none, 손으로 밀며
  ros2 launch mm_bringup slam.launch.py foxglove:=true   # 지도를 PC Foxglove 로 실시간 보기
  ros2 run nav2_map_server map_saver_cli -f ~/maps/<이름>  # 지도 저장 (다른 터미널)

인자
  odom:=none   odom → base_footprint 를 고정(정적 TF)하고 config/slam_no_odom.yaml 을 겹친다
               (질문 29 (다)). 차체 오도메트리 없이 스캔 맞추기만으로 위치를 찾으므로
               천천히 민다 (README).
  odom:=wheel  base.launch.py(base_bridge)를 같이 띄워 odom → base_footprint 를
               바퀴 오도메트리로 낸다. 키보드 조종은 ros2 run mm_drivers base_teleop_key.py.
  base_port:=/dev/base_mcu  odom:=wheel 일 때 NUCLEO #2 포트
  lidar:=true  d2_driver(/scan)를 같이 띄운다 (port:=/dev/lidar). 드라이버가 끝나면 launch 도
               끝낸다.
  description:=true  robot_state_publisher 로 모델 TF(base_footprint → lidar_link 등)를 낸다.
               팔 launch(teleop_real)가 같은 TF 를 이미 내고 있으면 false.
  foxglove:=true  foxglove_bridge(:8765)를 같이 띄운다. PC 에서 ws://<Pi 주소>:8765 로 붙어
               /map·/scan·TF 를 본다.
설정은 config/slam.yaml (Isaac 과 같은 값에서 시작).
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument,
    EmitEvent,
    IncludeLaunchDescription,
    OpaqueFunction,
    RegisterEventHandler,
    Shutdown,
)
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.events import matches_action
from launch.substitutions import Command, FindExecutable, LaunchConfiguration
from launch_ros.actions import LifecycleNode, Node
from launch_ros.event_handlers import OnStateTransition
from launch_ros.events.lifecycle import ChangeState
from launch_ros.parameter_descriptions import ParameterValue
from lifecycle_msgs.msg import Transition

CONFIG = os.path.join(get_package_share_directory("mm_bringup"), "config")
LAUNCH = os.path.join(get_package_share_directory("mm_bringup"), "launch")
MODEL = os.path.join(get_package_share_directory("robot_description"), "urdf", "robot.urdf.xacro")
ODOM_MODES = ("none", "wheel")


def _slam(context):
    odom = LaunchConfiguration("odom").perform(context)
    if odom not in ODOM_MODES:
        raise ValueError(f"odom 은 {ODOM_MODES} 중 하나: {odom}")
    params = [os.path.join(CONFIG, "slam.yaml")]
    actions = []
    if odom == "wheel":
        # 모델 TF 는 이 launch 의 robot_state_publisher 가 낸다
        actions.append(
            IncludeLaunchDescription(
                os.path.join(LAUNCH, "base.launch.py"),
                launch_arguments={
                    "description": "false",
                    "port": LaunchConfiguration("base_port"),
                }.items(),
            )
        )
    if odom == "none":
        params.append(os.path.join(CONFIG, "slam_no_odom.yaml"))
        actions.append(
            Node(
                package="tf2_ros",
                executable="static_transform_publisher",
                name="odom_fixed",
                arguments=["--frame-id", "odom", "--child-frame-id", "base_footprint"],
            )
        )
    slam = LifecycleNode(
        package="slam_toolbox",
        executable="async_slam_toolbox_node",
        name="slam_toolbox",
        namespace="",
        output="screen",
        parameters=[*params, {"use_sim_time": False, "use_lifecycle_manager": False}],
    )

    def change(transition):
        return EmitEvent(
            event=ChangeState(lifecycle_node_matcher=matches_action(slam), transition_id=transition)
        )

    # slam_toolbox 2.8(Jazzy)는 lifecycle 노드라 configure → activate 를 보낸다
    # (slam_toolbox 의 online_async_launch.py 와 같은 순서)
    activate = RegisterEventHandler(
        OnStateTransition(
            target_lifecycle_node=slam,
            start_state="configuring",
            goal_state="inactive",
            entities=[change(Transition.TRANSITION_ACTIVATE)],
        )
    )
    return [*actions, slam, change(Transition.TRANSITION_CONFIGURE), activate]


def _driver_exit(event, context):
    # /scan 없이 SLAM 만 떠 있지 않게 한다
    # (포트 오류·연결 끊김이면 드라이버가 종료 코드 1로 끝난다).
    # Ctrl-C 로 끝날 때(0)는 launch 가 이미 끝나는 중이라 다시 끝내지 않는다
    # (두 번 끝내면 오류 로그가 남는다)
    if event.returncode != 0:
        return Shutdown(reason=f"d2_driver 종료 (코드 {event.returncode})")
    return None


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
            DeclareLaunchArgument("odom", default_value="none", description="none | wheel"),
            DeclareLaunchArgument(
                "base_port",
                default_value="/dev/base_mcu",
                description="odom:=wheel 의 NUCLEO #2 포트",
            ),
            DeclareLaunchArgument("lidar", default_value="true", description="d2_driver 를 띄움"),
            DeclareLaunchArgument("port", default_value="/dev/lidar", description="D2 포트"),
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
            OpaqueFunction(function=_slam),
            Node(
                package="foxglove_bridge",
                executable="foxglove_bridge",
                # Tailscale 중계(지연 ~100ms)로 볼 때 대기열이 넘치지 않게 버퍼를 늘리고 압축한다
                # (robot_isaac moveit_isaac.launch.py 와 같은 값)
                parameters=[{"port": 8765, "send_buffer_limit": 50000000, "use_compression": True}],
                condition=IfCondition(LaunchConfiguration("foxglove")),
            ),
        ]
    )
