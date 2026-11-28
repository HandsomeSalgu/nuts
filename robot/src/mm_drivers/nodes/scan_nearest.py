#!/usr/bin/env python3
"""/scan 에서 가장 가까운 점의 방향·거리를 1초마다 찍는다 (실물 시험용).

LiDAR 앞에 물체를 두고 방향(왼쪽 +, 오른쪽 -)과 거리가 맞는지 본다 (README '실물 시험').

  ros2 run mm_drivers scan_nearest.py
"""

import math
import os
import sys

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from d2_core import nearest  # noqa: E402


class ScanNearest(Node):
    def __init__(self):
        super().__init__("scan_nearest")
        self.latest = None
        self.count = 0  # 지난 보고 뒤 받은 스캔 수
        self.create_subscription(LaserScan, "scan", self._on_scan, qos_profile_sensor_data)
        self.create_timer(1.0, self._report)

    def _on_scan(self, msg: LaserScan):
        self.latest = msg
        self.count += 1

    def _report(self):
        msg, count = self.latest, self.count
        self.count = 0
        if msg is None:
            self.get_logger().warn("아직 /scan 을 받지 못함")
            return
        valid = sum(msg.range_min <= r <= msg.range_max for r in msg.ranges)
        hit = nearest(msg.ranges, msg.angle_min, msg.angle_increment, msg.range_min, msg.range_max)
        where = "유효한 점 없음"
        if hit is not None:
            where = f"가장 가까운 점 {math.degrees(hit[0]):+.1f}° (왼쪽 +), {hit[1]:.3f} m"
        self.get_logger().info(f"{where} | 유효 {valid}/{len(msg.ranges)}점, {count} 스캔/초")


def main():
    rclpy.init()
    node = ScanNearest()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
