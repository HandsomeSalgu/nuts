#!/usr/bin/env python3
"""TCP 속도 명령 → 관절 속도 명령 변환 (5축 팔용).

MoveIt Servo(Jazzy)의 직교 좌표(twist) 모드는 6축 미만 팔을 지원하지 않는다: 특이점 판정이
특이값 6개를 가정해(dims = 6) 5축 팔에서는 늘 정지 판정이 난다 (10/30, common.cpp
velocityScalingFactorForSingularity). 그래서 TCP 속도를 여기서 관절 속도로 바꿔 Servo 의
관절 조그 모드로 넘긴다. 명령 끊김 정지·관절 한계·충돌 근접 감속·가속 제한은 Servo 가 그대로 맡는다.
이 노드는 받은 명령을 바꿔 넘기기만 한다 (멈추는 로직 없음).

  /ee_servo/twist (TwistStamped, base_footprint, linear [m/s], angular.y = 접근 기울기 [rad/s])
    → 위치 3 + 접근 기울기(TCP z축의 올려본 각) 1 을 맞추는 감쇠 최소제곱
    → /servo_node/delta_joint_cmds (JointJog, [rad/s])

팔이 5축이라 접근 방향은 베이스 회전축을 지나는 수직면 안에만 있을 수 있다. 기울기는 angular.y
로만 바꾸고(0 이면 유지, 양수면 TCP z축이 위로 들림 조종 클라이언트), 방위각은
TCP 위치를 따라 돈다. 나머지 angular 성분과 wrist_roll 은 쓰지 않는다.
"""

import math

import numpy as np
import rclpy
from control_msgs.msg import JointJog
from geometry_msgs.msg import TwistStamped
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from reach_check import ARM_JOINTS, FRAME, ArmFK
from sensor_msgs.msg import JointState
from std_msgs.msg import String

ACTIVE = ARM_JOINTS[:4]  # shoulder_pan, shoulder_lift, elbow_flex, wrist_flex
DAMPING = 0.02  # 감쇠 최소제곱 λ (특이점 근처에서 관절 속도가 튀지 않게)
# 한계에서 이만큼 안으로 들어온 관절이 한계 쪽으로 더 가려 하면 계산에서 빼고 남은 관절로 다시 푼다.
# 빼지 않으면 Servo 가 그 관절만 세우고 나머지는 계산대로 움직여 TCP 가 엉뚱하게 가다가 팔이 접혀
# 자기 충돌(아래팔-어깨)로 멈췄다 (10/30). Servo 의 joint_limit_margins(0.12) 보다 넓게 잡는다
LIMIT_MARGIN = 0.15  # [rad]
# 관절이 모자랄 때는 접근 기울기를 양보하고 위치(앞뒤·좌우·위아래)를 먼저 맞춘다
TASK_WEIGHT = np.diag([1.0, 1.0, 1.0, 0.3])


class TwistToJoint(Node):
    def __init__(self):
        super().__init__("ee_twist_to_joint")
        self.arm = None
        self.joints = {}
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, "/robot_description", self._on_urdf, qos)
        self.create_subscription(JointState, "/joint_states", self._on_joints, 10)
        self.create_subscription(TwistStamped, "ee_servo/twist", self._on_twist, 10)
        self.pub = self.create_publisher(JointJog, "/servo_node/delta_joint_cmds", 10)

    def _on_urdf(self, msg):
        self.arm = ArmFK(msg.data)

    def _on_joints(self, msg):
        self.joints.update(zip(msg.name, msg.position, strict=False))

    def _task(self, q):
        """[x, y, z, 접근 기울기] (base_footprint)"""
        m = self.arm.tcp(q)
        return np.array([*m[:3, 3], math.asin(float(np.clip(m[2, 2], -1.0, 1.0)))])

    def _solve(self, q, jac, v):
        """관절 한계 쪽으로 밀리는 관절을 빼 가며 가중 감쇠 최소제곱으로 관절 속도를 구한다."""
        free = list(range(len(ACTIVE)))
        qdot = np.zeros(len(ACTIVE))
        while free:
            jf = TASK_WEIGHT @ jac[:, free]
            sol = jf.T @ np.linalg.solve(jf @ jf.T + DAMPING**2 * np.eye(4), TASK_WEIGHT @ v)
            qdot = np.zeros(len(ACTIVE))
            qdot[free] = sol
            blocked = []
            for i in free:
                lo, hi = self.arm.limits[ACTIVE[i]]
                to_lower = q[i] - lo < LIMIT_MARGIN and qdot[i] < 0
                to_upper = hi - q[i] < LIMIT_MARGIN and qdot[i] > 0
                if to_lower or to_upper:
                    blocked.append(i)
            if not blocked:
                return qdot
            free = [i for i in free if i not in blocked]
        return np.zeros(len(ACTIVE))  # 모든 관절이 한계 쪽이면 움직이지 않는다

    def _on_twist(self, msg):
        if self.arm is None or not all(j in self.joints for j in ARM_JOINTS):
            return
        if msg.header.frame_id not in ("", FRAME):
            self.get_logger().warn(
                f"{FRAME} 기준 명령만 받는다 (받은 프레임 {msg.header.frame_id})"
            )
            return
        q = np.array([self.joints[j] for j in ARM_JOINTS])
        f0, h = self._task(q), 1e-6
        jac = np.zeros((4, 4))
        for i in range(4):
            dq = q.copy()
            dq[i] += h
            jac[:, i] = (self._task(dq) - f0) / h
        lin, ang = msg.twist.linear, msg.twist.angular
        v = np.array([lin.x, lin.y, lin.z, ang.y])
        qdot = self._solve(q, jac, v)
        out = JointJog(joint_names=list(ACTIVE), velocities=[float(x) for x in qdot])
        # Servo 는 이 시각으로 명령 끊김을 판단한다. 보내는 쪽 시계(벽시계)가 아니라 이 노드의 시계
        # (use_sim_time) 로 찍는다
        out.header.stamp = self.get_clock().now().to_msg()
        self.pub.publish(out)


def main():
    rclpy.init()
    node = TwistToJoint()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
