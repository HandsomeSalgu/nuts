#!/usr/bin/env python3
"""관절 목표 입구: /teleop/joint_target 을 팔 제어기(JTC)로 넘긴다.

조종 클라이언트(디지털 리더)는 sensor_msgs/JointState(rad) 하나만 보낸다. 일부 관절만 보내도 된다.
이 노드는 그 목표를 arm_controller·gripper_controller 의 joint_trajectory 토픽에 점 하나짜리
궤적으로 보낸다. 새 목표가 오면 JTC 가 이전 궤적을 버리고 현재 위치에서 새로 간다.

  ros2 launch robot_isaac moveit_isaac.launch.py teleop:=true
  ros2 topic pub --once /teleop/joint_target sensor_msgs/msg/JointState \
    "{name: [shoulder_pan], position: [0.3]}"

시뮬(profile sim)과 실물(profile real, robot_moveit_config teleop_real.launch.py)이 같이 쓴다.
MoveIt 실행·Servo·ee_goal_server 도 같은 제어기에 명령하므로 조종 중에는 그쪽을 쓰지 않는다.
max_jump > 0 이면 범위로 자른 목표가 측정 위치에서 그보다 먼 관절이 있을 때 목표 전체를 버린다
(실물 안전망 질문 9. 실물 launch 가 0.2 rad 로 켠다).
관절 범위는 /robot_description(URDF)에서 읽는다.

/teleop/go_ready (std_srvs/Trigger): 팔 5축을 ready_pose 로 보낸다. 조종 중 팔이 접히거나 Servo 가
멈췄을 때 시뮬을 다시 띄우지 않고 되돌리는 용도다. Servo·충돌 검사를 거치지 않으므로 이 노드(시뮬
전용)에만 둔다. 실물 쪽에는 이 서비스가 없어서 조종 페이지 버튼이 실패로 끝난다.
"""

import math
import os
import sys

import rclpy
from builtin_interfaces.msg import Duration
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from sensor_msgs.msg import JointState
from std_msgs.msg import String
from std_srvs.srv import Trigger
from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from joint_target_core import PROFILES, JointTargetCore, limits_from_urdf  # noqa: E402

ARM = PROFILES["sim"]["arm_controller"]
# 위팔을 조금 뒤로 젖혀 팔꿈치·손목을 한계에서 떨어뜨린 자세 (11/02 VM 에서 Servo 가 움직인 자세)
READY_POSE = [0.0, -0.4, 0.4, 0.0, 0.0]  # [rad] ARM 순서


class JointTargetRelay(Node):
    def __init__(self):
        super().__init__("joint_target_relay")
        # 매 목표마다 끝 속도 0 으로 다시 계획하므로 조작 속도가 max_velocity 에 가까우면
        # 지연이 쌓인다. VM(RTF 0.5) 30Hz 사인(최대 0.8 rad/s) 실측 11/02:
        # 1.0·0.1 → 540ms, 2.0·0.05 → 200ms. 2.0 은 MoveIt 계획 제한(joint_limits.yaml)과 같다

        max_vel = self.declare_parameter("max_velocity", 2.0).value  # [rad/s]
        min_dur = self.declare_parameter("min_duration", 0.05).value  # [s]
        max_jump = float(
            self.declare_parameter("max_jump", 0.0).value
        )  # [rad], 0 이하면 검사 안 함
        profile = self.declare_parameter("profile", "sim").value
        if profile not in PROFILES:
            raise ValueError(f"profile 은 {list(PROFILES)} 중 하나: {profile}")
        self.groups = PROFILES[profile]
        self.core = JointTargetCore(
            {}, max_vel, min_dur, self.groups, max_jump if max_jump > 0 else math.inf
        )
        self.measured = {}  # 관절 → 측정 위치 [rad]

        self.pubs = {
            group: self.create_publisher(JointTrajectory, f"{group}/joint_trajectory", 10)
            for group in self.groups
        }
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, "robot_description", self._on_urdf, latched)
        self.create_subscription(JointState, "joint_states", self._on_state, 10)
        self.create_subscription(JointState, "teleop/joint_target", self._on_target, 10)
        mode = self.declare_parameter("mode", profile).value
        self.mode_pub = self.create_publisher(String, "teleop/mode", latched)
        self.mode_pub.publish(String(data=mode))
        if profile == "sim":
            self.ready_pose = list(self.declare_parameter("ready_pose", READY_POSE).value)
            self.create_service(Trigger, "teleop/go_ready", self._on_go_ready)
        self.get_logger().info(
            f"profile {profile}, mode {mode}: {dict(self.groups)}, "
            f"max_velocity {max_vel} rad/s, max_jump {self.core.max_jump} rad"
        )

    def _on_go_ready(self, _req, res):
        err = self._on_target(JointState(name=list(ARM), position=self.ready_pose))
        res.success, res.message = not err, err or "준비 자세로 보냄"
        self.get_logger().info(f"go_ready: {res.message}")
        return res

    def _on_urdf(self, msg: String):
        self.core.limits = limits_from_urdf(msg.data)
        self.get_logger().info(f"관절 범위 {len(self.core.limits)}개를 URDF 에서 읽음")

    def _on_state(self, msg: JointState):
        self.measured.update(zip(msg.name, msg.position, strict=False))
        self.core.seed(msg.name, msg.position)

    def _on_target(self, msg: JointState) -> str:
        """목표 하나를 제어기로 보낸다. 거부하면 사유, 보냈으면 빈 문자열."""
        if not self.core.limits:
            self.get_logger().warn("아직 /robot_description 을 받지 못해 목표를 버림", once=True)
            return "아직 /robot_description 을 받지 못함"
        upd = self.core.apply(list(msg.name), list(msg.position), self.measured)
        if upd.error:
            self.get_logger().warn(f"목표 거부: {upd.error}", throttle_duration_sec=1.0)
            return upd.error
        if upd.clamped:
            self.get_logger().warn(
                f"범위 밖이라 끝값으로 맞춤: {upd.clamped}", throttle_duration_sec=1.0
            )
        for group, positions in upd.groups.items():
            joints = self.groups[group]
            secs = self.core.duration(self.measured, dict(zip(joints, positions, strict=True)))
            traj = JointTrajectory(joint_names=list(joints))  # stamp 0 = 받는 즉시 시작
            traj.points = [
                JointTrajectoryPoint(
                    positions=positions,
                    time_from_start=Duration(sec=int(secs), nanosec=int(secs % 1 * 1e9)),
                )
            ]
            self.pubs[group].publish(traj)
        return ""


def main():
    rclpy.init()
    node = JointTargetRelay()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
