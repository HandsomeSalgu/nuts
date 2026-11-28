"""mission_link 단위 테스트 (ROS 없이, MQTT 는 가짜 클라이언트). 저장소 루트에서 `pytest -q`."""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

from mission_core import MissionCore  # noqa: E402
from mission_link import SERVER_CONNECTION, Broker, MissionLink, make_client  # noqa: E402
from mission_stub import stub_handlers  # noqa: E402

ORDER = {
    "schemaVersion": "1.0",
    "ts": 0,
    "robotId": "mm-01",
    "orderId": "ord-1-1",
    "workOrderId": "wo-1",
    "orderType": "RETURN",
    "equipmentId": "eq-lin-01",
    "steps": [
        {"seq": 1, "action": "UNDOCK", "params": {}},
        {"seq": 2, "action": "NAVIGATE", "params": {"target": "home"}},
    ],
}


class Info:
    def wait_for_publish(self, timeout):
        self.timeout = timeout


class FakeClient:
    def __init__(self):
        self.published = []  # (토픽, 내용, retain)
        self.subscribed = []
        self.will = None
        self.connected = True
        self.calls = []
        self.qos = []  # (토픽, qos)

    def will_set(self, topic, payload, qos, retain):
        self.will = (topic, json.loads(payload), retain)

    def reconnect_delay_set(self, low, high):
        pass

    def connect_async(self, host, port, keepalive):
        self.calls.append(("connect", host, port, keepalive))

    def loop_start(self):
        self.calls.append("loop_start")

    def loop_stop(self):
        self.calls.append("loop_stop")

    def disconnect(self):
        self.calls.append("disconnect")

    def is_connected(self):
        return self.connected

    def subscribe(self, topic, qos):
        self.subscribed.append(topic)

    def publish(self, topic, payload, qos, retain):
        self.published.append((topic, json.loads(payload), retain))
        self.qos.append((topic, qos))
        return Info()


class Log:
    def __init__(self):
        self.lines = []

    def info(self, text):
        self.lines.append(("info", text))

    def warn(self, text):
        self.lines.append(("warn", text))


def make_link(connect=True):
    client = FakeClient()
    link = MissionLink("mm-01", Log(), client_factory=lambda client_id, broker: client)
    link.core = MissionCore("mm-01", link.publish, stub_handlers(0.0), clock=lambda: 0)
    if connect:
        link.connect(Broker())
    return link, client


def sent(client, suffix):
    return [(p, r) for t, p, r in client.published if t == f"mm/v1/mm-01/{suffix}"]


def test_connect_sets_last_will_and_starts():
    _, client = make_link()
    assert client.will == (
        "mm/v1/mm-01/connection",
        {
            "schemaVersion": "1.0",
            "ts": 0,
            "robotId": "mm-01",
            "connectionState": "CONNECTIONBROKEN",
        },
        True,
    )
    assert client.calls == [("connect", "localhost", 1883, 5), "loop_start"]


def test_on_connect_subscribes_and_announces():
    link, client = make_link()
    link._on_connect(client, None, None, "Success")
    assert client.subscribed == [
        "mm/v1/mm-01/order",
        "mm/v1/mm-01/instantActions",
        SERVER_CONNECTION,
    ]
    ((online, retain),) = sent(client, "connection")
    assert online["connectionState"] == "ONLINE" and retain
    ((state, retain),) = sent(client, "state")
    assert state["mode"] == "IDLE" and retain


def test_order_is_queued_then_run():
    link, client = make_link()
    link.handle("mm/v1/mm-01/order", json.dumps(ORDER).encode())
    assert len(link.orders) == 1

    def finished():
        return any(p.get("type") == "ORDER_FINISHED" for p, _ in sent(client, "event"))

    link.run_orders(lambda: not finished())
    assert link.orders == []
    done = sent(client, "event")[-1][0]
    assert (done["type"], done["result"]) == ("ORDER_FINISHED", "COMPLETED")
    assert all(not r for _, r in sent(client, "event"))  # 이벤트는 retain 하지 않는다


def test_duplicate_order_is_queued_once():
    link, _ = make_link()
    for _ in range(2):
        link.handle("mm/v1/mm-01/order", json.dumps(ORDER).encode())
    assert len(link.orders) == 1


def test_bad_json_order_is_rejected():
    link, client = make_link()
    link.handle("mm/v1/mm-01/order", b"{not json")
    assert link.orders == []
    assert ("warn", "mm/v1/mm-01/order: JSON 아님") in link.log.lines
    state = sent(client, "state")[-1][0]
    assert state["rejectedOrder"] == {"orderId": None, "reason": "INVALID_ORDER"}


def test_instant_actions_are_not_supported():
    link, client = make_link()
    msg = {"actions": [{"actionId": "ia-1", "actionType": "pause"}]}
    link.handle("mm/v1/mm-01/instantActions", json.dumps(msg).encode())
    (action,) = sent(client, "state")[-1][0]["actionStates"]
    assert (action["status"], action["reason"]) == ("FAILED", "NOT_SUPPORTED")


