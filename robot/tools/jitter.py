"""/joint_states를 일정 시간 기록해 관절별 떨림(진폭·주기)을 출력한다.

사용: python3 jitter.py <초> <라벨>
"""

import sys
import time

import numpy as np
import rclpy
from rclpy.parameter import Parameter
from sensor_msgs.msg import JointState

JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]


def main():
    rclpy.init()
    node = rclpy.create_node("jitter", parameter_overrides=[Parameter("use_sim_time", value=True)])
    rec = []

    def on_state(m):
        stamp = m.header.stamp.sec + m.header.stamp.nanosec * 1e-9
        rec.append((stamp, dict(zip(m.name, m.position, strict=False))))

    node.create_subscription(JointState, "/joint_states", on_state, 100)
    end = time.time() + float(sys.argv[1])
    while time.time() < end:
        rclpy.spin_once(node, timeout_sec=0.05)
    t = np.array([r[0] for r in rec])
    print(f"== {sys.argv[2]}: {len(rec)} msgs, sim {t[-1] - t[0]:.2f}s")
    for j in JOINTS:
        x = np.array([r[1].get(j, np.nan) for r in rec])
        d = x - x.mean()
        zc = np.sum(np.diff(np.sign(d)) != 0) / 2 / (t[-1] - t[0])
        print(
            f"{j:14s} mean={x.mean():+.3f} p2p={np.ptp(x) * 57.3:6.2f}deg "
            f"std={x.std() * 57.3:5.2f}deg ~{zc:4.1f}Hz"
        )


if __name__ == "__main__":
    main()
