"""teleop_core 단위 테스트 (ROS·MQTT 없이). 저장소 루트에서 `pytest -q`.

기준: Docs/spec/teleop-protocol.md v0.7.
"""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import teleop_core as tc  # noqa: E402
from mission_core import MissionCore  # noqa: E402

SID = "tp-5"
NOW = 1_792_022_600_000  # [ms]


def msg(**kw):
    base = {"schemaVersion": "1.0", "ts": NOW, "robotId": "mm-01", "sessionId": SID, "seq": 1}
    return {**base, **kw}


def parse(m, last_seq=0, now=NOW):
    return tc.parse_command(m, SID, last_seq, now, 1000)


# ---- parse_command (규격 4.2·6장) ----
def test_joint_command_maps_names_in_order_and_missing_are_zero():
    verdict, cmd = parse(msg(space="JOINT", joint={"elbow_flex": -0.5, "shoulder_pan": 1.0}))
    assert verdict == tc.OK
    assert (cmd.space, cmd.joint, cmd.seq, cmd.session_id) == (0, (1.0, 0.0, -0.5, 0.0), 1, SID)


def test_tcp_and_point_commands():
    _, tcp = parse(msg(space="TCP", tcp={"x": 0.3, "pitch": -1}, spindle=0))
    assert (tcp.space, tcp.tcp) == (1, (0.3, 0.0, 0.0, -1.0))
    _, point = parse(msg(space="POINT", point={"x": 0.18, "y": 0.02, "z": 0.004}, speed=0.3))
    assert (point.space, point.point, point.speed) == (2, (0.18, 0.02, 0.004), 0.3)


def test_unused_fields_may_be_zero_or_null():
    verdict, _ = parse(
        msg(space="JOINT", joint={"wrist_flex": 0.2}, tcp={"x": 0, "y": 0}, point=None)
    )
    assert verdict == tc.OK


@pytest.mark.parametrize(
    "m, last_seq, now, verdict",
    [
        (msg(space="JOINT", sessionId="tp-other"), 0, NOW, tc.DROP_SESSION),
        (msg(space="JOINT", seq=4), 4, NOW, tc.DROP_OLD),
        (msg(space="JOINT", ts=NOW - 1001), 0, NOW, tc.DROP_STALE),
    ],
)
def test_dropped_without_command(m, last_seq, now, verdict):
    assert parse(m, last_seq, now) == (verdict, None)


@pytest.mark.parametrize(
    "m",
    [
        msg(space="SPIN"),  # 지원하지 않는 space
        msg(space="JOINT", joint={"wrist_roll": 0.5}),  # 모르는 관절 (5번은 spindle)
        msg(space="JOINT", joint={"shoulder_pan": 1.5}),  # 범위 밖
        msg(space="JOINT", joint={"shoulder_pan": True}),
        msg(space="JOINT", joint={"shoulder_pan": math.nan}),
        msg(space="JOINT", tcp={"x": 0.4}),  # space 와 맞지 않는 필드
        msg(space="TCP", tcp={"roll": 0.1}),
        msg(space="POINT", point={"x": 0.1, "y": 0.0}, speed=0.3),  # z 없음
        msg(space="POINT", point={"x": 0.1, "y": 0.0, "z": 0.0}),  # speed 없음
        msg(space="POINT", point={"x": 3.0, "y": 0.0, "z": 0.0}, speed=0.3),  # 너무 멂
        msg(space="POINT", point={"x": 0.1, "y": 0.0, "z": 0.0}, speed=1.5),
        msg(space="JOINT", spindle=2),
        msg(space="JOINT", ts="later"),
    ],
)
def test_malformed_becomes_stop_with_its_seq(m):
    verdict, cmd = parse(m, last_seq=0)
    assert verdict == tc.STOP
    assert cmd == tc.Command(SID, 1)  # 관절 공간, 모두 0
    assert cmd.joint == (0.0, 0.0, 0.0, 0.0) and cmd.space == 0


@pytest.mark.parametrize(
    "m", [None, "x", {"seq": 3}, msg(space="JOINT", seq="3"), msg(space="JOINT", seq=True)]
)
def test_malformed_without_seq_stops_with_next_seq(m):
    verdict, cmd = parse(m, last_seq=7)
    assert verdict == tc.STOP and cmd.seq == 8 and cmd.session_id == SID


