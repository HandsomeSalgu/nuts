#!/usr/bin/env python3
"""Isaac 의 한 바퀴 스캔(/isaac/scan_full)에서 정면 시야만 잘라 /scan 으로 낸다.

CygLiDAR D1 2D 모드는 정면 120°(±60°)만 본다 (robot_gazebo/urdf/sensors.gazebo.xacro 와 같은 사양).
Isaac 6.2 RTX LiDAR 는 시야를 360° 보다 좁히면 LaserScan 이 나오지 않아 여기서 자른다
(isaac_moveit.py add_lidar). 반사가 없는 점(Isaac 은 음수로 냄)은 LaserScan 규격대로 inf 로 바꾼다.

  ros2 run robot_isaac scan_crop.py
"""

import math

import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan


class ScanCrop(Node):
    def __init__(self):
        super().__init__("scan_crop")
        self.half_fov = math.radians(self.declare_parameter("half_fov_deg", 60.0).value)
        self.pub = self.create_publisher(LaserScan, "scan", qos_profile_sensor_data)
        self.create_subscription(
            LaserScan, "isaac/scan_full", self._on_scan, qos_profile_sensor_data
        )

    def _on_scan(self, msg: LaserScan):
        inc = msg.angle_increment
        # 각도가 float32 라 인덱스로 바꾸면 160.0001 처럼 나와 끝점이 빠진다 (±60° 포함 여유)
        first = max(0, math.ceil((-self.half_fov - msg.angle_min) / inc - 1e-3))
        last = min(len(msg.ranges) - 1, math.floor((self.half_fov - msg.angle_min) / inc + 1e-3))
        out = LaserScan(header=msg.header)
        out.angle_min = msg.angle_min + first * inc
        out.angle_max = msg.angle_min + last * inc
        out.angle_increment = inc
        out.time_increment = msg.time_increment
        out.scan_time = msg.scan_time
        out.range_min, out.range_max = msg.range_min, msg.range_max
        out.ranges = [r if r >= 0.0 else math.inf for r in msg.ranges[first : last + 1]]
        out.intensities = list(msg.intensities[first : last + 1])
        self.pub.publish(out)


def main():
    rclpy.init()
    node = ScanCrop()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
