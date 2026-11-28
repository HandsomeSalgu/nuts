#!/usr/bin/env python3
"""Servo 출력 → 관절 목표 입구 (조종 클라이언트).

브라우저 키보드 조종은 TCP 속도(/ee_servo/twist)를 보내고, ee_twist_to_joint.py → MoveIt Servo 가
관절 위치 명령을 만든다. 조종 모드에서 Servo 는 팔 제어기 대신 /servo/joint_command 로 내고,
이 노드가 그것을 /teleop/joint_target(JointState) 으로 바꿔 모든 명령이 한 입구를 지나게 한다
(joint_target_relay → 팔 제어기, recorder 가 같은 토픽을 action 으로 기록).

형식만 바꾼다. 명령 끊김 정지·관절 한계·충돌 근접 감속은 Servo(servo.yaml, -148)가 맡는다.
5번(wrist_roll, 렌치)은 넘기지 않는다 (exclude_joints, joint_target_core.SERVO_EXCLUDED).
렌치 목표는 조종 페이지의 조이기·풀기만 보내고, TCP 이동은 관절 1~4만 바꾼다.
실물 5번은 여러 바퀴 이어 붙인 위치라 Servo 가 낸 롤 값이 목표가 되면 렌치가 거꾸로 돌 수 있다.
시작할 때 Servo 를 관절 조그 모드로 한 번 바꾼다 (ee_servo_jog.py 와 같은 호출).
"""

import os
import sys

import rclpy
from moveit_msgs.srv import ServoCommandType
from rclpy.node import Node
from sensor_msgs.msg import JointState
from trajectory_msgs.msg import JointTrajectory

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from joint_target_core import SERVO_EXCLUDED, without_joints  # noqa: E402


class ServoToJointTarget(Node):
    def __init__(self):
        super().__init__("servo_to_joint_target")
        self.excluded = tuple(self.declare_parameter("exclude_joints", list(SERVO_EXCLUDED)).value)
        self.pub = self.create_publisher(JointState, "teleop/joint_target", 10)
        self.create_subscription(JointTrajectory, "servo/joint_command", self._on_command, 10)
        self.client = self.create_client(ServoCommandType, "servo_node/switch_command_type")
        self.pending = None
        self.timer = self.create_timer(1.0, self._switch_mode)

    def _switch_mode(self):
        if self.pending is not None or not self.client.service_is_ready():
            return
        req = ServoCommandType.Request(command_type=ServoCommandType.Request.JOINT_JOG)
        self.pending = self.client.call_async(req)
        self.pending.add_done_callback(self._on_switched)

    def _on_switched(self, future):
        res = future.result()
        if res is not None and res.success:
            self.timer.cancel()
            self.get_logger().info("Servo 관절 조그 모드")
        else:
            self.get_logger().warn("Servo 모드 전환 실패, 다시 시도")
            self.pending = None

    def _on_command(self, msg: JointTrajectory):
        if not msg.points or not msg.points[0].positions:
            return
        # Servo 는 점 하나(다음 주기 목표)를 낸다
        names, positions = without_joints(
            list(msg.joint_names), list(msg.points[0].positions), self.excluded
        )
        if not names:
            return
        out = JointState(name=names, position=positions)
        out.header.stamp = self.get_clock().now().to_msg()
        self.pub.publish(out)


def main():
    rclpy.init()
    node = ServoToJointTarget()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