def test_once_calls_only_first():
    calls = []
    once = tc.Once(calls.append)
    assert once(1) is True and once(2) is False
    assert calls == [1]


# ---- TeleopCore ----
class Bus:
    def __init__(self):
        self.out = []

    def __call__(self, suffix, payload, retain):
        self.out.append((suffix, payload, retain))

    def states(self):
        return [p for s, p, _ in self.out if s == "state"]

    def events(self, etype=None):
        return [p for s, p, _ in self.out if s == "event" and etype in (None, p["type"])]

    def action(self, action_id):
        (a,) = [a for a in self.states()[-1]["actionStates"] if a["actionId"] == action_id]
        return a["status"], a["reason"]


class FakeRos:
    def __init__(self):
        self.starts, self.ends, self.commands, self.locates = [], [], [], []

    def start(self, session_id, done):
        self.starts.append((session_id, done))

    def end(self, session_id, done):
        self.ends.append((session_id, done))

    def command(self, cmd):
        self.commands.append(cmd)

    def locate(self, u, v, done):
        self.locates.append((u, v, done))


class Clock:
    def __init__(self):
        self.ms, self.s = NOW, 100.0

    def wall(self):
        return self.ms

    def mono(self):
        return self.s


def make():
    bus, ros, clock, telemetry = Bus(), FakeRos(), Clock(), []
    core = MissionCore("mm-01", bus, {}, clock=clock.wall)
    teleop = tc.TeleopCore(
        core,
        ros,
        lambda suffix, body: telemetry.append((suffix, body)),
        clock=clock.wall,
        monotonic=clock.mono,
    )
    return core, teleop, bus, ros, clock, telemetry


def action(kind, action_id="ia-1", sid=SID):
    params = {} if sid is None else {"sessionId": sid}
    return {
        "schemaVersion": "1.1",
        "actions": [{"actionId": action_id, "actionType": kind, "params": params}],
    }


def started():
    core, teleop, bus, ros, clock, telemetry = make()
    core.on_instant_actions(action("teleopStart"))
    ros.starts[0][1](True, "")
    return core, teleop, bus, ros, clock, telemetry


def test_start_is_running_then_finished_with_event_and_mode():
    core, teleop, bus, ros, *_ = make()
    core.on_instant_actions(action("teleopStart"))
    assert bus.action("ia-1") == ("RUNNING", None)
    assert [s for s, _ in ros.starts] == [SID]
    assert bus.states()[-1]["mode"] == "IDLE" and bus.states()[-1]["teleop"] is None
    ros.starts[0][1](True, "")
    state = bus.states()[-1]
    assert bus.action("ia-1") == ("FINISHED", None)
    assert state["mode"] == "TELEOP"
    assert state["teleop"] == {
        "sessionId": SID,
        "lastSeq": 0,
        "holding": False,
        "armed": False,
        "limited": [],
        "reached": False,
    }
    (event,) = bus.events("TELEOP_STARTED")
    assert (event["sessionId"], event["orderId"], event["workOrderId"]) == (SID, None, None)
    assert {"eventId", "ts", "robotId", "schemaVersion"} <= set(event)


def test_same_session_again_finishes_without_calling_ros():
    core, _, bus, ros, *_ = started()
    core.on_instant_actions(action("teleopStart", "ia-2"))
    assert bus.action("ia-2") == ("FINISHED", None) and len(ros.starts) == 1


@pytest.mark.parametrize("reason", ["ARM_POWER_FAILED", "DRIVER_NOT_READY", "NOT_IDLE"])
def test_rejected_start_keeps_idle_with_robot_reason(reason):
    core, _, bus, ros, *_ = make()
    core.on_instant_actions(action("teleopStart"))
    ros.starts[0][1](False, reason)
    assert bus.action("ia-1") == ("FAILED", reason)
    assert bus.states()[-1]["mode"] == "IDLE" and not bus.events("TELEOP_STARTED")


def test_start_refused_when_busy_or_empty_session():
    core, _, bus, ros, *_ = started()
    core.on_instant_actions(action("teleopStart", "ia-2", sid="tp-other"))
    assert bus.action("ia-2") == ("FAILED", "NOT_IDLE")
    core.on_instant_actions(action("teleopStart", "ia-3", sid=""))
    assert bus.action("ia-3") == ("FAILED", "EMPTY_SESSION_ID")
    assert len(ros.starts) == 1


