"""실제 브로커와 주고받기. 브로커가 있을 때만 돈다.

  GATEWAY_TEST_BROKER=mqtt://127.0.0.1:1883 uv run pytest tests/test_mqtt_live.py

브로커는 익명 접속을 허용해야 한다 (robot/tools/mock_server/broker_up.sh 와 같은 시험용 EMQX).
"""

import json
import os
import queue
import threading
import time
import uuid

import pytest
from gateway.app import Gateway
from gateway.devtools.server_cmds import _publish_cmd, connect
from gateway.mock_equipment import MockEquipment
from gateway.mqtt_link import MqttLink
from gateway.store import Store

BROKER = os.environ.get("GATEWAY_TEST_BROKER")
pytestmark = pytest.mark.skipif(not BROKER, reason="GATEWAY_TEST_BROKER 가 없음")


class NullUploader:
    def start(self):
        pass

    def stop(self):
        pass

    def enqueue(self, path, body):
        pass


def test_connection_state_cmd_event_roundtrip(tmp_path):
    eid = f"eq-test-{uuid.uuid4().hex[:8]}"  # 다른 시험과 retain 이 섞이지 않게
    inbox: queue.Queue = queue.Queue()
    server, host, port = connect(BROKER, f"test-backend-{eid}", None, None)
    server.on_connect = lambda c, *a, **k: c.subscribe(f"mm/v1/equipment/{eid}/#", qos=1)

    def on_message(c, u, m):
        if m.payload:  # 끝에서 retain 을 지운 빈 메시지는 건너뛴다
            inbox.put((m.topic.rsplit("/", 1)[-1], json.loads(m.payload), m.retain))

    server.on_message = on_message
    server.connect(host, port, keepalive=5)
    server.loop_start()

    eq = MockEquipment()
    link = MqttLink(BROKER, eid, eq.source, "0.1.0")
    gw = Gateway(eid, eq, Store(tmp_path / "gw.sqlite3"), NullUploader(), link)
    th = threading.Thread(target=gw.run, daemon=True)
    th.start()

    seen: list = []

    def wait(pred, limit=10.0):
        """이미 받은 것까지 포함해 처음 맞는 것 (state·event 는 순서가 바뀔 수 있다)."""
        end = time.time() + limit
        while True:
            for item in seen:
                if pred(*item):
                    seen.remove(item)
                    return item
            if time.time() > end:
                raise AssertionError("시간 안에 메시지가 오지 않음")
            try:
                seen.append(inbox.get(timeout=0.2))
            except queue.Empty:
                pass

    try:
        _, conn, retain = wait(lambda k, m, r: k == "connection")
        assert conn["connectionState"] == "ONLINE" and conn["gatewayVersion"] == "0.1.0"
        wait(lambda k, m, r: k == "state" and m["mode"] == "DISABLED")

        cmd = {
            "schemaVersion": "1.0",
            "ts": int(time.time() * 1000),
            "equipmentId": eid,
            "cmdId": "eqc-1-1",
            "workOrderId": "wo-1",
            "action": "ENABLE",
        }
        _publish_cmd(server, eid, cmd)
        _, ev, _ = wait(lambda k, m, r: k == "event" and m.get("cmdId") == "eqc-1-1")
        assert ev["type"] == "CMD_DONE" and ev["mode"] == "NO_HOME"
        _, st, _ = wait(lambda k, m, r: k == "state" and m["mode"] == "NO_HOME")
        assert st["lastCmdId"] == "eqc-1-1"
    finally:
        gw.stop()
        th.join(timeout=10)

    _, off, _ = wait(lambda k, m, r: k == "connection" and m["connectionState"] == "OFFLINE")
    assert "gatewayVersion" not in off
    # retain 정리 (시험용 토픽)
    for suffix in ("connection", "state"):
        server.publish(f"mm/v1/equipment/{eid}/{suffix}", b"", qos=1, retain=True).wait_for_publish(
            5
        )
    server.loop_stop()
    server.disconnect()
