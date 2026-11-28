#!/usr/bin/env python3
"""키보드로 MoveIt Servo 에 실시간 속도 명령을 보낸다.

  ros2 launch robot_moveit_config servo.launch.py      # 먼저
  ros2 run robot_moveit_config ee_servo_jog.py [--speed 0.05]

  w / s : 앞 / 뒤 (+x / -x, base_footprint)     a / d : 왼쪽 / 오른쪽 (+y / -y)
  r / f : 위 / 아래 (+z / -z)                    + / - : 속도 두 배 / 절반
  q     : 끝

키를 누르고 있는 동안(터미널 키 반복이 오는 동안) /ee_servo/twist 에 TwistStamped 를 100 Hz 로
보낸다. ee_twist_to_joint.py 가 관절 속도로 바꿔 Servo(관절 조그 모드)로 넘긴다. 손을 떼면 보내기를
멈추고, 팔은 Servo 의 명령 제한 시간(servo.yaml) 뒤 멈춘다.
move_end_effector(목표 위치 → IK → 계획)와 달리 계획 없이 매 주기 바로 따라간다.
"""

import argparse
import select
import sys
import termios
import threading
import time
import tty

import rclpy
from geometry_msgs.msg import TwistStamped
from moveit_msgs.msg import ServoStatus
from moveit_msgs.srv import ServoCommandType
from rclpy.node import Node

FRAME = "base_footprint"
KEYS = {
    "w": (1, 0, 0),
    "s": (-1, 0, 0),
    "a": (0, 1, 0),
    "d": (0, -1, 0),
    "r": (0, 0, 1),
    "f": (0, 0, -1),
}
RATE = 100.0  # [Hz]
# 터미널은 누름·뗌을 알려 주지 않고 키 반복만 보낸다. 첫 반복까지 공백(보통 0.3~0.5 s)을 메우고,
# 반복이 이어지는 동안만 보낸다
FIRST_HOLD = 0.6  # [s]
REPEAT_HOLD = 0.12  # [s]


class ServoJog(Node):
    def __init__(self, speed):
        super().__init__("ee_servo_jog")
        self.speed = speed
        self.pub = self.create_publisher(TwistStamped, "/ee_servo/twist", 10)
        self.status = "?"
        self.create_subscription(ServoStatus, "/servo_node/status", self._on_status, 10)
        self.key, self.pressed_at, self.seen_at, self.sent = None, 0.0, 0.0, 0
        self.lock = threading.Lock()
        self.create_timer(1.0 / RATE, self._tick)

    def _on_status(self, msg):
        self.status = msg.message or str(msg.code)

    def press(self, key):
        now = time.monotonic()
        with self.lock:
            if key != self.key:
                self.key, self.pressed_at = key, now
            self.seen_at = now

    def _tick(self):
        now = time.monotonic()
        with self.lock:
            key = self.key
            hold = FIRST_HOLD if self.seen_at - self.pressed_at < 1e-3 else REPEAT_HOLD
            if key and now - self.seen_at > hold:
                self.key = key = None
        if key is None:
            return  # 아무것도 보내지 않는다 (멈추는 것은 Servo 가 한다)
        msg = TwistStamped()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = FRAME
        msg.twist.linear.x, msg.twist.linear.y, msg.twist.linear.z = (
            float(v) * self.speed for v in KEYS[key]
        )
        self.pub.publish(msg)
        self.sent += 1


def switch_to_joint_jog(node):
    """Servo 를 관절 조그 모드로 (5축 팔은 twist 모드를 못 쓴다, ee_twist_to_joint.py 참고)"""
    client = node.create_client(ServoCommandType, "/servo_node/switch_command_type")
    if not client.wait_for_service(timeout_sec=10.0):
        sys.exit("servo_node 없음 (servo.launch.py 실행 중인지 확인)")
    future = client.call_async(
        ServoCommandType.Request(command_type=ServoCommandType.Request.JOINT_JOG)
    )
    rclpy.spin_until_future_complete(node, future)
    if not future.result().success:
        sys.exit("Servo 를 관절 조그 모드로 바꾸지 못함")


def read_keys(node, stop):
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    try:
        while not stop.is_set():
            if not select.select([sys.stdin], [], [], 0.05)[0]:
                continue
            ch = sys.stdin.read(1)
            if ch == "\x1b":
                # 터미널 제어 문자열(tmux 에 붙을 때의 장치 응답 등)은 키로 읽지 않는다
                termios.tcflush(fd, termios.TCIFLUSH)
            elif ch in ("q", "\x03"):
                stop.set()
            elif ch == "+":
                node.speed *= 2
                print(f"\n속도 {node.speed * 1000:.0f} mm/s", flush=True)
            elif ch == "-":
                node.speed /= 2
                print(f"\n속도 {node.speed * 1000:.0f} mm/s", flush=True)
            elif ch in KEYS:
                node.press(ch)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--speed", type=float, default=0.05, help="[m/s] TCP 속도")
    args = p.parse_args(rclpy.utilities.remove_ros_args(sys.argv)[1:])
    rclpy.init()
    node = ServoJog(args.speed)
    switch_to_joint_jog(node)
    print(__doc__.split("\n\n")[2])
    print(f"속도 {node.speed * 1000:.0f} mm/s, 명령 {RATE:.0f} Hz", flush=True)
    stop = threading.Event()
    threading.Thread(target=read_keys, args=(node, stop), daemon=True).start()
    last = 0.0
    while not stop.is_set():
        rclpy.spin_once(node, timeout_sec=0.01)
        if time.monotonic() - last > 0.2:
            last = time.monotonic()
            state = f"[{node.key}] 보내는 중" if node.key else "대기     "
            print(
                f"\r{state}  보낸 메시지 {node.sent:6d}  Servo: {node.status[:40]:40s}",
                end="",
                flush=True,
            )
    print()
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
