"""로봇–서버 MQTT 연결 (Docs/spec/robot-server-protocol.md 3·4·7장). ROS 를 모른다.

MissionCore(지시 처리)와 paho 클라이언트를 잇는다.
시뮬 sim_mission.py 와 실물 mqtt_bridge.py 가 같이 쓴다.

- 연결되면 order·instantActions·server/connection 을 구독하고 connection ONLINE 과 state 를 낸다
- Last Will 은 connection CONNECTIONBROKEN (retain). 정상 종료면 close() 가 OFFLINE 을 내고 끊는다
- 수락한 지시는 대기열에 넣고, 실행 스레드의 run_orders() 가 하나씩 실행한다
- state 는 state_loop() 가 1 Hz 로 낸다. 수락·거절·단계 변화는 MissionCore 가 바로 낸다
- 브로커 연결이 끊긴 동안의 이벤트는 메모리에 쌓았다가(EVENT_BACKLOG 개까지) 다시 붙으면 보낸다
  (규격 4.3·원격 조작 규격 4.4. 프로그램이 끝나면 잃는다)
- 원격 조작 (원격 조작 규격 v0.7): core.teleop 이 있으면 teleop·teleop/locate 를 구독해 넘긴다.
  ⚠️ 브로커 연결이 끊기면 core.teleop.on_link_lost() 로 세션을 끝낸다 (SERVER_LOST)
"""

import json
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from mission_core import MissionCore, OrderRun

SERVER_CONNECTION = "mm/v1/server/connection"
KEEPALIVE = 5  # [s] 규격 6.3: 5초 끊기면 끊김
EVENT_BACKLOG = 200  # 끊긴 동안 쌓아 둘 이벤트 수
TELEOP_TOPICS = ("teleop", "teleop/locate")  # 서버 → 로봇, QoS 0 (원격 조작 규격 3장)
DROP_LOG_PERIOD = 2.0  # [s] 버린 원격 조작 명령 로그 간격
TRANSPORTS = ("tcp", "websockets")


@dataclass(frozen=True)
class Broker:
    host: str = "localhost"
    port: int = 1883
    transport: str = "tcp"  # tcp | websockets (배포 브로커는 wss://<서버>/mqtt)
    ws_path: str = "/mqtt"
    tls: bool = False  # wss 면 true
    username: str = ""  # 비밀번호는 환경 변수 MQTT_PASSWORD (파일에 두지 않는다)

    def __post_init__(self):
        if self.transport not in TRANSPORTS:
            raise ValueError(f"transport 는 {' | '.join(TRANSPORTS)}: {self.transport!r}")

    def url(self) -> str:
        scheme = {"tcp": "mqtt", "websockets": "ws"}[self.transport] + ("s" if self.tls else "")
        path = self.ws_path if self.transport == "websockets" else ""
        return f"{scheme}://{self.host}:{self.port}{path}"


def make_client(client_id: str, broker: Broker):
    """paho 클라이언트. apt 의 python3-paho-mqtt(1.6, Ubuntu 24.04)와 pip 2.x 둘 다 쓰게 한다."""
    import paho.mqtt.client as mqtt  # 설치 여부는 부르는 쪽이 먼저 본다 (mqtt_bridge.py)

    kw = {"client_id": client_id, "protocol": mqtt.MQTTv5, "transport": broker.transport}
    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, **kw)
    else:
        client = mqtt.Client(**kw)
    if broker.transport == "websockets":
        client.ws_set_options(path=broker.ws_path)
    if broker.tls:
        # 배포 브로커는 Caddy 뒤 wss (443). 인증서는 시스템 CA 로 확인한다
        client.tls_set()
    if broker.username:
        client.username_pw_set(broker.username, os.environ.get("MQTT_PASSWORD", ""))
    return client


