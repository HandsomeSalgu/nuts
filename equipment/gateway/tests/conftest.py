import json
import threading

import pytest
from gateway.app import Gateway
from gateway.calibrate import STEP_MS, record_mock_baseline
from gateway.mock_equipment import MockEquipment, MockParams
from gateway.store import Store

EQ = "eq-lin-01"


@pytest.fixture(scope="session")
def baseline():
    return record_mock_baseline(EQ, [2.0], per_direction=4)


class FakeUploader:
    def __init__(self):
        self.sent: list[tuple[str, dict]] = []

    def start(self):
        pass

    def stop(self):
        pass

    def enqueue(self, path, body):
        self.sent.append((path, body))


class _Info:
    def __init__(self, mid, rc=0):
        self.mid, self.rc = mid, rc


class FakeLink:
    """MqttLink 대신: 발행한 것을 모은다. PUBACK 은 ack() 로 흉내."""

    def __init__(self):
        self.connected = threading.Event()
        self.published: list[tuple[str, dict, bool, int]] = []
        self._mid = 0
        self.on_cmd = self.on_online = self.on_published = None

    def start(self):
        pass

    def stop(self):
        pass

    def publish(self, suffix, msg, retain=False):
        if not self.connected.is_set():
            return _Info(0, rc=4)
        self._mid += 1
        self.published.append((suffix, json.loads(json.dumps(msg)), retain, self._mid))
        return _Info(self._mid)

    def go_online(self):
        self.connected.set()
        self.on_online()

    def ack_all(self):
        for _, _, _, mid in self.published:
            self.on_published(mid)

    def of(self, suffix):
        return [m for s, m, _, _ in self.published if s == suffix]


class Harness:
    """가짜 설비 + 게이트웨이를 시뮬레이션 시각으로 돌린다."""

    def __init__(self, baseline=None, store=None, link=None, timeouts_s=None):
        self.t = 1_800_000_000_000
        self.eq = MockEquipment(MockParams(seed=3))
        self.store = store or Store(":memory:")
        self.up = FakeUploader()
        self.link = link
        self.gw = Gateway(
            EQ,
            self.eq,
            self.store,
            self.up,
            link,
            baseline,
            timeouts_s=timeouts_s,
            clock=lambda: self.t,
        )
        self.gw.tick()

    def cmd(self, action=None, cmd_id="eqc-1-1", raw=None, **extra):
        if raw is None:
            msg = {
                "schemaVersion": "1.0",
                "ts": self.t,
                "equipmentId": EQ,
                "cmdId": cmd_id,
                "workOrderId": "wo-1",
                "action": action,
                **extra,
            }
            raw = json.dumps(msg)
        self.gw._cmd_inbox.put(raw.encode() if isinstance(raw, str) else raw)
        self.gw.tick()

    def run(self, ms):
        for _ in range(ms // STEP_MS):
            self.t += STEP_MS
            self.gw.tick()

    def run_until(self, cond, limit_ms=120_000):
        for _ in range(limit_ms // STEP_MS):
            self.t += STEP_MS
            self.gw.tick()
            if cond():
                return
        raise AssertionError("시간 안에 조건을 만족하지 않음")

    def events(self, kind=None):
        evs = [json.loads(p) for _, p in self.store.pending_events(10_000)]
        return [e for e in evs if kind is None or e["type"] == kind]

    def result(self, cmd_id):
        rs = [e for e in self.events() if e.get("cmdId") == cmd_id and e["type"].startswith("CMD_")]
        return rs[-1] if rs else None

    def home(self):
        self.cmd("ENABLE", "eqc-0-1")
        self.cmd("HOME", "eqc-0-2")
        self.run_until(lambda: self.result("eqc-0-2") is not None, 60_000)
        assert self.result("eqc-0-2")["type"] == "CMD_DONE"


@pytest.fixture
def harness(baseline):
    return Harness(baseline)
