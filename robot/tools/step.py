"""관절 하나에 계단 명령을 주고 응답을 기록한다 (Gazebo 팔 관절, /so101/<관절>/cmd_pos).

사용: python3 step.py <관절> <목표rad> [초]
실기 계단 응답과 비교해 시뮬레이터 관절 게인을 맞출 때 쓴다.
"""

import sys
import time

import rclpy
from rclpy.parameter import Parameter
from sensor_msgs.msg import JointState
from std_msgs.msg import Float64


def main():
    joint, goal = sys.argv[1], float(sys.argv[2])
    dur = float(sys.argv[3]) if len(sys.argv) > 3 else 4.0
    rclpy.init()
    node = rclpy.create_node("step", parameter_overrides=[Parameter("use_sim_time", value=True)])
    rec = []

    def on_state(m):
        effort = m.effort or [0.0] * len(m.name)
        stamp = m.header.stamp.sec + m.header.stamp.nanosec * 1e-9
        rec.append(
            (
                stamp,
                dict(zip(m.name, zip(m.position, m.velocity, effort, strict=False), strict=False)),
            )
        )

    node.create_subscription(JointState, "/joint_states", on_state, 100)
    pub = node.create_publisher(Float64, f"/so101/{joint}/cmd_pos", 10)
    t0 = time.time()
    while time.time() - t0 < 1.0:
        rclpy.spin_once(node, timeout_sec=0.05)
    pub.publish(Float64(data=goal))
    start = len(rec)
    while time.time() - t0 < 1.0 + dur:
        rclpy.spin_once(node, timeout_sec=0.05)
        if len(rec) % 25 == 0:
            pub.publish(Float64(data=goal))
    ts = rec[start][0]
    print(f"== {joint} -> {goal:+.3f}  (start pos {rec[start - 1][1][joint][0]:+.3f})")
    for t, d in rec[start::10]:
        p, v, e = d[joint]
        print(f"t={t - ts:5.2f}s pos={p:+.4f} err={goal - p:+.4f} vel={v:+.4f} effort={e:+.3f}")


if __name__ == "__main__":
    main()