def test_start_refused_while_order_running():
    core, _, bus, ros, *_ = make()
    core.state.order_state, core.state.mode = "RUNNING", "AUTO"
    core.on_instant_actions(action("teleopStart"))
    assert bus.action("ia-1") == ("FAILED", "NOT_IDLE") and ros.starts == []


def test_orders_rejected_with_mode_while_starting_and_in_teleop():
    order = {
        "schemaVersion": "1.0",
        "robotId": "mm-01",
        "orderId": "ord-1-1",
        "orderType": "RETURN",
        "steps": [{"seq": 1, "action": "UNDOCK", "params": {}}],
    }
    core, _, bus, ros, *_ = make()
    core.on_instant_actions(action("teleopStart"))
    assert core.on_order(order) is None
    assert bus.states()[-1]["rejectedOrder"] == {"orderId": "ord-1-1", "reason": "MODE"}
    ros.starts[0][1](True, "")
    assert core.on_order({**order, "orderId": "ord-1-2"}) is None
    assert bus.states()[-1]["rejectedOrder"]["reason"] == "MODE"


def test_commands_are_relayed_only_in_session():
    core, teleop, _, ros, *_ = make()
    assert teleop.on_command(msg(space="JOINT")) == tc.DROP_IDLE
    core.on_instant_actions(action("teleopStart"))
    assert teleop.on_command(msg(space="JOINT")) == tc.DROP_IDLE  # 아직 시작 중
    ros.starts[0][1](True, "")
    assert teleop.on_command(msg(space="JOINT", joint={"shoulder_pan": 0.5})) == tc.OK
    assert teleop.on_command(msg(space="JOINT", seq=1)) == tc.DROP_OLD
    assert teleop.on_command({"junk": 1}) == tc.STOP
    assert [(c.seq, c.joint[0]) for c in ros.commands] == [(1, 0.5), (2, 0.0)]


def test_end_requested():
    core, _, bus, ros, clock, _ = started()
    clock.ms += 4200
    core.on_instant_actions(action("teleopEnd", "ia-2"))
    assert bus.action("ia-2") == ("RUNNING", None)
    assert [s for s, _ in ros.ends] == [SID]
    ros.ends[0][1](True, "")
    assert bus.action("ia-2") == ("FINISHED", None)
    assert bus.states()[-1]["mode"] == "IDLE" and bus.states()[-1]["teleop"] is None
    (event,) = bus.events("TELEOP_ENDED")
    assert (event["sessionId"], event["reason"], event["durationMs"]) == (SID, "REQUESTED", 4200)


def test_end_closes_even_when_teleop_node_does_not_answer():
    core, _, bus, ros, *_ = started()
    core.on_instant_actions(action("teleopEnd", "ia-2"))
    ros.ends[0][1](False, "NOT_TELEOP")  # 답 없음·이미 끝남
    assert bus.action("ia-2") == ("FINISHED", None) and bus.states()[-1]["mode"] == "IDLE"


def test_end_refusals():
    core, _, bus, *_ = make()
    core.on_instant_actions(action("teleopEnd"))
    assert bus.action("ia-1") == ("FAILED", "NOT_TELEOP")
    core, _, bus, *_ = started()
    core.on_instant_actions(action("teleopEnd", "ia-2", sid="tp-other"))
    assert bus.action("ia-2") == ("FAILED", "SESSION_MISMATCH")


def test_end_while_starting_ends_after_start():
    core, _, bus, ros, *_ = make()
    core.on_instant_actions(action("teleopStart"))
    core.on_instant_actions(action("teleopEnd", "ia-2"))
    assert bus.action("ia-2") == ("RUNNING", None)
    ros.starts[0][1](True, "")
    assert [s for s, _ in ros.ends] == [SID]
    ros.ends[0][1](True, "")
    assert bus.action("ia-1") == ("FINISHED", None)
    assert bus.action("ia-2") == ("FINISHED", None)
    assert [e["reason"] for e in bus.events("TELEOP_ENDED")] == ["REQUESTED"]


