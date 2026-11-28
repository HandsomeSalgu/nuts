"""브로커 연결 (equipment-protocol.md 3장·7장). paho-mqtt 2.x, MQTT 5.

- 클라이언트 ID·사용자 이름 = 설비 ID, Clean Start=false, keep-alive 5초.
- Session Expiry 는 규격에 값이 없어 로봇 백엔드와 같은 1시간을 쓴다 (임시).
- Last Will: `connection` CONNECTIONBROKEN (retain).
- 접속하면 `cmd` 구독 → `connection` ONLINE(retain) → 콜백(on_online)으로 `state`·밀린 `event` 발행.
- `mqtt://host:1883`, `ws://host:8083/mqtt`, `wss://host/dev/mqtt` 를 받는다.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from urllib.parse import urlparse

import paho.mqtt.client as mqtt
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties

from . import protocol as P

log = logging.getLogger(__name__)

KEEPALIVE_S = 5
SESSION_EXPIRY_S = 3600


class MqttLink:
    def __init__(
        self,
        url: str,
        equipment_id: str,
        source: str,
        gateway_version: str,
        password: str | None = None,
        on_cmd: Callable[[bytes], None] | None = None,
        on_online: Callable[[], None] | None = None,
        on_published: Callable[[int], None] | None = None,
    ):
        self.equipment_id = equipment_id
        self.source = source
        self.gateway_version = gateway_version
        self.on_cmd = on_cmd
        self.on_online = on_online
        self.on_published = on_published
        self.connected = threading.Event()

        u = urlparse(url)
        if u.scheme not in ("mqtt", "tcp", "ws", "wss", "mqtts"):
            raise ValueError(f"모르는 브로커 주소: {url}")
        websockets = u.scheme in ("ws", "wss")
        tls = u.scheme in ("wss", "mqtts")
        default_port = {"mqtt": 1883, "tcp": 1883, "mqtts": 8883, "ws": 80, "wss": 443}[u.scheme]
        self.host, self.port = u.hostname, u.port or default_port

        c = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=equipment_id,
            protocol=mqtt.MQTTv5,
            transport="websockets" if websockets else "tcp",
        )
        if websockets:
            c.ws_set_options(path=u.path or "/mqtt")
        if tls:
            c.tls_set()
        c.username_pw_set(equipment_id, password)
        c.will_set(
            P.topic(equipment_id, "connection"),
            P.dumps(P.connection_msg(equipment_id, source, "CONNECTIONBROKEN")),
            qos=1,
            retain=True,
        )
        c.reconnect_delay_set(min_delay=1, max_delay=5)
        c.on_connect = self._on_connect
        c.on_disconnect = self._on_disconnect
        c.on_message = self._on_message
        c.on_publish = self._on_publish
        self.client = c

    # ---------------------------------------------------------------- 연결

    def start(self) -> None:
        props = Properties(PacketTypes.CONNECT)
        props.SessionExpiryInterval = SESSION_EXPIRY_S
        self.client.connect_async(
            self.host, self.port, keepalive=KEEPALIVE_S, clean_start=False, properties=props
        )
        self.client.loop_start()

    def stop(self, timeout_s: float = 3.0) -> None:
        """정상 종료: OFFLINE(retain)을 보내고 끊는다 (4.1)."""
        if self.connected.is_set():
            info = self.publish(
                "connection",
                P.connection_msg(self.equipment_id, self.source, "OFFLINE"),
                retain=True,
            )
            try:
                info.wait_for_publish(timeout=timeout_s)
            except (RuntimeError, ValueError):
                pass
        self.client.disconnect()
        self.client.loop_stop()

    def _on_connect(self, client, userdata, flags, reason, properties=None):
        if reason.is_failure:
            log.error("브로커 접속 거부: %s", reason)
            return
        log.info("브로커 접속 (세션 유지: %s)", flags.session_present)
        client.subscribe(P.topic(self.equipment_id, "cmd"), qos=1)
        self.publish(
            "connection",
            P.connection_msg(self.equipment_id, self.source, "ONLINE", self.gateway_version),
            retain=True,
        )
        self.connected.set()
        if self.on_online:
            self.on_online()

    def _on_disconnect(self, client, userdata, flags, reason, properties=None):
        self.connected.clear()
        log.warning("브로커 연결 끊김: %s", reason)

    def _on_message(self, client, userdata, msg):
        if msg.topic == P.topic(self.equipment_id, "cmd") and self.on_cmd:
            try:
                self.on_cmd(msg.payload)
            except Exception:  # 콜백 오류로 네트워크 스레드가 죽지 않게
                log.exception("cmd 처리 오류")

    def _on_publish(self, client, userdata, mid, reason_code=None, properties=None):
        if self.on_published:
            self.on_published(mid)

    # ---------------------------------------------------------------- 발행

    def publish(self, suffix: str, msg: dict, retain: bool = False) -> mqtt.MQTTMessageInfo:
        return self.client.publish(
            P.topic(self.equipment_id, suffix), P.dumps(msg), qos=1, retain=retain
        )
