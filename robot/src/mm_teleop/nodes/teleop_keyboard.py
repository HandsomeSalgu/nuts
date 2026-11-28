#!/usr/bin/env python3
"""키보드로 관절 1~4 또는 끝단(TCP)을 조그하는 시험용 클라이언트 (작업대 시험).

  ros2 run mm_teleop teleop_keyboard.py
  (teleop_real.launch.py 를 input:=joint 로 띄운 뒤, 다른 터미널에서)

키를 누르고 있는 동안만 움직인다 (keyboard_jog.py). 손을 떼면 0.12 s 안에 0 명령이 나간다.
시작할 때 /teleop/start 를 부르고, 20 Hz 로 /teleop/command 를 보낸다. 누르지 않을 때도 0 명령을
보내므로 세션이 유지되고, 첫 0 명령으로 무장된다. 끝낼 때 /teleop/end 를 부른다.
끊김 처리·속도·범위 같은 안전 규칙은 teleop_node 가 건다. 이 프로그램이 죽으면 명령이 끊겨
teleop_node 가 0.25 s 안에 멈춘다.
"""

import os
import select
import sys
import termios
import time
import tty

import rclpy
from mm_interfaces.msg import TeleopCommand, TeleopState
from mm_interfaces.srv import TeleopEnd, TeleopStart
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import JointState

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import keyboard_jog as kj  # noqa: E402

SEND_PERIOD = 0.05  # [s] 20 Hz (명세 4.2)
SHOW_PERIOD = 0.2  # [s] 상태 줄 갱신
CALL_TIMEOUT = 5.0  # [s]
QUIT_KEYS = ("x", "X", "\x03")  # x, Ctrl-C
LABELS = {
    kj.SPACE_JOINT: ("관절", ("pan", "lift", "elbow", "wrist")),
    kj.SPACE_TCP: ("TCP", ("앞", "왼", "위", "기울기")),
}
HELP = """
  [관절 조작]  윗줄 q w e r = 들어 올림(-), 아랫줄 a s d f = 숙임(+)
               q/a  shoulder_pan  - / +     w/s  shoulder_lift - / +
               e/d  elbow_flex    - / +     r/f  wrist_flex    - / +
  [TCP 조작]   공구가 향한 방향 기준.  w/s 앞/뒤   a/d 왼쪽/오른쪽   r/f 위/아래
               t/g 공구를 위/아래로 기울임 (TCP 는 제자리)
  h  누르고 있는 동안 시작 자세로 (관절 1~4, 손 떼면 멈춤, 가까우면 느려짐)
  m  관절 ↔ TCP 바꾸기 (처음은 관절)
  1~9  속도 비율 0.1~0.9 (0 은 1.0, 처음 0.5)   스페이스  모두 멈춤
  x 또는 Ctrl-C  세션을 끝내고 나간다
"""


