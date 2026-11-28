"""mission_core 단위 테스트 (ROS·MQTT 없이). 저장소 루트에서 `pytest -q`."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

from mission_core import MissionCore, StepOutcome  # noqa: E402


def ok_handler(step, order, emit):
    return StepOutcome(True)


def make_order(order_id="ord-1-1", steps=None, **kw):
    steps = steps or [
        {"seq": 1, "action": "CHANGE_BIT", "params": {"bitId": "HEX3"}},
        {"seq": 2, "action": "FASTEN", "params": {"boltIds": ["b01", "b02"], "bitId": "HEX3"}},
    ]
    return {
        "schemaVersion": "1.0",
        "ts": 0,
        "robotId": "sim-01",
        "orderId": order_id,
        "workOrderId": "wo-1",
        "orderType": "MAINTENANCE",
        "equipmentId": "eq-lin-01",
        "bitId": "HEX3",
        "steps": steps,
        **kw,
    }


class Bus:
    def __init__(self):
        self.out = []

    def __call__(self, suffix, payload, retain):
        self.out.append((suffix, payload, retain))

    def events(self):
        return [p for s, p, _ in self.out if s == "event"]

    def last_state(self):
        return [p for s, p, _ in self.out if s == "state"][-1]


def make_core(handlers=None):
    bus = Bus()

    def change_bit(step, order, emit):
        emit("BIT_CHANGE_RESULT", {"bitId": step["params"]["bitId"], "result": "OK"})
        return StepOutcome(True)

    def fasten(step, order, emit):
        for b in step["params"]["boltIds"]:
            emit("FASTEN_RESULT", {"boltId": b, "result": "OK"})
        return StepOutcome(True)

    base = {a: ok_handler for a in ("NAVIGATE", "DOCK", "UNDOCK", "CHECK_BOLT")}
    base.update(CHANGE_BIT=change_bit, FASTEN=fasten)
    base.update(handlers or {})
    return MissionCore("sim-01", bus, base), bus


def test_accept_and_complete_with_event_count():
    core, bus = make_core()
    run = core.on_order(make_order())
    assert run is not None
    assert bus.last_state()["orderState"] == "ACCEPTED"
    assert bus.last_state()["mode"] == "AUTO"

    assert core.run(run) == "COMPLETED"
    types = [e["type"] for e in bus.events()]
    assert types == [
        "STEP_STARTED",
        "BIT_CHANGE_RESULT",
        "STEP_FINISHED",
        "STEP_STARTED",
        "FASTEN_RESULT",
        "FASTEN_RESULT",
        "STEP_FINISHED",
        "ORDER_FINISHED",
    ]
    fin = bus.events()[-1]
    assert fin["eventCount"] == 7
    assert fin["result"] == "COMPLETED" and fin["failureCode"] is None
    assert len({e["eventId"] for e in bus.events()}) == 8
    assert all(e["orderId"] == "ord-1-1" and e["workOrderId"] == "wo-1" for e in bus.events())
    st = bus.last_state()
    assert st["orderState"] == "COMPLETED" and st["mode"] == "IDLE" and st["bitId"] == "HEX3"
    assert st["orderId"] == "ord-1-1"  # 끝난 뒤에도 남는다 (규격 4.2)


def test_duplicate_order_ignored():
    core, bus = make_core()
    assert core.on_order(make_order()) is not None
    n = len(bus.out)
    assert core.on_order(make_order()) is None
    assert len(bus.out) == n  # 상태도 다시 내지 않는다


def test_busy_rejected_without_hiding_running_order():
    core, bus = make_core()
    core.on_order(make_order("ord-1-1"))
    assert core.on_order(make_order("ord-1-2")) is None
    st = bus.last_state()
    assert st["rejectedOrder"] == {"orderId": "ord-1-2", "reason": "BUSY"}
    assert st["orderId"] == "ord-1-1" and st["orderState"] == "ACCEPTED"


def test_invalid_and_unknown_bit():
    core, bus = make_core()
    bad_seq = make_order("ord-1-1", steps=[{"seq": 2, "action": "DOCK", "params": {}}])
    assert core.on_order(bad_seq) is None
    assert bus.last_state()["rejectedOrder"]["reason"] == "INVALID_ORDER"

    assert core.on_order(make_order("ord-1-2", robotId="mm-01")) is None
    assert bus.last_state()["rejectedOrder"]["reason"] == "INVALID_ORDER"

    assert core.on_order(make_order("ord-1-3", bitId="HEX9")) is None
    assert bus.last_state()["rejectedOrder"]["reason"] == "UNKNOWN_BIT"
    assert bus.last_state()["orderId"] is None  # 거절은 orderId 를 바꾸지 않는다


def test_failure_stops_and_reports_code():
    def fail(step, order, emit):
        return StepOutcome(False, "FASTEN_FAILED", "닿지 못함", retries=1)

    core, bus = make_core({"FASTEN": fail})
    assert core.run(core.on_order(make_order())) == "FAILED"
    fin = bus.events()[-1]
    assert fin["failedStepSeq"] == 2 and fin["failureCode"] == "FASTEN_FAILED"
    step_fin = bus.events()[-2]
    assert step_fin["result"] == "FAILED" and step_fin["retries"] == 1
    assert bus.last_state()["orderState"] == "FAILED"


def test_handler_exception_becomes_internal_error():
    def boom(step, order, emit):
        raise RuntimeError("x")

    core, bus = make_core({"CHANGE_BIT": boom})
    assert core.run(core.on_order(make_order())) == "FAILED"
    assert bus.events()[-1]["failureCode"] == "INTERNAL_ERROR"
    assert bus.events()[-1]["eventCount"] == 2  # STEP_STARTED, STEP_FINISHED


def test_accepts_next_order_after_finish():
    core, bus = make_core()
    core.run(core.on_order(make_order("ord-1-1")))
    assert core.on_order(make_order("ord-1-2")) is not None


def test_instant_actions_not_supported():
    core, bus = make_core()
    core.on_instant_actions({"actions": [{"actionId": "ia-1", "actionType": "pause"}]})
    assert bus.last_state()["actionStates"] == [
        {"actionId": "ia-1", "actionType": "pause", "status": "FAILED", "reason": "NOT_SUPPORTED"}
    ]
