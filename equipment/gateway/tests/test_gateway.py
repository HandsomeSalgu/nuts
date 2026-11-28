"""진동 요약(6.4)·이상 이벤트(7.1) 만들기, state·event 발행 (4.2, 6장)."""

import re

from conftest import EQ, FakeLink, Harness

ISO_KST = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}\+09:00$")


def _vibration(h):
    return [b for p, b in h.up.sent if p == f"/api/equipment/{EQ}/vibration-samples"]


def _anomalies(h):
    return [b for p, b in h.up.sent if p == "/api/anomaly-events"]


def test_vibration_summary_per_segment(harness):
    h = harness
    h.home()
    h.cmd("RUN", "eqc-1-1", shaftRps=2.0)
    h.run(45_000)
    bodies = _vibration(h)
    assert len(bodies) >= 3  # 편도 등속 구간마다 한 번 (약 10 s)
    for body in bodies:
        assert [s["sensor_id"] for s in body["samples"]] == ["S_A", "S_B"]
        for s in body["samples"]:
            assert ISO_KST.match(s["measured_at"])
            assert s["source"] == "MOCK" and s["level"] == "NORMAL"
            assert s["operating"]["shaft_rps"] == 2.0 and s["operating"]["direction"] in "+-"
            f = s["features"]
            assert set(f["axes"]) == {"x", "y", "z"}
            assert len(f["axes"]["x"]["orders"]) == 11
            assert abs(sum(f["axis_share"].values()) - 1) < 0.01
            assert f["anomaly_score"] < 3.0 and f["threshold"] == 3.0
            assert f["baseline_id"].startswith("bl-eq-lin-01-2rps-")
            assert f["calibration_id"] in ("cal-sa-mock", "cal-sb-mock")
            assert f["quality"]["samples"] >= 8192 and f["quality"]["clipped_samples"] == 0
            assert f["change_ratio_ab"] is not None
    assert _anomalies(h) == []
    # 가감속 구간은 보내지 않으므로 등속 구간 수보다 많지 않다
    dirs = [b["samples"][0]["operating"]["direction"] for b in bodies]
    assert all(a != b for a, b in zip(dirs, dirs[1:], strict=False))


def test_anomaly_once_after_three_in_a_row(harness):
    h = harness
    h.home()
    h.cmd("RUN", "eqc-1-1", shaftRps=2.0)
    h.run(15_000)
    h.eq.inject_loose(1.0)
    h.run(70_000)
    levels = [s["level"] for b in _vibration(h) for s in b["samples"] if s["sensor_id"] == "S_A"]
    assert "WARNING" in levels and "CRITICAL" in levels
    first_bad = levels.index("WARNING")
    assert levels[first_bad : first_bad + 3] == ["WARNING", "WARNING", "CRITICAL"]

    events = _anomalies(h)
    assert len(events) == 1  # 이상 상태 동안 다시 보내지 않는다
    ev = events[0]
    assert ev["equipment_id"] == EQ and ev["level"] == "CRITICAL" and ev["source"] == "MOCK"
    assert ISO_KST.match(ev["detected_at"])
    d = ev["detail"]
    assert d["dominant_sensor"] == "S_A" and d["consecutive"] == 3 and d["threshold"] == 3.0
    assert d["anomaly_score"] > 3.0 and d["change_ratio_ab"] > 1  # 모터 쪽
    assert d["operating"]["shaft_rps"] == 2.0
    # detected_at 은 세 번째로 넘은 진동 요약의 measured_at
    third = [
        s
        for b in _vibration(h)
        for s in b["samples"]
        if s["sensor_id"] == "S_A" and s["level"] == "CRITICAL"
    ][0]
    assert ev["detected_at"] == third["measured_at"]

    # 정상으로 돌아왔다가 다시 이상이 되면 또 보낸다
    h.eq.inject_loose(0.0)
    h.run(40_000)
    h.eq.inject_loose(1.0)
    h.run(50_000)
    assert len(_anomalies(h)) == 2
    assert _anomalies(h)[0]["external_id"] != _anomalies(h)[1]["external_id"]


