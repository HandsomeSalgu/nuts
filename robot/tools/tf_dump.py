"""base_link 기준 팔 링크 위치와 /tf 시각 지연을 출력 (Lichtblick 화면과 비교용)."""

import time

import rclpy
from rclpy.node import Node
from rclpy.parameter import Parameter
from rosgraph_msgs.msg import Clock
from tf2_msgs.msg import TFMessage
from tf2_ros import Buffer, TransformListener

LINKS = [
    "arm_base_link",
    "shoulder_link",
    "upper_arm_link",
    "lower_arm_link",
    "wrist_link",
    "gripper_link",
    "moving_jaw_so101_v1_link",
]


class Dump(Node):
    def __init__(self):
        super().__init__("tf_dump", parameter_overrides=[Parameter("use_sim_time", value=True)])
        self.buf = Buffer()
        self.tl = TransformListener(self.buf, self)
        self.clock = None
        self.tf_stamps = []
        self.create_subscription(Clock, "/clock", lambda m: setattr(self, "clock", m.clock), 10)
        self.create_subscription(TFMessage, "/tf", self.on_tf, 50)

    def on_tf(self, m):
        if self.clock and m.transforms:
            s = m.transforms[0].header.stamp
            c = self.clock
            self.tf_stamps.append((c.sec + c.nanosec * 1e-9) - (s.sec + s.nanosec * 1e-9))


rclpy.init()
n = Dump()
end = time.time() + 4
while time.time() < end:
    rclpy.spin_once(n, timeout_sec=0.1)
for link in LINKS:
    try:
        t = n.buf.lookup_transform("base_link", link, rclpy.time.Time()).transform.translation
        print(f"{link:26s} x={t.x:+.3f} y={t.y:+.3f} z={t.z:+.3f}")
    except Exception as e:  # noqa: BLE001
        print(f"{link:26s} lookup failed: {type(e).__name__}")
if n.tf_stamps:
    s = sorted(n.tf_stamps)
    print(
        f"/tf age vs /clock (s): min={s[0]:.3f} median={s[len(s) // 2]:.3f}"
        f" max={s[-1]:.3f} (n={len(s)})"
    )