def test_server_connection_is_only_logged():
    link, client = make_link()
    link.handle(SERVER_CONNECTION, json.dumps({"connectionState": "ONLINE"}).encode())
    assert client.published == []
    assert ("info", "서버 연결 상태: ONLINE") in link.log.lines


def test_close_publishes_offline():
    link, client = make_link()
    link.close()
    ((offline, retain),) = sent(client, "connection")
    assert offline["connectionState"] == "OFFLINE" and retain
    assert client.calls[-2:] == ["loop_stop", "disconnect"]


def test_close_when_disconnected_leaves_last_will():
    link, client = make_link()
    client.connected = False
    link.close()
    assert sent(client, "connection") == []
    assert client.calls[-2:] == ["loop_stop", "disconnect"]


def test_publish_before_connect_is_dropped():
    link, _ = make_link(connect=False)
    link.publish("state", {"x": 1}, True)
    link.close()


@pytest.mark.parametrize(
    "broker, url",
    [
        (Broker(), "mqtt://localhost:1883"),
        (
            Broker(host="srv", port=443, transport="websockets", ws_path="/dev/mqtt", tls=True),
            "wss://srv:443/dev/mqtt",
        ),
    ],
)
def test_broker_url(broker, url):
    assert broker.url() == url


def test_broker_rejects_unknown_transport():
    with pytest.raises(ValueError):
        Broker(transport="udp")


@pytest.mark.parametrize(
    "broker",
    [Broker(), Broker(transport="websockets", ws_path="/dev/mqtt", tls=True, username="mm-01")],
)
def test_make_client_builds_without_network(broker, monkeypatch):
    pytest.importorskip("paho.mqtt.client")
    monkeypatch.setenv("MQTT_PASSWORD", "x")
    assert make_client("mm-01", broker) is not None


# ---- 원격 조작 (원격 조작 규격 v0.7) ----
class Teleop:
    """mission_link 가 부르는 TeleopCore 자리 (부른 것만 적는다)."""

    def __init__(self):
        self.calls = []

    def handles(self, action_type):
        return False

    def busy(self):
        return False

    def state_field(self):
        return None

    def on_command(self, data):
        self.calls.append(("command", data))
        return "DROP_STALE"

    def on_locate(self, data):
        self.calls.append(("locate", data))
        return isinstance(data, dict) and "requestId" in data

    def on_server_connection(self, state):
        self.calls.append(("server", state))

    def on_link_lost(self):
        self.calls.append(("lost",))


def make_teleop_link():
    link, client = make_link()
    link.core.teleop = Teleop()
    return link, client, link.core.teleop


def test_teleop_topics_subscribed_only_with_teleop():
    link, client = make_link()
    link._on_connect(client, None, None, "Success")
    assert "mm/v1/mm-01/teleop" not in client.subscribed  # 시뮬: 원격 조작 없음
    link, client, _ = make_teleop_link()
    link._on_connect(client, None, None, "Success")
    assert client.subscribed[-2:] == ["mm/v1/mm-01/teleop", "mm/v1/mm-01/teleop/locate"]


def test_teleop_messages_are_routed_and_drops_logged_once():
    link, _, teleop = make_teleop_link()
    for _ in range(2):
        link.handle("mm/v1/mm-01/teleop", json.dumps({"seq": 1}).encode())
    link.handle("mm/v1/mm-01/teleop/locate", json.dumps({"requestId": "loc-1"}).encode())
    link.handle(SERVER_CONNECTION, json.dumps({"connectionState": "OFFLINE"}).encode())
    assert teleop.calls == [
        ("command", {"seq": 1}),
        ("command", {"seq": 1}),
        ("locate", {"requestId": "loc-1"}),
        ("server", "OFFLINE"),
    ]
    assert link.log.lines.count(("warn", "원격 조작 명령: DROP_STALE")) == 1


def test_disconnect_ends_teleop_and_backlogs_events():
    link, client, teleop = make_teleop_link()
    client.connected = False
    link._on_disconnect(client, None, None, 7, None)
    assert teleop.calls == [("lost",)]
    link.core.free_event("TELEOP_ENDED", {"sessionId": "tp-1", "reason": "SERVER_LOST"})
    assert sent(client, "event") == []
    client.connected = True
    link._on_connect(client, None, None, "Success")
    ((event, retain),) = sent(client, "event")
    assert (event["type"], event["reason"], retain) == ("TELEOP_ENDED", "SERVER_LOST", False)


def test_telemetry_is_qos0_with_header_and_dropped_when_disconnected():
    link, client = make_link()
    link.telemetry("telemetry/joints", {"names": ["shoulder_pan"]})
    ((body, retain),) = sent(client, "telemetry/joints")
    assert body == {
        "schemaVersion": "1.0",
        "ts": 0,
        "robotId": "mm-01",
        "names": ["shoulder_pan"],
    }
    assert not retain and ("mm/v1/mm-01/telemetry/joints", 0) in client.qos
    client.connected = False
    link.telemetry("telemetry/joints", {"names": []})
    assert len(sent(client, "telemetry/joints")) == 1