class MissionLink:
    """MissionCore ↔ MQTT. log 는 info·warn 을 가진 로거 (rclpy 로거).

    core 는 link.publish 를 받아 만들므로 link 를 먼저 만들고 core 를 붙인 뒤 connect() 한다.
    """

    def __init__(self, robot_id: str, log, client_factory: Callable = make_client):
        self.robot_id = robot_id
        self.log = log
        self.client_factory = client_factory
        self.core: MissionCore | None = None
        self.client = None
        self.orders: list[OrderRun] = []  # 실행 대기 (수락한 것, 늘 1개 이하)
        self.orders_cv = threading.Condition()
        self.backlog: list[str] = []  # 끊긴 동안의 이벤트 (JSON)
        self.backlog_lock = threading.Lock()
        self.drop_log_at: dict[str, float] = {}

    def topic(self, suffix: str) -> str:
        return f"mm/v1/{self.robot_id}/{suffix}"

    def connect(self, broker: Broker) -> None:
        """연결을 시작한다. 끊기면 1~10 s 간격으로 다시 붙는다."""
        client = self.client_factory(self.robot_id, broker)
        will = json.dumps(self.core.connection_msg("CONNECTIONBROKEN"))
        client.will_set(self.topic("connection"), will, qos=1, retain=True)
        client.on_connect = self._on_connect
        client.on_message = lambda _client, _userdata, msg: self.handle(msg.topic, msg.payload)
        client.on_disconnect = self._on_disconnect
        client.reconnect_delay_set(1, 10)
        client.connect_async(broker.host, broker.port, keepalive=KEEPALIVE)
        self.client = client
        self.log.info(f"MQTT {broker.url()} (client {self.robot_id})")
        client.loop_start()

    def publish(self, suffix: str, payload: dict, retain: bool, qos: int = 1) -> None:
        if self.client is None:
            return
        body = json.dumps(payload)
        if suffix == "event":
            extra = payload.get("result") or payload.get("action") or payload.get("reason") or ""
            self.log.info(f"event {payload['type']} {extra}")
            if not self.client.is_connected():
                with self.backlog_lock:
                    self.backlog = (self.backlog + [body])[-EVENT_BACKLOG:]
                return
        self.client.publish(self.topic(suffix), body, qos=qos, retain=retain)

    def telemetry(self, suffix: str, payload: dict) -> None:
        """telemetry·원격 조작 답: QoS 0, retain 안 함.

        머리 필드(schemaVersion·ts·robotId)를 붙인다. 끊겨 있으면 버린다.
        """
        if self.client is not None and self.client.is_connected():
            self.publish(suffix, {**self.core.header(), **payload}, False, qos=0)

    def _on_connect(self, client, userdata, flags, reason, properties=None):
        self.log.info(f"MQTT 연결: {reason}")
        for suffix in ("order", "instantActions"):
            client.subscribe(self.topic(suffix), qos=1)
        client.subscribe(SERVER_CONNECTION, qos=1)
        if self.core.teleop is not None:
            for suffix in TELEOP_TOPICS:
                client.subscribe(self.topic(suffix), qos=0)
        self.publish("connection", self.core.connection_msg("ONLINE"), True)
        self.core.publish_state()
        with self.backlog_lock:
            backlog, self.backlog = self.backlog, []
        for body in backlog:
            client.publish(self.topic("event"), body, qos=1, retain=False)
        if backlog:
            self.log.info(f"끊긴 동안의 이벤트 {len(backlog)}개를 보냄")

    def _on_disconnect(self, *args) -> None:
        self.log.warn(f"MQTT 끊김: {args[2:]}")
        if self.core.teleop is not None:
            self.core.teleop.on_link_lost()  # ⚠️ 안전 로직 (사람 검토 대상): SERVER_LOST

    def handle(self, topic: str, payload: bytes) -> None:
        """받은 메시지 하나 (MQTT 수신 스레드)."""
        try:
            data = json.loads(payload)
        except ValueError:
            self.log.warn(f"{topic}: JSON 아님")
            data = None
        if topic == SERVER_CONNECTION:
            state = data.get("connectionState") if isinstance(data, dict) else data
            self.log.info(f"서버 연결 상태: {state}")
            if self.core.teleop is not None:
                self.core.teleop.on_server_connection(state)
        elif topic == self.topic("teleop") and self.core.teleop is not None:
            verdict = self.core.teleop.on_command(data)
            if verdict != "OK":
                self._drop_log(verdict)
        elif topic == self.topic("teleop/locate") and self.core.teleop is not None:
            if not self.core.teleop.on_locate(data):
                self._drop_log("LOCATE_NO_REQUEST_ID")
        elif topic == self.topic("order"):
            run = self.core.on_order(data)
            self.log.info(
                f"지시 {run.order.get('orderId')} 수락"
                if run
                else f"지시 무시·거절: {self.core.state.rejected}"
            )
            if run:
                with self.orders_cv:
                    self.orders.append(run)
                    self.orders_cv.notify()
        elif topic == self.topic("instantActions"):
            self.core.on_instant_actions(data)

    def _drop_log(self, verdict: str) -> None:
        """버리거나 정지로 바꾼 원격 조작 명령 (종류마다 DROP_LOG_PERIOD 에 한 번)."""
        now = time.monotonic()
        if now - self.drop_log_at.get(verdict, -DROP_LOG_PERIOD) >= DROP_LOG_PERIOD:
            self.drop_log_at[verdict] = now
            self.log.warn(f"원격 조작 명령: {verdict}")

    def run_orders(self, ok: Callable[[], bool]) -> None:
        """수락한 지시를 하나씩 실행한다 (실행 스레드). ok() 가 거짓이 되면 끝낸다."""
        while ok():
            with self.orders_cv:
                while not self.orders and ok():
                    self.orders_cv.wait(0.5)
                if not self.orders:
                    return
                run = self.orders.pop(0)
            result = self.core.run(run)
            self.log.info(f"지시 {run.order['orderId']} {result}")

    def state_loop(self, ok: Callable[[], bool], period: float = 1.0) -> None:
        """state 를 1 Hz 로 낸다 (규격 4.2). ts 는 벽시계 UTC."""
        while ok():
            time.sleep(period)
            if self.client is not None and self.client.is_connected():
                self.core.publish_state()

    def close(self) -> None:
        """OFFLINE 을 내고 끊는다. 비정상 종료면 브로커가 Last Will 을 낸다."""
        if self.client is None:
            return
        if self.client.is_connected():
            offline = json.dumps(self.core.connection_msg("OFFLINE"))
            info = self.client.publish(self.topic("connection"), offline, qos=1, retain=True)
            info.wait_for_publish(2.0)
        self.client.loop_stop()
        self.client.disconnect()
