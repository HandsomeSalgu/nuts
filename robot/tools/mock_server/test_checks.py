"""mock_server checks 단위 테스트. 저장소 루트에서 `pytest -q`."""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import checks  # noqa: E402
from checks import DEFAULT_BOLTS, OrderWatch, build_order, judge  # noqa: E402

ROBOT = "sim-01"


def maintenance():
    return build_order(ROBOT, 7, 2, "MAINTENANCE", 0, "eq-lin-01", ["eq-lin-01-b01"], "HEX3")


def ev(n, etype, **kw):
    return {
        "schemaVersion": "1.0",
        "ts": 1,
        "robotId": ROBOT,
        "eventId": f"e{n}",
        "type": etype,
        "orderId": "ord-7-2",
        "workOrderId": "wo-7",
        **kw,
    }


def good_events():
    out, n = [], 0
    actions = ["CHANGE_BIT", "NAVIGATE", "DOCK", "FASTEN", "CHECK_BOLT"]
    for seq, action in enumerate(actions, start=1):
        out.append(ev(n := n + 1, "STEP_STARTED", stepSeq=seq, action=action))
        if action == "CHANGE_BIT":
            out.append(ev(n := n + 1, "BIT_CHANGE_RESULT", bitId="HEX3", result="OK"))
        if action == "FASTEN":
            out.append(ev(n := n + 1, "FASTEN_RESULT", boltId="eq-lin-01-b01", result="OK"))
        if action == "CHECK_BOLT":
            out.append(
                ev(n := n + 1, "INSPECTION_RESULT", boltId="eq-lin-01-b01", robotVerdict="OK")
            )
        out.append(ev(n := n + 1, "STEP_FINISHED", stepSeq=seq, action=action, result="SUCCEEDED"))
    out.append(ev(n + 1, "ORDER_FINISHED", result="COMPLETED", failedStepSeq=None, eventCount=n))
    return out


def test_build_order_matches_spec():
    o = maintenance()
    assert o["orderId"] == "ord-7-2" and o["workOrderId"] == "wo-7"
    assert [s["action"] for s in o["steps"]] == [
        "CHANGE_BIT",
        "NAVIGATE",
        "DOCK",
        "FASTEN",
        "CHECK_BOLT",
    ]
    assert [s["seq"] for s in o["steps"]] == [1, 2, 3, 4, 5]
    assert o["steps"][1]["params"]["target"] == "eq-lin-01.dock"
    ret = build_order(ROBOT, 7, 3, "RETURN", 0, "eq-lin-01")
    assert ret["equipmentId"] is None and ret["bitId"] is None
    assert ret["steps"][-1]["params"]["target"] == "home"


def test_good_run_passes():
    w = OrderWatch(maintenance(), ROBOT, sent_at=0.0)
    w.on_state({"orderId": "ord-7-2", "orderState": "ACCEPTED"}, 0.5)
    for e in good_events():
        w.on_event(e, 1.0)
    w.on_event(good_events()[0], 1.1)  # 중복
    assert w.complete(1.2)
    assert w.verify() == []
    assert w.duplicates == 1


def test_missing_event_and_late_accept_reported():
    w = OrderWatch(maintenance(), ROBOT, sent_at=0.0)
    events = [e for e in good_events() if e["type"] != "FASTEN_RESULT"]
    for e in events:
        w.on_event(e, 6.0)  # 단계 보고가 첫 수락 신호, 6 s 뒤
    assert not w.complete(6.0)  # eventCount 만큼 아직 안 옴
    assert w.complete(17.0)  # 10 s 기다린 뒤
    problems = w.verify()
    assert any("수락이" in p for p in problems)
    assert any("eventCount" in p for p in problems)
    assert any("FASTEN_RESULT 없음" in p for p in problems)


def test_rejected():
    w = OrderWatch(maintenance(), ROBOT, sent_at=0.0)
    w.on_state({"orderId": None, "rejectedOrder": {"orderId": "ord-7-2", "reason": "BUSY"}}, 0.1)
    assert w.verify() == ["거절됨: BUSY"]


def test_accept_timeout():
    w = OrderWatch(maintenance(), ROBOT, sent_at=0.0)
    assert not w.accept_timed_out(4.9)
    assert w.accept_timed_out(5.1)


