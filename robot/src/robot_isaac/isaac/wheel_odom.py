#!/usr/bin/env python3
"""Isaac 바퀴 관절 각도를 적분해 /odom/wheel 을 낸다.

실기에서는 base_bridge 가 base_fw 의 엔코더 카운트를 차동 구동 공식으로 적분해 /odom/wheel 을 낸다
(Docs/hardware_docs/docs/software-architecture.md 4-4, 6장). 시뮬에서는 엔코더 대신 Isaac 이 내는
바퀴 관절 각도(/isaac/joint_states)를 같은 공식으로 적분한다. Isaac 의 실제 차체 위치를
그대로 쓰지 않으므로 바퀴 미끄럼이 실기처럼 오도메트리 오차로 남는다.

임시: 실기 EKF(바퀴 + IMU)가 아직 없어 /odom 과 TF odom → base_footprint 도 이 노드가 같이 낸다
(publish_odom_alias). EKF 가 들어오면 끈다.

  ros2 run robot_isaac wheel_odom.py
"""

import math

import rclpy
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import Odometry
from rclpy.node import Node
from sensor_msgs.msg import JointState
from tf2_ros import TransformBroadcaster

WHEELS = ("left_wheel_joint", "right_wheel_joint")


def _unwrap(delta: float) -> float:
    """Isaac 은 연속 관절 각도를 2π 마다 되감아 낸다. 한 스텝 변화를 (-π, π] 로 접는다
    (실기 base_bridge 의 엔코더 카운터 넘침 풀기와 같은 일. 한 스텝 0.2 rad 정도라 안전)."""
    return math.atan2(math.sin(delta), math.cos(delta))


class WheelOdom(Node):
    def __init__(self):
        super().__init__("wheel_odom")
        # 임시값: robot_description/urdf/base.xacro 의 가정 치수.
        # 실기 robot.yaml 이 생기면 그 값을 쓴다
        self.radius = self.declare_parameter("wheel_radius", 0.03375).value
        self.separation = self.declare_parameter("wheel_separation", 0.247).value
        self.alias = self.declare_parameter("publish_odom_alias", True).value
        self.x = self.y = self.yaw = 0.0
        self.last = None  # (시각 [s], 왼쪽 각도, 오른쪽 각도)
        self.odom_pub = self.create_publisher(Odometry, "odom/wheel", 10)
        self.alias_pub = self.create_publisher(Odometry, "odom", 10) if self.alias else None
        self.tf_pub = TransformBroadcaster(self) if self.alias else None
        # robot_state_publisher 가 바퀴 TF 를 그리도록 바퀴 관절만 /joint_states 로 다시 낸다
        self.joints_pub = self.create_publisher(JointState, "joint_states", 10)
        self.create_subscription(JointState, "isaac/joint_states", self._on_joints, 10)

    def _on_joints(self, msg):
        pos = dict(zip(msg.name, msg.position, strict=False))
        if not all(w in pos for w in WHEELS):
            return
        self.joints_pub.publish(
            JointState(header=msg.header, name=list(WHEELS), position=[pos[w] for w in WHEELS])
        )
        t = msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9
        left, right = pos[WHEELS[0]], pos[WHEELS[1]]
        if self.last is None or t <= self.last[0]:
            self.last = (t, left, right)
            return
        dt = t - self.last[0]
        d_left = self.radius * _unwrap(left - self.last[1])
        d_right = self.radius * _unwrap(right - self.last[2])
        self.last = (t, left, right)

        # 차동 구동 공식 (diff_drive_controller 와 같은 식, 구간 중간 방향으로 적분)
        ds = (d_left + d_right) / 2
        dyaw = (d_right - d_left) / self.separation
        self.x += ds * math.cos(self.yaw + dyaw / 2)
        self.y += ds * math.sin(self.yaw + dyaw / 2)
        self.yaw += dyaw

        odom = Odometry()
        odom.header.stamp = msg.header.stamp
        odom.header.frame_id = "odom"
        odom.child_frame_id = "base_footprint"
        odom.pose.pose.position.x, odom.pose.pose.position.y = self.x, self.y
        odom.pose.pose.orientation.z = math.sin(self.yaw / 2)
        odom.pose.pose.orientation.w = math.cos(self.yaw / 2)
        odom.twist.twist.linear.x = ds / dt
        odom.twist.twist.angular.z = dyaw / dt
        self.odom_pub.publish(odom)
        if self.alias:
            self.alias_pub.publish(odom)
            tf = TransformStamped()
            tf.header = odom.header
            tf.child_frame_id = odom.child_frame_id
            tf.transform.translation.x, tf.transform.translation.y = self.x, self.y
            tf.transform.rotation = odom.pose.pose.orientation
            self.tf_pub.sendTransform(tf)


def main():
    rclpy.init()
    node = WheelOdom()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
