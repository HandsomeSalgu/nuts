#!/usr/bin/env python3
"""이름 붙은 주행 목표: 지금 위치 저장, 이름으로 이동.

  ros2 run mm_bringup nav_target.py save home            # 지금 위치(map → base_footprint)
  ros2 run mm_bringup nav_target.py save eq-lin-01.dock  # 키보드로 설비 앞까지 몰고 가서
  ros2 run mm_bringup nav_target.py go eq-lin-01.dock    # NavigateToPose. Ctrl-C = 목표 취소
  ros2 run mm_bringup nav_target.py list
  --file ~/maps/targets.yaml (기본, 지도 옆에 둔다)

nav.launch.py 가 떠 있어야 한다 (save 는 TF map → base_footprint, go 는 /navigate_to_pose).
나중에 지시 실행기(NAVIGATE target)도 같은 파일·같은 액션을 쓴다.
"""

import argparse
import math
import os
import sys
from pathlib import Path

import rclpy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import NavigateToPose
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nav_targets_core import (  # noqa: E402
    Target,
    check_name,
    load,
    quaternion_to_yaw,
    save,
    yaw_to_quaternion,
)

DEFAULT_FILE = Path.home() / "maps" / "targets.yaml"
STATUS = {
    GoalStatus.STATUS_SUCCEEDED: "도착",
    GoalStatus.STATUS_ABORTED: "실패 (경로 없음·막힘·회복 실패)",
    GoalStatus.STATUS_CANCELED: "취소",
}


def current_pose(node: Node, timeout: float = 3.0) -> Target:
    buffer = Buffer()
    TransformListener(buffer, node)
    end = node.get_clock().now() + Duration(seconds=timeout)
    while node.get_clock().now() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
        if buffer.can_transform("map", "base_footprint", Time()):
            t = buffer.lookup_transform("map", "base_footprint", Time()).transform
            q = t.rotation
            return Target(t.translation.x, t.translation.y, quaternion_to_yaw(q.x, q.y, q.z, q.w))
    raise RuntimeError(
        "TF map → base_footprint 가 없다 (nav.launch.py 가 떠 있고 AMCL 이 위치를 잡았나?)"
    )


def go(node: Node, name: str, target: Target) -> int:
    client = ActionClient(node, NavigateToPose, "navigate_to_pose")
    if not client.wait_for_server(timeout_sec=5.0):
        print("navigate_to_pose 액션이 없다 (nav.launch.py 가 떠 있나?)")
        return 1
    goal = NavigateToPose.Goal()
    goal.pose = PoseStamped()
    goal.pose.header.frame_id = "map"
    goal.pose.header.stamp = node.get_clock().now().to_msg()
    goal.pose.pose.position.x = target.x
    goal.pose.pose.position.y = target.y
    q = goal.pose.pose.orientation
    q.x, q.y, q.z, q.w = yaw_to_quaternion(target.yaw)

    last = [0.0]

    def feedback(msg):
        now = node.get_clock().now().nanoseconds * 1e-9
        if now - last[0] >= 1.0:
            last[0] = now
            print(f"  남은 거리 {msg.feedback.distance_remaining:.2f} m")

    print(
        f"{name} 로 이동: x {target.x:.2f}, y {target.y:.2f}, yaw {math.degrees(target.yaw):.0f}°"
    )
    sent = client.send_goal_async(goal, feedback_callback=feedback)
    rclpy.spin_until_future_complete(node, sent)
    handle = sent.result()
    if not handle.accepted:
        print("목표를 거절당했다")
        return 1
    result = handle.get_result_async()
    try:
        rclpy.spin_until_future_complete(node, result)
    except KeyboardInterrupt:
        print("취소 요청")
        cancel = handle.cancel_goal_async()
        rclpy.spin_until_future_complete(node, cancel, timeout_sec=3.0)
        return 1
    status = result.result().status
    print(STATUS.get(status, f"끝 (상태 {status})"))
    return 0 if status == GoalStatus.STATUS_SUCCEEDED else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="이름 붙은 주행 목표 (save·go·list)")
    parser.add_argument("command", choices=["save", "go", "list"])
    parser.add_argument("name", nargs="?")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    args, ros_args = parser.parse_known_args()

    if args.command == "list":
        for name, t in sorted(load(args.file).items()):
            print(f"{name}: x {t.x:.3f}, y {t.y:.3f}, yaw {math.degrees(t.yaw):.1f}°")
        return 0
    if not args.name:
        parser.error(f"{args.command} 에는 이름이 필요하다")
    check_name(args.name)

    rclpy.init(args=ros_args)
    node = Node("nav_target")
    try:
        if args.command == "save":
            pose = current_pose(node)
            save(args.file, args.name, pose)
            yaw = math.degrees(pose.yaw)
            print(f"{args.name} 저장: x {pose.x:.3f}, y {pose.y:.3f}, yaw {yaw:.1f}°")
            print(f"  → {args.file}")
            return 0
        targets = load(args.file)
        if args.name not in targets:
            have = ", ".join(sorted(targets)) or "없음"
            print(f"{args.name} 이 {args.file} 에 없다 (있는 것: {have})")
            return 1
        return go(node, args.name, targets[args.name])
    except (RuntimeError, ValueError) as err:
        print(err)
        return 1
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    sys.exit(main())
