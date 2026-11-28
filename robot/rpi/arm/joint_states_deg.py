"""/joint_states 의 팔 관절 5개를 도(°)로 한 줄씩 보여 준다 (읽기 전용).

실물 드라이버(so101_hardware) 값을 watch_base_pose.py(158, LeRobot 으로 직접 읽음)와 비교할 때 쓴다.
둘은 같은 직렬 포트를 쓰므로 동시에 못 띄운다: 팔을 그대로 둔 채 하나씩 띄워 값을 비교한다.

    source /opt/ros/jazzy/setup.bash && source ~/nuts/robot/install/setup.bash
    ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real_readonly   # 다른 터미널
    python3 robot/rpi/arm/joint_states_deg.py

- 0.2초마다 한 줄을 새로 쓴다. 끝내기: Ctrl+C
- --raw 를 주면 보정 파일로 원시 값(0~4095)도 거꾸로 계산해 같이 보여 준다
  (5번은 한 바퀴 안 값으로 접는다)
"""

import argparse
import math

import rclpy
import yaml
from rclpy.node import Node
from sensor_msgs.msg import JointState

JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
SHORT = ["1 pan", "2 lift", "3 elbow", "4 wrist", "5 roll"]
STEPS = 4096


class Watcher(Node):
    def __init__(self, calib: dict | None) -> None:
        super().__init__("joint_states_deg")
        self.calib = calib
        self.latest: dict[str, float] = {}
        self.create_subscription(JointState, "/joint_states", self.on_state, 10)
        self.create_timer(0.2, self.show)

    def on_state(self, msg: JointState) -> None:
        for name, position in zip(msg.name, msg.position, strict=False):
            if name in JOINTS:
                self.latest[name] = position

    def show(self) -> None:
        if not self.latest:
            print("\r/joint_states 기다리는 중...", end="", flush=True)
            return
        parts = []
        for name, short in zip(JOINTS, SHORT, strict=True):
            if name not in self.latest:
                parts.append(f"{short}    -  ")
                continue
            rad = self.latest[name]
            part = f"{short} {math.degrees(rad):+7.1f}"
            if self.calib:
                c = self.calib[name]
                raw = round(c["raw_zero"] + c["sign"] * rad * STEPS / (2 * math.pi)) % STEPS
                part += f" ({raw:4d})"
            parts.append(part)
        print("\r" + "  |  ".join(parts), end="", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", metavar="CALIB", help="arm_calibration.yaml: 원시 값도 표시")
    args = parser.parse_args()
    calib = None
    if args.raw:
        with open(args.raw, encoding="utf-8") as f:
            calib = yaml.safe_load(f)["joints"]

    rclpy.init()
    node = Watcher(calib)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        print()
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