def test_session_timeout_from_teleop_node_after_seen():
    core, teleop, bus, ros, *_ = make()
    core.on_instant_actions(action("teleopStart"))
    ros.starts[0][1](True, "")
    teleop.on_ros_state({"session_id": ""})  # 시작 전에 낸 옛 상태: 아직 끝내지 않는다
    assert bus.states()[-1]["mode"] == "TELEOP"
    teleop.on_ros_state({"session_id": SID, "last_seq": 3, "armed": True})
    assert bus.states()[-1]["teleop"]["lastSeq"] == 3
    teleop.on_ros_state({"session_id": ""})
    assert bus.states()[-1]["mode"] == "IDLE"
    assert [e["reason"] for e in bus.events("TELEOP_ENDED")] == ["SESSION_TIMEOUT"]
    assert ros.ends == []


def test_session_ended_by_robot_carries_its_reason():
    # 팔이 오류로 빠져 teleop_node 가 끝냄 (mm_teleop 질문 28). 모르는 사유는 SESSION_TIMEOUT
    for given, sent in (
        ("ARM_LOST", "ARM_LOST"),
        ("SESSION_TIMEOUT", "SESSION_TIMEOUT"),
        ("X", "SESSION_TIMEOUT"),
    ):
        core, teleop, bus, ros, *_ = make()
        core.on_instant_actions(action("teleopStart"))
        ros.starts[0][1](True, "")
        teleop.on_ros_state({"session_id": SID})
        teleop.on_ros_state({"session_id": "", "ended_reason": given})
        assert bus.states()[-1]["mode"] == "IDLE"
        assert [e["reason"] for e in bus.events("TELEOP_ENDED")] == [sent]
        assert ros.ends == []


def test_state_seen_before_start_reply_counts():
    core, teleop, bus, ros, *_ = make()
    core.on_instant_actions(action("teleopStart"))
    teleop.on_ros_state({"session_id": SID})  # teleop_node 는 답하기 전에 새 상태를 낸다
    ros.starts[0][1](True, "")
    teleop.on_ros_state({"session_id": ""})
    assert [e["reason"] for e in bus.events("TELEOP_ENDED")] == ["SESSION_TIMEOUT"]


def test_flag_change_publishes_state_immediately():
    _, teleop, bus, *_ = started()
    teleop.on_ros_state({"session_id": SID, "holding": False, "armed": True})
    n = len(bus.states())
    teleop.on_ros_state({"session_id": SID, "holding": False, "armed": True, "last_seq": 9})
    assert len(bus.states()) == n  # last_seq 만 바뀜: 1 Hz 를 기다린다
    teleop.on_ros_state({"session_id": SID, "holding": True, "armed": True})
    assert len(bus.states()) == n + 1 and bus.states()[-1]["teleop"]["holding"] is True


@pytest.mark.parametrize("down", ["OFFLINE", "CONNECTIONBROKEN"])
def test_server_lost_ends_session(down):
    _, teleop, bus, ros, *_ = started()
    teleop.on_server_connection(down)
    assert [s for s, _ in ros.ends] == [SID]
    assert teleop.on_command(msg(space="JOINT")) == tc.DROP_IDLE  # 끝내는 중
    ros.ends[0][1](True, "")
    assert [e["reason"] for e in bus.events("TELEOP_ENDED")] == ["SERVER_LOST"]
    assert bus.states()[-1]["mode"] == "IDLE"


def test_link_lost_ends_session_and_online_restores():
    _, teleop, bus, ros, *_ = started()
    teleop.on_link_lost()
    ros.ends[0][1](True, "")
    assert [e["reason"] for e in bus.events("TELEOP_ENDED")] == ["SERVER_LOST"]
    assert teleop.server_ok is False
    teleop.on_server_connection("ONLINE")
    assert teleop.server_ok is True


def test_link_lost_while_starting_ends_right_after_start():
    core, teleop, bus, ros, *_ = make()
    core.on_instant_actions(action("teleopStart"))
    teleop.on_link_lost()
    assert ros.ends == []
    ros.starts[0][1](True, "")
    assert [s for s, _ in ros.ends] == [SID]
    ros.ends[0][1](True, "")
    assert [e["type"] for e in bus.events()] == ["TELEOP_STARTED", "TELEOP_ENDED"]
    assert bus.events("TELEOP_ENDED")[0]["reason"] == "SERVER_LOST"


