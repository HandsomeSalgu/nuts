#!/usr/bin/env python3
"""실물 로봇(mm-01)의 서버 연결: MQTT 로 지시를 받아 실행하고 state·event 를 돌려준다 (뼈대).
원격 조작도 서버에서 받는다 (Docs/spec/teleop-protocol.md v0.7).

메시지는 Docs/spec/robot-server-protocol.md 를 따른다. 연결은 mission_link.py, 지시 처리는
mission_core.py 이고 둘 다 시뮬 robot_isaac/sim_mission.py 와 공용이다. 원격 조작은 teleop_core.py
(ROS 없음)이고, 이 노드가 ROS 쪽(teleop_node·touch_target)을 잇는다:

  instantActions teleopStart·teleopEnd → /teleop/start·/teleop/end (TeleopStart·TeleopEnd)
  teleop (JOINT·TCP·POINT)            → /teleop/command (mm_interfaces/TeleopCommand)
  teleop/locate                       → /teleop/locate (touch_target) → telemetry/teleop/locate
  /teleop/state                       → state.teleop
  /teleop/aim                         → telemetry/teleop/aim (5 Hz 이하)
  /joint_states                       → telemetry/joints (10 Hz, 팔 관절 5개)

⚠️ 지금은 뼈대다. 지시의 단계 실행이 모두 stub(mission_stub.py)이라 아무것도 움직이지 않고
stub_delay 뒤 보고한다. 결과 값은 MVP 시나리오를 따른다: 점검은 마킹을 안 봐 NOT_VISIBLE
(점검 지시는 LOOSE_SUSPECTED, 정비 뒤는 OK), 체결은 기능이 없어 NG(FASTEN_FAILED).
주행(NAVIGATE → Nav2)·팔·툴체인을 단계별로 바꿔 끼운다.
state 의 pose 는 아직 null 이다 (나중에 map → base_footprint).

⚠️ 원격 조작은 팔을 움직인다. 데드맨(T_hold 0.25 s·재무장·T_session 5 s)·범위 제한은
teleop_node 가 하고, 이 노드는 서버 끊김(SERVER_LOST)·오래된 명령(teleop_stale)·
형식이 틀린 명령(정지)만 더 본다 (사람 검토 대상).

  ros2 run mm_connectivity mqtt_bridge.py --ros-args \
    --params-file <mm_connectivity>/config/mqtt_bridge.yaml
  배포 브로커 비밀번호는 환경 변수 MQTT_PASSWORD (파일에 두지 않는다)

Pi 에는 paho-mqtt 가 있어야 한다 (사람이 설치): sudo apt install python3-paho-mqtt

스레드: paho 수신 스레드가 teleop_core 를 부르고, teleop_core 는 아래 TeleopRos 로 ROS 를 부른다.
publish·call_async 는 다른 스레드에서 불러도 된다 (rclpy 가 잠근다). 서비스 답과 구독 콜백은
MultiThreadedExecutor 스레드에서 오고, teleop_core 는 MissionCore 의 잠금 하나로 상태를 지킨다.
서비스 답이 늦으면 threading.Timer 가 시간 초과로 한 번만 답한다 (teleop_core.Once).
"""

import math
import os
import sys
import threading

import rclpy
from mm_interfaces.msg import TeleopAim, TeleopCommand, TeleopState
from mm_interfaces.srv import TeleopEnd, TeleopLocate, TeleopStart
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import JointState

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import teleop_core as tc  # noqa: E402
from mission_core import DEFAULT_BITS, MissionCore  # noqa: E402
from mission_link import Broker, MissionLink  # noqa: E402
from mission_stub import stub_handlers  # noqa: E402

PAHO_MISSING = "paho-mqtt 가 없다. Pi 에서 사람이 설치한다: sudo apt install python3-paho-mqtt"
JOINTS_PERIOD = 0.1  # [s] telemetry/joints 10 Hz (원격 조작 규격 4.5, 통신 규격 3장)