def test_anomaly_resent_after_dropped(harness):
    """7.1 이 4xx 로 버려지면(미등록 설비, 키 오류) 이상이 계속될 때 다음 구간에서 다시 보낸다."""
    h = harness
    h.home()
    h.cmd("RUN", "eqc-1-1", shaftRps=2.0)
    h.run(15_000)
    h.eq.inject_loose(1.0)
    h.run(60_000)
    assert len(_anomalies(h)) == 1
    h.run(15_000)
    assert len(_anomalies(h)) == 1  # 버려지지 않았으면 이상 상태 동안 다시 보내지 않는다

    h.up.on_drop("/api/anomaly-events", 404)
    h.run(15_000)
    assert len(_anomalies(h)) == 2

    h.up.on_drop(f"/api/equipment/{EQ}/vibration-samples", 404)  # 6.4 는 상관없다
    h.run(15_000)
    assert len(_anomalies(h)) == 2


def test_no_samples_while_stopped(harness):
    harness.home()
    harness.run(20_000)
    assert _vibration(harness) == []


def test_state_published_on_change_and_1hz():
    link = FakeLink()
    h = Harness(None, link=link)
    link.go_online()
    h.run(3_000)
    states = link.of("state")
    assert len(states) == 1  # 멈춰 있으면 바뀔 때만
    assert all(r for s, _, r, _ in link.published if s == "state")  # retain
    st = states[0]
    for k in ("schemaVersion", "ts", "equipmentId", "source", "mode", "homed", "position"):
        assert k in st
    assert st["links"] == {"mcu": "OK", "sA": "OK", "sB": "OK"}

    h.cmd("ENABLE", "eqc-1-1")
    h.cmd("HOME", "eqc-1-2")
    h.run(3_000)
    homing = [s for s in link.of("state") if s["mode"] == "HOMING"]
    assert 3 <= len(homing) <= 6  # 1Hz (+ 방향 바뀜)

    # 다시 접속하면 바뀐 것이 없어도 다시 보낸다
    n = len(link.of("state"))
    link.connected.clear()
    h.run(100)
    link.go_online()
    h.run(10)
    assert len(link.of("state")) == n + 1


def test_events_resent_until_puback():
    link = FakeLink()
    h = Harness(None, link=link)
    h.cmd("ENABLE", "eqc-1-1")  # 끊긴 동안 생긴 이벤트
    h.cmd("DISABLE", "eqc-1-2")
    assert link.of("event") == []
    link.go_online()
    h.run(10)
    sent = link.of("event")
    assert [e["cmdId"] for e in sent] == ["eqc-1-1", "eqc-1-2"]  # 순서대로

    h.run(10)
    assert len(link.of("event")) == 2  # PUBACK 을 기다리는 동안 다시 보내지 않는다

    link.connected.clear()  # PUBACK 전에 끊김 → 다시 접속하면 처음부터 다시
    link.go_online()
    h.run(10)
    again = link.of("event")[2:]
    assert [e["eventId"] for e in again] == [e["eventId"] for e in sent]

    link.ack_all()
    assert h.store.pending_events() == []


def test_data_loss_rate_limited(harness):
    h = harness
    h.eq.inject_data_loss(crc_errors=2, sensor="sA", fifo_overruns=1, lost_blocks=3)
    h.run(20)
    h.eq.inject_data_loss(crc_errors=1, sensor="sB", lost_blocks=1)
    h.run(20)
    evs = h.events("VIBRATION_DATA_LOSS")
    assert len(evs) == 1
    loss = evs[0]["loss"]
    assert loss["crcErrors"] == 2 and loss["sensors"] == {
        "sA": {"fifoOverruns": 1, "lostBlocks": 3}
    }
    h.run(10_000)
    evs = h.events("VIBRATION_DATA_LOSS")
    assert len(evs) == 2 and evs[1]["loss"]["sensors"] == {
        "sB": {"fifoOverruns": 0, "lostBlocks": 1}
    }
