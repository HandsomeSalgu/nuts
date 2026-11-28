#!/usr/bin/env python3
"""키보드로 차체를 조종한다: /cmd_vel 을 10 Hz 로 낸다 (시험용).

  ros2 run mm_drivers base_teleop_key.py      (base_bridge 가 떠 있는 상태에서, 터미널에서 직접)

  w / x : 앞 / 뒤 속도 한 단계 (0.05 m/s, 최대 max_linear)
  a / d : 왼쪽 / 오른쪽 회전 한 단계 (0.2 rad/s, 최대 max_angular)
  스페이스 / s : 정지 (속도 0)
  e : ENABLE   r : DISABLE   c : 고장 해제      q / Ctrl-C : 0 을 보내고 끝냄

키를 놓아도 속도는 유지된다 (한 단계씩 바꾸는 방식). 이 노드가 죽거나 터미널이 끊기면
/cmd_vel 이 멈추고 base_bridge 가 cmd_timeout(0.5 s) 뒤 0 을 보낸다.
시야가 앞 120° 라 뒤로는 짧게만 간다 (-50 계획).
"""

import select
import sys
import termios
import tty

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from std_srvs.srv import Trigger

LINEAR_STEP = 0.05  # [m/s]
ANGULAR_STEP = 0.2  # [rad/s]


class TeleopKey(Node):
    def __init__(self):
        super().__init__("base_teleop_key")
        self.max_linear = self.declare_parameter("max_linear", 0.3).value  # [m/s]
        self.max_angular = self.declare_parameter("max_angular", 1.0).value  # [rad/s]
        self.pub = self.create_publisher(Twist, "cmd_vel", 10)
        # 키 → Trigger 클라이언트. rclpy Node 의 services 는 읽기 전용 속성이라 다른 이름을 쓴다
        self.triggers = {
            "e": self.create_client(Trigger, "base/enable"),
            "r": self.create_client(Trigger, "base/disable"),
            "c": self.create_client(Trigger, "base/clear_fault"),
        }
        self.v = 0.0
        self.w = 0.0
        self.create_timer(0.1, self._publish)

    def _publish(self):
        msg = Twist()
        msg.linear.x = self.v
        msg.angular.z = self.w
        self.pub.publish(msg)

    def key(self, ch: str) -> bool:
        """키 하나 처리. 끝내야 하면 False."""
        if ch in ("q", "\x03"):
            return False
        if ch == "w":
            self.v = min(self.max_linear, self.v + LINEAR_STEP)
        elif ch == "x":
            self.v = max(-self.max_linear, self.v - LINEAR_STEP)
        elif ch == "a":
            self.w = min(self.max_angular, self.w + ANGULAR_STEP)
        elif ch == "d":
            self.w = max(-self.max_angular, self.w - ANGULAR_STEP)
        elif ch in (" ", "s"):
            self.v = self.w = 0.0
        elif ch in self.triggers:
            self._call(ch)
        else:
            return True
        self.v, self.w = round(self.v, 3), round(self.w, 3)
        print(f"\r속도 {self.v:+.2f} m/s, 회전 {self.w:+.2f} rad/s      ", end="", flush=True)
        return True

    def _call(self, ch: str):
        client = self.triggers[ch]
        if not client.service_is_ready():
            print(f"\r{client.srv_name} 없음 (base_bridge 가 떠 있나?)", flush=True)
            return
        future = client.call_async(Trigger.Request())
        future.add_done_callback(lambda f: print(f"\r{f.result().message}", flush=True))

    def stop(self):
        self.v = self.w = 0.0
        for _ in range(3):
            self._publish()


def main():
    if not sys.stdin.isatty():
        sys.exit("터미널에서 직접 실행한다 (키 입력을 받아야 한다)")
    rclpy.init()
    node = TeleopKey()
    print(__doc__.split("\n\n")[1], flush=True)
    saved = termios.tcgetattr(sys.stdin)
    try:
        tty.setcbreak(sys.stdin.fileno())
        running = True
        while running and rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.02)
            if select.select([sys.stdin], [], [], 0)[0]:
                running = node.key(sys.stdin.read(1))
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(sys.stdin, termios.TCSADRAIN, saved)
        node.stop()
        print("\n0 을 보내고 끝냄")
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