class KeyboardTeleop(Node):
    def __init__(self):
        super().__init__("teleop_keyboard")
        self.session_id = f"kb-{int(time.time())}"
        self.seq = 0
        self.state = TeleopState()
        self.measured = {}  # 관절 이름 → 측정 위치 [rad] (/joint_states). h 키가 쓴다
        home = self.declare_parameter("home_pose", list(kj.HOME_POSE)).value
        if len(home) != len(kj.ARM_JOINTS):
            raise ValueError(f"home_pose 는 관절 1~4 값 4개여야 한다: {home}")
        self.home_pose = tuple(float(v) for v in home)
        latest = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.pub = self.create_publisher(TeleopCommand, "teleop/command", latest)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(TeleopState, "teleop/state", self._on_state, latched)
        self.create_subscription(JointState, "joint_states", self._on_joints, 10)
        self.start_client = self.create_client(TeleopStart, "teleop/start")
        self.end_client = self.create_client(TeleopEnd, "teleop/end")

    def _on_state(self, msg: TeleopState):
        self.state = msg

    def _on_joints(self, msg: JointState):
        for name, position in zip(msg.name, msg.position, strict=False):
            self.measured[name] = position

    def call(self, client, request) -> str:
        """서비스를 부른다. 받아들였으면 빈 문자열, 아니면 사유."""
        if not client.wait_for_service(timeout_sec=CALL_TIMEOUT):
            return f"{client.srv_name} 서비스가 없음 (teleop_node 가 떠 있나?)"
        future = client.call_async(request)
        rclpy.spin_until_future_complete(self, future, timeout_sec=CALL_TIMEOUT)
        if not future.done():
            return f"{client.srv_name} 응답 없음"
        result = future.result()
        return "" if result.accepted else result.reason

    def send(self, space: int, ratios):
        """비율 4개를 보낸다. space 가 TCP 면 tcp 칸에, 아니면 joint 칸에 넣는다."""
        self.seq += 1
        msg = TeleopCommand(session_id=self.session_id, seq=self.seq)
        values = [float(r) for r in ratios]
        if space == kj.SPACE_TCP:
            msg.space = TeleopCommand.SPACE_TCP
            msg.tcp = values
        else:
            msg.space = TeleopCommand.SPACE_JOINT
            msg.joint = values
        self.pub.publish(msg)

    def status_line(self, jog: kj.Jog, space: int, ratios, homing: bool) -> str:
        mode, labels = LABELS[space]
        values = " ".join(f"{n} {r:+.1f}" for n, r in zip(labels, ratios, strict=True))
        moving = f"{mode}: {values}"
        if homing:
            left = kj.home_remaining(self.measured, self.home_pose)
            left = "측정값 없음" if left is None else f"남은 최대 {left:.3f} rad"
            moving = f"시작 자세로 ({left}) {moving}"
        state = self.state
        if state.holding:
            flag = "멈춤(명령 끊김)"
        else:
            flag = "움직일 수 있음" if state.armed else "0 명령 기다림"
        limited = f" | 한계: {', '.join(state.limited)}" if state.limited else ""
        return f"\r[{moving}] 비율 {jog.scale:.1f} | {flag}{limited}    "


def jog_loop(node: KeyboardTeleop, fd: int):
    """나가는 키가 올 때까지 키를 읽고 20 Hz 로 명령을 보낸다."""
    jog = kj.Jog()
    next_send = next_show = time.monotonic()
    while rclpy.ok():
        ready, _, _ = select.select([fd], [], [], 0.01)
        now = time.monotonic()
        if ready:
            for key in os.read(fd, 32).decode(errors="ignore"):
                if key in QUIT_KEYS:
                    return
                jog = kj.press(jog, key, now)
        rclpy.spin_once(node, timeout_sec=0.0)
        homing = kj.homing(jog, now)
        if homing:  # 시작 자세로: TCP 조작 중이어도 관절 명령으로 보낸다
            space, ratios = kj.SPACE_JOINT, kj.home_ratios(jog, node.measured, node.home_pose)
        else:
            space, ratios = jog.space, kj.ratios(jog, now)
        if now >= next_send:
            node.send(space, ratios)
            next_send = now + SEND_PERIOD
        if now >= next_show:
            sys.stdout.write(node.status_line(jog, space, ratios, homing))
            sys.stdout.flush()
            next_show = now + SHOW_PERIOD


def run(node: KeyboardTeleop):
    reason = node.call(node.start_client, TeleopStart.Request(session_id=node.session_id))
    if reason:
        print(f"시작 거부: {reason}")
        return
    print(f"세션 {node.session_id} 시작{HELP}")
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)  # 글자를 Enter 없이 하나씩, 화면에 찍지 않고 받는다
        jog_loop(node, fd)
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        for _ in range(3):
            node.send(kj.SPACE_JOINT, (0.0, 0.0, 0.0, 0.0))
            time.sleep(SEND_PERIOD)
        reason = node.call(node.end_client, TeleopEnd.Request(session_id=node.session_id))
        print(f"\n세션 끝: {reason or '받음'}")


def main():
    if not sys.stdin.isatty():
        print("키 입력을 받아야 하므로 터미널에서 직접 실행한다 (ros2 launch 로는 띄우지 않는다)")
        return
    rclpy.init()
    node = KeyboardTeleop()
    try:
        run(node)
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