def test_sim_without_teleop_keeps_not_supported():
    bus = Bus()
    core = MissionCore("sim-01", bus, {})
    core.on_instant_actions(action("teleopStart"))
    assert bus.action("ia-1") == ("FAILED", "NOT_SUPPORTED")
    assert bus.states()[-1]["teleop"] is None


# ---- 터치 위치·공구 축·관절 값 ----
def test_locate_request_and_answer():
    _, teleop, _, ros, _, telemetry = make()
    assert teleop.on_locate({"requestId": "loc-1", "u": 320, "v": 240.5}) is True
    u, v, done = ros.locates[0]
    assert (u, v) == (320.0, 240.5)
    done(
        {
            "ok": True,
            "reason": "",
            "point": (0.182, 0.021, 0.004),
            "distance": math.nan,
            "reachable": True,
            "unreachable": "",
            "goal": (0.182, 0.021, 0.034),
        }
    )
    ((suffix, body),) = telemetry
    assert suffix == "telemetry/teleop/locate"
    assert body == {
        "requestId": "loc-1",
        "ok": True,
        "reason": "",
        "point": {"x": 0.182, "y": 0.021, "z": 0.004},
        "distance": None,
        "reachable": True,
        "unreachable": "",
        "goal": {"x": 0.182, "y": 0.021, "z": 0.034},
    }


def test_locate_failures():
    _, teleop, _, ros, _, telemetry = make()
    teleop.on_locate({"requestId": "loc-1", "u": "a", "v": 1})
    teleop.on_locate({"requestId": "loc-2", "u": 1, "v": 2})
    ros.locates[0][2](None)  # 답 없음
    teleop.on_locate({"requestId": "loc-3", "u": 1, "v": 2})
    ros.locates[1][2]({"ok": True, "reason": "", "point": (0.1, 0, 0), "goal": (0, 0, 0)})
    answers = [b for _, b in telemetry]
    assert [(a["requestId"], a["ok"], a["reason"]) for a in answers[:2]] == [
        ("loc-1", False, "INVALID_REQUEST"),
        ("loc-2", False, "NOT_READY"),
    ]
    assert answers[0]["point"] is None and answers[0]["goal"] is None
    assert answers[2]["goal"] is None  # 0 = 목표를 정하지 못함
    assert teleop.on_locate({"u": 1, "v": 2}) is False  # requestId 없음: 답할 수 없다


def test_aim_is_throttled_to_5_hz():
    _, teleop, _, _, clock, telemetry = make()
    aim = {"width": 640, "height": 480, "axis_u": [1, 2], "axis_v": [3, 4], "hit": False}
    teleop.on_aim(aim)
    clock.s += 0.1
    teleop.on_aim({**aim, "hit": True, "hit_u": 5, "hit_v": 6, "hit_distance": 0.04})
    clock.s += 0.1
    teleop.on_aim({**aim, "hit": True, "hit_u": 5, "hit_v": 6, "hit_distance": 0.04})
    assert [b["hit"] for _, b in telemetry] == [None, {"u": 5.0, "v": 6.0, "distance": 0.04}]
    assert telemetry[0] == (
        "telemetry/teleop/aim",
        {"width": 640, "height": 480, "axisU": [1.0, 2.0], "axisV": [3.0, 4.0], "hit": None},
    )


def test_joints_keep_arm_joints_and_skip_stale():
    _, teleop, _, _, clock, telemetry = make()
    assert teleop.publish_joints() is False
    names = ["wheel_left", "shoulder_pan", "wrist_roll", "gripper"]
    teleop.on_joint_state(names, [9.0, 0.1, 12.5, 0.0], [])
    assert teleop.publish_joints() is True
    assert telemetry[-1] == (
        "telemetry/joints",
        {"names": ["shoulder_pan", "wrist_roll"], "positions": [0.1, 12.5], "velocities": []},
    )
    teleop.on_joint_state(["shoulder_pan"], [0.2], [0.3])
    teleop.publish_joints()
    assert telemetry[-1][1]["velocities"] == [0.3]
    clock.s += tc.JOINTS_FRESH + 0.1
    assert teleop.publish_joints() is False


def test_stale_param_is_checked():
    core = MissionCore("mm-01", Bus(), {})
    with pytest.raises(ValueError):
        tc.TeleopCore(core, FakeRos(), lambda s, b: None, stale=0.0)