class TeleopRos:
    """teleop_core.TeleopCore 가 부르는 ROS 쪽.

    서비스는 비동기로 부르고 답을 콜백으로 한 번 넘긴다.
    """

    def __init__(self, node: Node):
        self.node = node
        self.start_client = node.create_client(TeleopStart, "teleop/start")
        self.end_client = node.create_client(TeleopEnd, "teleop/end")
        self.locate_client = node.create_client(TeleopLocate, "teleop/locate")
        # teleop_node 와 같게: 최신 하나만, 어떤 발행자와도 붙게 best effort
        latest = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.command_pub = node.create_publisher(TeleopCommand, "teleop/command", latest)

    def start(self, session_id: str, done) -> None:
        def answer(response):
            if response is None:
                done(False, tc.DRIVER_NOT_READY)  # teleop_node 가 없거나 답하지 않음
            else:
                done(bool(response.accepted), response.reason)

        request = TeleopStart.Request(session_id=session_id)
        self._call(self.start_client, request, tc.START_TIMEOUT, answer, "/teleop/start")

    def end(self, session_id: str, done) -> None:
        def answer(response):
            if response is None:
                done(False, tc.NOT_TELEOP)
            else:
                done(bool(response.accepted), response.reason)

        request = TeleopEnd.Request(session_id=session_id)
        self._call(self.end_client, request, tc.END_TIMEOUT, answer, "/teleop/end")

    def locate(self, u: float, v: float, done) -> None:
        def answer(response):
            if response is None:
                done(None)
                return
            p, g = response.point, response.goal
            done(
                {
                    "ok": response.ok,
                    "reason": response.reason,
                    "point": (p.x, p.y, p.z),
                    "distance": response.distance,
                    "reachable": response.reachable,
                    "unreachable": response.unreachable,
                    "goal": (g.x, g.y, g.z),
                }
            )

        request = TeleopLocate.Request(u=float(u), v=float(v))
        self._call(self.locate_client, request, tc.LOCATE_TIMEOUT, answer, "/teleop/locate")

    def command(self, cmd: tc.Command) -> None:
        msg = TeleopCommand(
            session_id=cmd.session_id,
            seq=cmd.seq,
            space=cmd.space,
            joint=list(cmd.joint),
            tcp=list(cmd.tcp),
            point=list(cmd.point),
            speed=cmd.speed,
            spindle=cmd.spindle,
        )
        self.command_pub.publish(msg)

    def _call(self, client, request, timeout: float, answer, name: str) -> None:
        """답 또는 시간 초과(None) 중 먼저 온 것으로 answer 를 한 번 부른다."""
        once = tc.Once(answer)
        if not client.service_is_ready():
            self.node.get_logger().warn(
                f"{name} 서비스가 없다 (teleop_node·touch_target 이 떠 있는지)"
            )
            once(None)
            return
        future = client.call_async(request)

        def finished(f):
            once(f.result() if f.exception() is None else None)

        def expired():
            if once(None):
                self.node.get_logger().warn(f"{name} 가 {timeout:g} s 안에 답하지 않음")

        timer = threading.Timer(timeout, expired)
        timer.daemon = True
        timer.start()
        future.add_done_callback(finished)


class MqttBridge(Node):
    def __init__(self):
        super().__init__("mqtt_bridge")
        p = self.declare_parameter
        self.robot_id = p("robot_id", "mm-01").value
        self.broker = Broker(
            host=p("broker_host", "localhost").value,
            port=p("broker_port", 1883).value,
            transport=p("transport", "tcp").value,
            ws_path=p("ws_path", "/mqtt").value,
            tls=p("tls", False).value,
            username=p("username", "").value,
        )
        stub_delay = float(p("stub_delay", 2.0).value)  # [s] 단계마다 (체결·점검은 볼트마다)
        self.link = MissionLink(self.robot_id, self.get_logger())
        self.link.core = MissionCore(
            self.robot_id,
            self.link.publish,
            stub_handlers(stub_delay),
            known_bits=p("known_bits", list(DEFAULT_BITS)).value,
            initial_bit=p("initial_bit", "HEX3").value or None,
        )
        self.get_logger().warn(
            f"뼈대: 단계 실행이 모두 stub 이다 (움직이지 않고 {stub_delay:g} s 뒤 보고, 체결은 NG)"
        )
        if p("teleop", True).value:
            self._start_teleop(float(p("teleop_stale", tc.STALE_DEFAULT).value))

    def _start_teleop(self, stale: float) -> None:
        """원격 조작 서버 경로 (원격 조작 규격 v0.7)."""
        self.teleop = tc.TeleopCore(self.link.core, TeleopRos(self), self.link.telemetry, stale)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(TeleopState, "teleop/state", self._on_teleop_state, latched)
        self.create_subscription(TeleopAim, "teleop/aim", self._on_aim, 1)
        self.create_subscription(JointState, "joint_states", self._on_joint_state, 10)
        self.create_timer(JOINTS_PERIOD, self.teleop.publish_joints)
        self.get_logger().info(
            f"원격 조작: teleop·teleop/locate 를 받는다 (teleop_stale {stale:g} s, ⚠️ 사람이 정함)"
        )

    def _on_teleop_state(self, msg: TeleopState) -> None:
        self.teleop.on_ros_state(
            {
                "session_id": msg.session_id,
                "last_seq": msg.last_seq,
                "holding": msg.holding,
                "armed": msg.armed,
                "limited": list(msg.limited),
                "reached": msg.reached,
                "ended_reason": msg.ended_reason,
            }
        )

    def _on_aim(self, msg: TeleopAim) -> None:
        if msg.width == 0 or msg.height == 0:
            return
        hit = msg.hit and all(math.isfinite(x) for x in (msg.hit_u, msg.hit_v, msg.hit_distance))
        self.teleop.on_aim(
            {
                "width": msg.width,
                "height": msg.height,
                "axis_u": list(msg.axis_u),
                "axis_v": list(msg.axis_v),
                "hit": hit,
                "hit_u": msg.hit_u,
                "hit_v": msg.hit_v,
                "hit_distance": msg.hit_distance,
            }
        )

    def _on_joint_state(self, msg: JointState) -> None:
        self.teleop.on_joint_state(msg.name, msg.position, msg.velocity)


def main():
    try:
        import paho.mqtt.client  # noqa: F401
    except ImportError:
        sys.exit(PAHO_MISSING)
    rclpy.init()
    node = MqttBridge()
    # 서비스 답·구독 콜백을 받는 스레드 (paho 수신 스레드·지시 실행 스레드와 따로)
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    threading.Thread(target=executor.spin, daemon=True).start()
    threading.Thread(target=node.link.state_loop, args=(rclpy.ok,), daemon=True).start()
    node.link.connect(node.broker)
    try:
        node.link.run_orders(rclpy.ok)
    except KeyboardInterrupt:
        pass
    finally:
        node.link.close()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
