#!/usr/bin/env python3
"""키보드로 TCP 를 ±x·±y·±z 로 한 칸씩 옮긴다 (move_end_effector 액션 시험용).

  ros2 run robot_moveit_config ee_jog.py [--step 0.02] [--speed 0.3]

  w / s : 앞 / 뒤 (+x / -x, base_footprint)     a / d : 왼쪽 / 오른쪽 (+y / -y)
  r / f : 위 / 아래 (+z / -z)                    + / - : 이동 간격 두 배 / 절반
  q     : 끝

키를 누를 때마다 지금 TCP 위치(TF)에 한 칸을 더한 점을 목표로 보낸다. 접근 방향은 지금 TCP z축의
기울기를 그대로 두고, 팔 베이스 회전축(shoulder_pan) 기준 방위각만 목표 쪽으로 돌린다.
팔이 5축이라 접근 방향은 그 축을 지나는 수직면 안에만 있을 수 있기 때문이다.
"""

import argparse
import math
import sys
import termios
import tty

import numpy as np
import rclpy
import tf2_ros
from mm_interfaces.action import MoveEndEffector
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.time import Time
from scipy.spatial.transform import Rotation

FRAME = "base_footprint"
TCP = "gripper_frame_link"
PIVOT = "shoulder_link"  # shoulder_pan 축이 이 프레임 원점을 지나는 수직선
KEYS = {
    "w": (1, 0, 0),
    "s": (-1, 0, 0),
    "a": (0, 1, 0),
    "d": (0, -1, 0),
    "r": (0, 0, 1),
    "f": (0, 0, -1),
}
CODES = {
    getattr(MoveEndEffector.Result, k): k
    for k in dir(MoveEndEffector.Result)
    if k.isupper() and isinstance(getattr(MoveEndEffector.Result, k), int)
}


class Jog(Node):
    def __init__(self, speed):
        super().__init__("ee_jog")
        self.speed = speed
        self.buf = tf2_ros.Buffer()
        self.listener = tf2_ros.TransformListener(self.buf, self)
        self.client = ActionClient(self, MoveEndEffector, "move_end_effector")

    def lookup(self, frame):
        while not self.buf.can_transform(FRAME, frame, Time()):
            rclpy.spin_once(self, timeout_sec=0.1)
        t = self.buf.lookup_transform(FRAME, frame, Time()).transform
        r = Rotation.from_quat([t.rotation.x, t.rotation.y, t.rotation.z, t.rotation.w])
        return np.array([t.translation.x, t.translation.y, t.translation.z]), r

    def tcp(self):
        for _ in range(5):  # 마지막 실행 결과가 TF 에 들어오도록 조금 돈다
            rclpy.spin_once(self, timeout_sec=0.05)
        pos, rot = self.lookup(TCP)
        return pos, rot.apply([0.0, 0.0, 1.0])

    def step(self, delta):
        pos, approach = self.tcp()
        pivot = self.lookup(PIVOT)[0]
        target = pos + delta
        # 피벗 기준 방위각 변화만큼 접근 방향을 수직축으로 돌린다 (기울기 유지)
        before = math.atan2(pos[1] - pivot[1], pos[0] - pivot[0])
        after = math.atan2(target[1] - pivot[1], target[0] - pivot[0])
        approach = Rotation.from_euler("z", after - before).apply(approach)
        goal = MoveEndEffector.Goal(velocity_scaling=self.speed)
        goal.target.header.frame_id = FRAME
        goal.target.point.x, goal.target.point.y, goal.target.point.z = (float(v) for v in target)
        goal.approach.x, goal.approach.y, goal.approach.z = (float(v) for v in approach)
        send = self.client.send_goal_async(goal)
        rclpy.spin_until_future_complete(self, send)
        if not send.result().accepted:
            return "거절됨 (다른 목표 실행 중)"
        res = send.result().get_result_async()
        rclpy.spin_until_future_complete(self, res)
        r = res.result().result
        now = self.tcp()[0]
        return (
            f"{CODES.get(r.code, r.code)}: {r.reason}"
            f" | TCP ({now[0]:.3f}, {now[1]:.3f}, {now[2]:.3f}) m"
        )


def read_key():
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        key = sys.stdin.read(1)
        if key == "":
            # 터미널이 보내는 제어 문자열(tmux 에 붙을 때의 장치 응답 등)은 키로 읽지 않는다.
            # 실행 중에 붙으면 "xterm.js(...)" 안의 r·s·- 가 키로 읽혀 팔이 움직였다 (10/30)
            termios.tcflush(fd, termios.TCIFLUSH)
            return ""
        return key
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--step", type=float, default=0.02, help="[m] 한 칸")
    p.add_argument("--speed", type=float, default=0.3, help="속도 배율 (0, 1]")
    args = p.parse_args(rclpy.utilities.remove_ros_args(sys.argv)[1:])
    rclpy.init()
    node = Jog(args.speed)
    if not node.client.wait_for_server(timeout_sec=10.0):
        sys.exit("move_end_effector 서버 없음 (ee_goal_server.py 실행 중인지 확인)")
    step = args.step
    pos = node.tcp()[0]
    print(__doc__.split("\n\n")[2])
    print(f"TCP ({pos[0]:.3f}, {pos[1]:.3f}, {pos[2]:.3f}) m, 한 칸 {step * 1000:.0f} mm")
    while True:
        key = read_key()
        if key in ("q", "\x03"):
            break
        if key == "+":
            step *= 2
        elif key == "-":
            step /= 2
        elif key in KEYS:
            print(f"[{key}] ", end="", flush=True)
            print(node.step(np.array(KEYS[key]) * step), flush=True)
            continue
        else:
            continue
        print(f"한 칸 {step * 1000:.0f} mm", flush=True)
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
