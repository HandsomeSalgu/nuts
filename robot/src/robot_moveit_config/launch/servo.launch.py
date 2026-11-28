"""MoveIt Servo (실시간 조종).

move_group 과 팔 제어기(arm_controller)가 떠 있는 상태에서 실행한다
(demo, moveit_gazebo, moveit_isaac 공통).
  ros2 launch robot_moveit_config servo.launch.py
  ros2 run robot_moveit_config ee_servo_jog.py

5축 팔이라 Servo 는 관절 조그 모드로 쓰고, TCP 속도(/ee_servo/twist)는 ee_twist_to_joint.py 가
관절 속도로 바꿔 넘긴다 (Servo twist 모드는 6축 미만 팔에서 늘 특이점 정지).

command_out_topic: Servo 출력(JointTrajectory) 토픽. 기본은 팔 제어기로 바로 보낸다.
조종 클라이언트는 /servo/joint_command 로 받아 /teleop/joint_target 으로 모은다.

self_collision_proximity / scene_collision_proximity: 충돌 감속 시작 거리 [m]. 기본은 servo.yaml 값.
11/02: 3 cm 로 올리면 LiDAR↔shoulder_link(6.4 mm~)·base_link↔shoulder_link(16 mm~) 가 늘 안쪽이라
팔이 전혀 움직이지 않았다. 두 쌍은 어깨 좌우 전 범위에서 닿지 않지만 SRDF 에서 뺄지는 미정.
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_param_builder import ParameterBuilder
from launch_ros.actions import Node
from moveit_configs_utils import MoveItConfigsBuilder

# Servo 는 매 주기(10 ms) IK 를 부르므로 move_group 용 설정(전역 탐색, 0.2 s)은 너무 무겁다.
# Servo 노드에만 지역 탐색·짧은 제한 시간을 준다
SERVO_KINEMATICS = {
    "robot_description_kinematics": {
        "arm": {
            "kinematics_solver": "pick_ik/PickIkPlugin",
            "kinematics_solver_timeout": 0.005,
            "mode": "local",
            "position_scale": 1.0,
            "rotation_scale": 0.5,
            "position_threshold": 0.001,
            "orientation_threshold": 0.01,
            "cost_threshold": 0.001,
            "minimal_displacement_weight": 0.0,
            "gd_step_size": 0.0001,
        }
    }
}


def generate_launch_description():
    moveit_config = (
        MoveItConfigsBuilder("mobile_manipulator", package_name="robot_moveit_config")
        .robot_description(file_path="config/mobile_manipulator.urdf.xacro")
        .robot_description_semantic(file_path="config/mobile_manipulator.srdf")
        .joint_limits(file_path="config/joint_limits.yaml")
        # 지정하지 않으면 기본 파이프라인 목록에 Pilz 가 들어가 없는 설정 파일을 찾는다
        .planning_pipelines(pipelines=["ompl"])
        .to_moveit_configs()
    )
    servo_params = {
        "moveit_servo": ParameterBuilder("robot_moveit_config").yaml("config/servo.yaml").to_dict()
    }
    servo_params["moveit_servo"]["command_out_topic"] = LaunchConfiguration("command_out_topic")
    # 충돌 감속 거리: 기본값은 servo.yaml 값 그대로, 인자로만 덮어쓴다
    proximity_args = []
    for arg, key in (
        ("self_collision_proximity", "self_collision_proximity_threshold"),
        ("scene_collision_proximity", "scene_collision_proximity_threshold"),
    ):
        proximity_args.append(
            DeclareLaunchArgument(
                arg,
                default_value=str(servo_params["moveit_servo"][key]),
                description=f"{key} [m] (기본 servo.yaml)",
            )
        )
        servo_params["moveit_servo"][key] = LaunchConfiguration(arg)
    return LaunchDescription(
        [
            *proximity_args,
            DeclareLaunchArgument("use_sim_time", default_value="true"),
            DeclareLaunchArgument(
                "command_out_topic",
                default_value="/arm_controller/joint_trajectory",
                description="Servo 출력 토픽 (조종 클라이언트는 /servo/joint_command)",
            ),
            Node(
                package="moveit_servo",
                executable="servo_node",
                name="servo_node",
                parameters=[
                    servo_params,
                    moveit_config.robot_description,
                    moveit_config.robot_description_semantic,
                    SERVO_KINEMATICS,
                    moveit_config.joint_limits,
                    # 가속 제한 스무딩 플러그인이 따로 읽는 값 (servo.yaml 과 같게)
                    {"update_period": 0.01, "planning_group_name": "arm"},
                    {"use_sim_time": LaunchConfiguration("use_sim_time")},
                ],
                output="screen",
            ),
            Node(
                package="robot_moveit_config",
                executable="ee_twist_to_joint.py",
                parameters=[{"use_sim_time": LaunchConfiguration("use_sim_time")}],
                output="screen",
            ),
        ]
    )
