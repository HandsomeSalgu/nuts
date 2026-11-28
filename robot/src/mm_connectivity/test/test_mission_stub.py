"""mission_stub 단위 테스트 (ROS·MQTT 없이). 저장소 루트에서 `pytest -q`."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

from mission_core import ACTIONS, MissionCore  # noqa: E402
from mission_stub import STUB, stub_handlers  # noqa: E402

STEPS = {
    "INSPECTION": [
        {"seq": 1, "action": "NAVIGATE", "params": {"target": "eq-lin-01.dock"}},
        {"seq": 2, "action": "DOCK", "params": {"equipmentId": "eq-lin-01"}},
        {"seq": 3, "action": "CHECK_BOLT", "params": {"boltIds": ["b01", "b02"]}},
    ],
    "MAINTENANCE": [
        {"seq": 1, "action": "CHANGE_BIT", "params": {"bitId": "SKT7"}},
        {"seq": 2, "action": "NAVIGATE", "params": {"target": "eq-lin-01.dock"}},
        {"seq": 3, "action": "DOCK", "params": {"equipmentId": "eq-lin-01"}},
        {"seq": 4, "action": "FASTEN", "params": {"boltIds": ["b01", "b02"], "bitId": "SKT7"}},
        {"seq": 5, "action": "CHECK_BOLT", "params": {"boltIds": ["b01", "b02"]}},
    ],
    "RETURN": [
        {"seq": 1, "action": "UNDOCK", "params": {}},
        {"seq": 2, "action": "NAVIGATE", "params": {"target": "home"}},
    ],
}


def order(order_type: str, steps: list | None = None) -> dict:
    return {
        "schemaVersion": "1.0",
        "ts": 0,
        "robotId": "mm-01",
        "orderId": f"ord-1-{order_type.lower()}",
        "workOrderId": "wo-1",
        "orderType": order_type,
        "equipmentId": "eq-lin-01",
        "bitId": "HEX3",
        "steps": steps if steps is not None else STEPS[order_type],
    }


def run_order(order_type: str, delay=0.5):
    sleeps, out = [], []
    core = MissionCore(
        "mm-01",
        lambda suffix, payload, retain: out.append((suffix, payload)),
        stub_handlers(delay, sleep=sleeps.append),
        clock=lambda: 0,
    )
    run = core.on_order(order(order_type))
    assert run is not None
    return core.run(run), [p for s, p in out if s == "event"], sleeps, core


def of(events, etype):
    return [e for e in events if e["type"] == etype]


def test_covers_every_action():
    assert set(stub_handlers(0.0)) == ACTIONS


def test_inspection_reports_loose_suspected_without_reading_marks():
    # MVP 시나리오 3.1: 이상 이벤트를 믿고 풀림 의심, 마킹은 보지 않았으니 NOT_VISIBLE
    result, events, _, _ = run_order("INSPECTION")
    assert result == "COMPLETED"
    found = of(events, "INSPECTION_RESULT")
    assert [e["boltId"] for e in found] == ["b01", "b02"]
    assert all(
        (e["torqueMark"], e["robotVerdict"], e["equipmentId"])
        == ("NOT_VISIBLE", "LOOSE_SUSPECTED", "eq-lin-01")
        for e in found
    )
    finished = of(events, "STEP_FINISHED")
    assert all(e["result"] == "SUCCEEDED" and STUB in e["detail"] for e in finished)


def test_maintenance_stops_at_fasten_ng_without_fake_success():
    # 체결 기능이 없으므로 첫 볼트 NG → FASTEN_FAILED, 뒤 단계는 하지 않는다
    result, events, _, core = run_order("MAINTENANCE")
    assert result == "FAILED"
    (fasten,) = of(events, "FASTEN_RESULT")
    assert (fasten["boltId"], fasten["result"], fasten["revolutions"]) == ("b01", "NG", 0.0)
    assert fasten["stopReason"] == STUB and fasten["bitId"] == "SKT7"
    assert isinstance(fasten["durationMs"], int)
    finished = of(events, "STEP_FINISHED")
    assert [e["action"] for e in finished] == ["CHANGE_BIT", "NAVIGATE", "DOCK", "FASTEN"]
    assert (finished[-1]["result"], finished[-1]["failureCode"]) == ("FAILED", "FASTEN_FAILED")
    assert not of(events, "INSPECTION_RESULT")
    done = events[-1]
    assert (done["type"], done["result"], done["failedStepSeq"], done["failureCode"]) == (
        "ORDER_FINISHED",
        "FAILED",
        4,
        "FASTEN_FAILED",
    )
    (bit,) = of(events, "BIT_CHANGE_RESULT")
    assert bit["bitId"] == "SKT7" and core.state.bit_id == "SKT7"


def test_fasten_without_bolts_fails():
    out = stub_handlers(0.0)["FASTEN"]({"params": {"boltIds": []}}, order("MAINTENANCE"), None)
    assert (out.ok, out.failure_code) == (False, "FASTEN_FAILED")


def test_check_after_maintenance_is_ok_and_other_orders_unknown():
    # MVP 시나리오 3.2: 정비 뒤 확인은 OK (체결 성공 판단은 FASTEN_RESULT 하나)
    check = stub_handlers(0.0)["CHECK_BOLT"]
    step = {"params": {"boltIds": ["b01"]}}
    for order_type, verdict in (("MAINTENANCE", "OK"), ("RETURN", "UNKNOWN")):
        got = []
        assert check(step, order(order_type), lambda t, f, got=got: got.append(f)).ok
        assert [(f["torqueMark"], f["robotVerdict"]) for f in got] == [("NOT_VISIBLE", verdict)]


def test_return_completes():
    result, events, _, _ = run_order("RETURN")
    assert result == "COMPLETED"
    assert [e["action"] for e in of(events, "STEP_FINISHED")] == ["UNDOCK", "NAVIGATE"]


def test_waits_per_step_and_per_bolt():
    _, _, sleeps, _ = run_order("INSPECTION", delay=0.5)
    assert sleeps == [0.5] * 4  # NAVIGATE, DOCK, CHECK_BOLT 볼트 2
    _, _, sleeps, _ = run_order("MAINTENANCE", delay=0.5)
    assert sleeps == [0.5] * 4  # CHANGE_BIT, NAVIGATE, DOCK, FASTEN 첫 볼트에서 끝


def test_no_wait_when_delay_is_zero():
    _, _, sleeps, _ = run_order("INSPECTION", delay=0.0)
    assert sleeps == []


def test_event_count_matches():
    for order_type in STEPS:
        _, events, _, _ = run_order(order_type)
        done = events[-1]
        assert done["type"] == "ORDER_FINISHED"
        assert done["eventCount"] == len(events) - 1
