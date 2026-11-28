#!/usr/bin/env python3
"""move_end_effector 액션을 명령줄에서 부른다.

  ros2 run robot_moveit_config ee_goal.py X Y Z [--frame base_footprint] [--approach AX AY AZ]
      [--pos-tol 0.002] [--ang-tol-deg 10] [--speed 0.3]

위치는 m, 접근 방향은 TCP z축이 향할 방향 (기본: 프레임의 +x, 앞쪽으로 수평 접근).
"""

import argparse
import math
import sys

import rclpy
from mm_interfaces.action import MoveEndEffector
from rclpy.action import ActionClient
from rclpy.node import Node

CODES = {
    getattr(MoveEndEffector.Result, k): k
    for k in dir(MoveEndEffector.Result)
    if k.isupper() and isinstance(getattr(MoveEndEffector.Result, k), int)
}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("xyz", type=float, nargs=3)
    p.add_argument("--frame", default="base_footprint")
    p.add_argument("--approach", type=float, nargs=3, default=(1.0, 0.0, 0.0))
    p.add_argument("--pos-tol", type=float, default=0.0, help="[m] 0 이면 서버 기본 2 mm")
    p.add_argument("--ang-tol-deg", type=float, default=0.0, help="0 이면 서버 기본 10°")
    p.add_argument("--speed", type=float, default=0.0, help="속도 배율 (0, 1], 0 이면 0.3")
    args = p.parse_args(rclpy.utilities.remove_ros_args(sys.argv)[1:])

    rclpy.init()
    node = Node("ee_goal")
    client = ActionClient(node, MoveEndEffector, "move_end_effector")
    if not client.wait_for_server(timeout_sec=10.0):
        sys.exit("move_end_effector 서버 없음 (ee_goal_server.py 실행 중인지 확인)")
    goal = MoveEndEffector.Goal()
    goal.target.header.frame_id = args.frame
    goal.target.point.x, goal.target.point.y, goal.target.point.z = args.xyz
    goal.approach.x, goal.approach.y, goal.approach.z = args.approach
    goal.position_tolerance = args.pos_tol
    goal.angle_tolerance = math.radians(args.ang_tol_deg)
    goal.velocity_scaling = args.speed

    def on_feedback(msg):
        print(f"  [{msg.feedback.stage}] {msg.feedback.progress:.0%}", flush=True)

    send = client.send_goal_async(goal, feedback_callback=on_feedback)
    rclpy.spin_until_future_complete(node, send)
    handle = send.result()
    if not handle.accepted:
        sys.exit("목표 거절 (다른 목표 실행 중)")
    res = handle.get_result_async()
    rclpy.spin_until_future_complete(node, res)
    r = res.result().result
    print(f"{CODES.get(r.code, r.code)}: {r.reason}")
    if r.joint_positions:
        print(
            "  관절 [rad]:",
            ", ".join(
                f"{n}={v:.3f}" for n, v in zip(r.joint_names, r.joint_positions, strict=False)
            ),
        )
    node.destroy_node()
    rclpy.shutdown()
    sys.exit(0 if r.code == MoveEndEffector.Result.SUCCESS else 1)


if __name__ == "__main__":
    main()