def test_judge_rules():
    def r(bolt, verdict):
        return {"boltId": bolt, "robotVerdict": verdict}

    ok = [r(b, "OK") for _, b, _ in DEFAULT_BOLTS]
    assert judge(ok, DEFAULT_BOLTS) == ("NO_ISSUE", {})
    loose = [r("eq-lin-01-b01", "LOOSE_SUSPECTED"), *ok[1:]]
    assert judge(loose, DEFAULT_BOLTS) == ("LOOSE", {"HEX3": ["eq-lin-01-b01"]})
    assert judge(ok[:2], DEFAULT_BOLTS)[0] == "UNDETERMINED"  # 결과 빠진 볼트
    assert judge([], DEFAULT_BOLTS)[0] == "UNDETERMINED"
    assert judge([*ok[:2], r("eq-lin-01-b03", "UNKNOWN")], DEFAULT_BOLTS)[0] == "UNDETERMINED"


# ---- 원격 조작 (원격 조작 규격 v0.7) ----
HEAD = {"schemaVersion": "1.0", "ts": 1, "robotId": ROBOT}


def test_teleop_messages_shape():
    start = checks.teleop_actions(ROBOT, "ia-1", "teleopStart", "tp-1", 5)
    assert start["schemaVersion"] == "1.1"
    assert start["actions"] == [
        {"actionId": "ia-1", "actionType": "teleopStart", "params": {"sessionId": "tp-1"}}
    ]
    cmd = checks.teleop_command(ROBOT, "tp-1", 3, 5, {})
    assert (cmd["space"], cmd["seq"], cmd["joint"], cmd["spindle"]) == ("JOINT", 3, {}, 0)
    loc = checks.locate_request(ROBOT, "loc-1", 320.0, 240.0, 5)
    assert (loc["requestId"], loc["u"], loc["v"]) == ("loc-1", 320.0, 240.0)


def test_check_teleop_state():
    good = {
        "mode": "TELEOP",
        "teleop": {
            "sessionId": "tp-1",
            "lastSeq": 0,
            "holding": False,
            "armed": True,
            "limited": [],
            "reached": False,
        },
    }
    assert checks.check_teleop_state(good, "tp-1") == []
    assert checks.check_teleop_state({"mode": "IDLE", "teleop": None}, "tp-1") == [
        "state.mode IDLE (TELEOP 이어야)",
        "state.teleop 없음",
    ]


def test_check_teleop_event():
    good = {
        **HEAD,
        "eventId": "e1",
        "type": "TELEOP_ENDED",
        "orderId": None,
        "workOrderId": None,
        "sessionId": "tp-1",
        "reason": "REQUESTED",
        "durationMs": 4200,
    }
    assert checks.check_teleop_event(good, "TELEOP_ENDED", "tp-1", ROBOT) == []
    bad = {**good, "orderId": "ord-1-1", "durationMs": 1.5}
    assert checks.check_teleop_event(bad, "TELEOP_ENDED", "tp-1", ROBOT) == [
        "TELEOP_ENDED: orderId·workOrderId 가 null 이 아님",
        "TELEOP_ENDED: durationMs 가 정수가 아님",
    ]


def test_check_locate_aim_joints():
    answer = {
        **HEAD,
        "requestId": "loc-1",
        "ok": False,
        "reason": "NO_DEPTH",
        "point": None,
        "distance": None,
        "reachable": False,
        "unreachable": "",
        "goal": None,
    }
    assert checks.check_locate(answer, "loc-1", ROBOT) == []
    assert "locate: point 형식 {'x': 1}" in checks.check_locate(
        {**answer, "ok": True, "point": {"x": 1}}, "loc-1", ROBOT
    )
    aim = {**HEAD, "width": 640, "height": 480, "axisU": [1.0], "axisV": [2.0], "hit": None}
    assert checks.check_aim(aim, ROBOT) == []
    assert checks.check_aim({**aim, "axisV": []}, ROBOT) == ["aim: axisU·axisV 길이가 다름"]
    joints = {**HEAD, "names": ["shoulder_pan"], "positions": [0.1], "velocities": []}
    assert checks.check_joints(joints, ROBOT) == []
    assert checks.check_joints({**joints, "positions": []}, ROBOT) == [
        "joints: names·positions 길이가 다름"
    ]
