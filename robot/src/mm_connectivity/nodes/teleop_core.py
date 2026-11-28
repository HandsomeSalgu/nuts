"""원격 조작 서버 경로의 로봇 쪽 코어 (Docs/spec/teleop-protocol.md v0.7).
ROS·MQTT 를 모른다.

mqtt_bridge.py 가 ROS 쪽(TeleopRos: teleop_node 의 /teleop/start·end·command, touch_target 의
/teleop/locate)을 끼우고, mission_link.py 가 MQTT 메시지를 넘긴다. 모드·즉시 명령 응답·이벤트는
MissionCore 의 상태와 잠금을 같이 쓴다 (지시와 원격 조작이 겹치지 않게).

- teleopStart·teleopEnd (규격 4.1): IDLE·지시 없음에서만 시작한다. /teleop/start 는 실물 첫 시작 때
  팔 토크를 켜느라 몇 초 걸릴 수 있어 actionStates 를 RUNNING 으로 두었다가 답이 오면
  FINISHED·FAILED 로 바꾼다. 같은 sessionId 를 다시 받으면 성공이다
- teleop (4.2): 세션·seq·ts 를 보고 TeleopCommand 로 옮긴다. 데드맨(T_hold·재무장·T_session)은
  teleop_node 가 하므로 여기서는 되풀이하지 않는다
- state.teleop (4.3): /teleop/state 를 camelCase 로. holding·armed·reached 가 바뀌면
  state 를 바로 낸다. teleop_node 가 스스로 세션을 끝내면 그 사유(ended_reason)로 TELEOP_ENDED
  (T_session 이면 SESSION_TIMEOUT, 팔이 오류로 빠지면 ARM_LOST)
- 터치 위치(4.6)·공구 축(4.7)·관절 값(4.5)은 telemetry 로 보낸다 (QoS 0)
- ⚠️ 안전 로직 (사람 검토 대상): 서버 끊김(5장 SERVER_LOST), 오래된 명령 버리기(T_stale),
  형식이 틀린 명령 → 정지(T-10)
"""

import math
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from mission_core import LIVE_ORDER_STATES, MissionCore

TELEOP_ACTIONS = ("teleopStart", "teleopEnd")
ARM_JOINTS = (
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
)  # TeleopCommand.joint 순서
TELEMETRY_JOINTS = (*ARM_JOINTS, "wrist_roll")  # telemetry/joints 로 보내는 관절 (규격 4.5)
TCP_AXES = ("x", "y", "z", "pitch")  # TeleopCommand.tcp 순서
POINT_AXES = ("x", "y", "z")
SPACES = {"JOINT": 0, "TCP": 1, "POINT": 2}  # TeleopCommand.SPACE_*
# ⚠️ 안전 로직 (사람 검토 대상): T_stale. 서버 ts 와 받은 시각(로봇 벽시계)의 차이가
# 이보다 크면 버린다. 두 시계 차이(NTP)보다 커야 한다 (규격 6장). 값은 사람이 정한다 (T-2)
STALE_DEFAULT = 1.0  # [s]
POINT_LIMIT = (
    2.0  # [m] 이보다 먼 점은 형식이 틀린 것으로 본다 (팔이 닿는 곳은 팔 받침에서 0.4 m 안)
)
SERVER_DOWN = ("OFFLINE", "CONNECTIONBROKEN")
AIM_PERIOD = 0.19  # [s] telemetry/teleop/aim 은 5 Hz 이하 (규격 3장)
JOINTS_FRESH = 1.0  # [s] 이보다 오래된 /joint_states 는 보내지 않는다
START_TIMEOUT = 7.0  # [s] /teleop/start 답 (실물 첫 시작은 토크 켜기 최대 4 s, 서버는 8 s 기다린다)
END_TIMEOUT = 4.0  # [s] /teleop/end 답 (서버는 5 s 기다린다)
LOCATE_TIMEOUT = 1.0  # [s] /teleop/locate 답 (규격 4.6: 로봇은 1초 안에 답한다)

# 명령 판정 (parse_command). OK 와 STOP 만 /teleop/command 로 보낸다
OK = "OK"
STOP = "STOP"  # 형식이 틀림·지원하지 않는 space → 정지 명령 (T-10)
DROP_IDLE = "DROP_IDLE"  # 세션이 없음 (시작 중·끝내는 중 포함)
DROP_SESSION = "DROP_SESSION"  # 다른 세션
DROP_OLD = "DROP_OLD"  # seq 가 이미 쓴 번호 이하
DROP_STALE = "DROP_STALE"  # ts 가 T_stale 보다 오래됨

# teleopStart 실패 사유 (규격 4.1, mm_teleop teleop_session 과 같은 이름)
NOT_IDLE = "NOT_IDLE"
DRIVER_NOT_READY = "DRIVER_NOT_READY"
EMPTY_SESSION_ID = "EMPTY_SESSION_ID"
NOT_TELEOP = "NOT_TELEOP"
SESSION_MISMATCH = "SESSION_MISMATCH"
# TELEOP_ENDED reason (규격 4.4)
REQUESTED = "REQUESTED"
SESSION_TIMEOUT = "SESSION_TIMEOUT"
SERVER_LOST = "SERVER_LOST"
ARM_LOST = "ARM_LOST"  # 팔이 오류로 빠짐 (v0.8, mm_teleop README 질문 28)
# teleop_node 가 스스로 끝낼 때 /teleop/state ended_reason 으로 알리는 사유.
# 그 밖이면 SESSION_TIMEOUT
ENDED_BY_ROBOT = (SESSION_TIMEOUT, ARM_LOST)
# 터치 위치를 물을 수 없을 때 (4.6)
INVALID_REQUEST = "INVALID_REQUEST"
NOT_READY = "NOT_READY"


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass(frozen=True)
class Command:
    """mm_interfaces/TeleopCommand 에 옮길 값. 기본값은 정지(관절 공간, 모두 0)다."""

    session_id: str
    seq: int
    space: int = SPACES["JOINT"]
    joint: tuple = (0.0, 0.0, 0.0, 0.0)
    tcp: tuple = (0.0, 0.0, 0.0, 0.0)
    point: tuple = (0.0, 0.0, 0.0)
    speed: float = 0.0
    spindle: int = 0


def _number(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
        return None
    return float(v)


def _ratio(v) -> float | None:
    x = _number(v)
    return x if x is not None and -1.0 <= x <= 1.0 else None


def _axes(obj, names: tuple, check: Callable, required: bool) -> tuple | None:
    """{이름: 값} → names 순서의 튜플. 모르는 이름·틀린 값이면 None.

    빠진 이름은 0 이다 (required 면 None).
    """
    if not isinstance(obj, dict) or any(k not in names for k in obj):
        return None
    if required and any(k not in obj for k in names):
        return None
    values = tuple(check(obj.get(k, 0.0)) for k in names)
    return None if any(v is None for v in values) else values


def _is_zero(obj) -> bool:
    """쓰지 않는 칸: 없거나 null 이거나 모두 0 이면 된다 (규격 4.2 'space 와 맞지 않는 필드')."""
    if obj is None:
        return True
    return isinstance(obj, dict) and all(_number(v) == 0.0 for v in obj.values())


def parse_command(
    msg, session_id: str, last_seq: int, now: int, stale_ms: int
) -> tuple[str, Command | None]:
    """teleop 메시지 하나를 판정한다 (규격 4.2·6장). (판정, 보낼 명령 또는 None).

    ⚠️ 안전 로직 (사람 검토 대상): 형식이 틀린 메시지는 정지 명령(모두 0)으로 바꾼다 (T-10).
    seq 를 모르면 last_seq + 1 로 보낸다. 다른 세션·이미 쓴 seq·오래된 ts 는 버린다.
    """

    def stop(seq=None):
        return STOP, Command(session_id, seq if seq is not None else last_seq + 1)

    if not isinstance(msg, dict) or not isinstance(msg.get("sessionId"), str):
        return stop()
    if msg["sessionId"] != session_id:
        return DROP_SESSION, None
    seq = msg.get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        return stop()
    if seq <= last_seq:
        return DROP_OLD, None
    ts = msg.get("ts")
    if isinstance(ts, bool) or not isinstance(ts, int):
        return stop(seq)
    if now - ts > stale_ms:
        return DROP_STALE, None
    space = SPACES.get(msg.get("space"))
    spindle = msg.get("spindle", 0)
    if space is None or isinstance(spindle, bool) or spindle not in (-1, 0, 1):
        return stop(seq)
    kw = {"space": space, "spindle": int(spindle)}
    unused = [k for k in ("joint", "tcp", "point") if k != msg["space"].lower()]
    if any(not _is_zero(msg.get(k)) for k in unused):
        return stop(seq)
    if space == SPACES["JOINT"]:
        kw["joint"] = _axes(msg.get("joint", {}), ARM_JOINTS, _ratio, required=False)
    elif space == SPACES["TCP"]:
        kw["tcp"] = _axes(msg.get("tcp", {}), TCP_AXES, _ratio, required=False)
    else:

        def coordinate(v):
            x = _number(v)
            return x if x is not None and abs(x) <= POINT_LIMIT else None

        kw["point"] = _axes(msg.get("point"), POINT_AXES, coordinate, required=True)
        speed = _number(msg.get("speed"))
        kw["speed"] = speed if speed is not None and 0.0 <= speed <= 1.0 else None
    if any(v is None for v in kw.values()):
        return stop(seq)
    return OK, Command(session_id, seq, **kw)


class Once:
    """콜백을 한 번만 부른다 (서비스 답과 시간 초과 중 먼저 온 것). 여러 스레드에서 불러도 된다."""

    def __init__(self, fn: Callable):
        self.fn = fn
        self.lock = threading.Lock()
        self.done = False

    def __call__(self, *args) -> bool:
        with self.lock:
            if self.done:
                return False
            self.done = True
        self.fn(*args)
        return True


def teleop_state(ros: dict | None, session_id: str | None) -> dict | None:
    """state.teleop (규격 4.3). ros 는 마지막 /teleop/state (snake_case dict)."""
    if session_id is None:
        return None
    mine = ros if ros and ros.get("session_id") == session_id else {}
    return {
        "sessionId": session_id,
        "lastSeq": int(mine.get("last_seq", 0)),
        "holding": bool(mine.get("holding", False)),
        "armed": bool(mine.get("armed", False)),
        "limited": list(mine.get("limited", [])),
        "reached": bool(mine.get("reached", False)),
    }


def _flags(ros: dict | None) -> tuple:
    ros = ros or {}
    return ros.get("session_id"), ros.get("holding"), ros.get("armed"), ros.get("reached")


def _point(p) -> dict | None:
    if p is None:
        return None
    x, y, z = (_number(v) for v in p)
    return None if None in (x, y, z) else {"x": x, "y": y, "z": z}


def locate_answer(request_id: str, result: dict | None) -> dict:
    """telemetry/teleop/locate 본문 (규격 4.6, 머리 필드 빼고).

    result 는 /teleop/locate 응답 (ok, reason, point (x,y,z), distance, reachable,
    unreachable, goal (x,y,z)) 또는 답 없음 None.
    """
    if result is None:
        result = {"ok": False, "reason": NOT_READY}
    ok = bool(result.get("ok"))
    goal = result.get("goal") if ok else None
    if goal is not None and all(_number(v) == 0.0 for v in goal):
        goal = None  # TeleopLocate: 목표를 정하지 못하면 0
    return {
        "requestId": request_id,
        "ok": ok,
        "reason": str(result.get("reason", "")),
        "point": _point(result.get("point")) if ok else None,
        "distance": _number(result.get("distance")) if ok else None,
        "reachable": bool(result.get("reachable", False)) and ok,
        "unreachable": str(result.get("unreachable", "")),
        "goal": _point(goal),
    }


def aim_body(aim: dict) -> dict:
    """telemetry/teleop/aim 본문 (규격 4.7, 머리 필드 빼고).

    aim 은 /teleop/aim (snake_case dict).
    """
    hit = None
    if aim.get("hit"):
        hit = {
            "u": float(aim["hit_u"]),
            "v": float(aim["hit_v"]),
            "distance": float(aim["hit_distance"]),
        }
    return {
        "width": int(aim["width"]),
        "height": int(aim["height"]),
        "axisU": [float(u) for u in aim["axis_u"]],
        "axisV": [float(v) for v in aim["axis_v"]],
        "hit": hit,
    }


def joints_body(names, positions, velocities) -> dict:
    """telemetry/joints 본문 (규격 4.5, 머리 필드 빼고). 팔 관절 5개만, ROS /joint_states 순서."""
    names, positions, velocities = list(names), list(positions), list(velocities)
    keep = [i for i, n in enumerate(names) if n in TELEMETRY_JOINTS]
    has_velocity = len(velocities) == len(names)
    return {
        "names": [names[i] for i in keep],
        "positions": [float(positions[i]) for i in keep],
        "velocities": [float(velocities[i]) for i in keep] if has_velocity else [],
    }


class TeleopCore:
    """원격 조작 세션. MissionCore 에 붙어(core.teleop) 같은 잠금을 쓴다.

    ros 는 start(session_id, done(accepted, reason)), end(session_id, done(accepted, reason)),
    command(Command), locate(u, v, done(result dict 또는 None)) 를 가진다. done 은 어느 스레드에서
    불려도 된다 (답 또는 시간 초과로 한 번). telemetry(suffix, body) 는 QoS 0 으로 보낸다.
    """

    def __init__(
        self,
        core: MissionCore,
        ros,
        telemetry: Callable[[str, dict], None],
        stale: float = STALE_DEFAULT,
        clock: Callable[[], int] = now_ms,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        if not 0.0 < stale <= 5.0:
            raise ValueError(f"teleop_stale 는 0 보다 크고 5 s 이하여야 한다: {stale}")
        self.core = core
        self.ros = ros
        self.telemetry = telemetry
        self.stale_ms = int(stale * 1000)
        self.clock = clock
        self.monotonic = monotonic
        self.lock = core.lock
        self.session_id: str | None = None  # 진행 중인 세션
        self.pending: str | None = None  # /teleop/start 답을 기다리는 세션
        self.pending_end: list[str] = []  # 시작 중에 온 teleopEnd 의 actionId
        self.ending: str | None = None  # 끝내는 중이면 TELEOP_ENDED reason
        self.end_actions: list[str] = []  # 끝나면 FINISHED 로 바꿀 teleopEnd 의 actionId
        self.started_at = 0
        self.last_seq = 0  # 마지막으로 teleop_node 에 넘긴 seq
        self.ros_state: dict | None = None  # 마지막 /teleop/state
        self.seen = False  # 이 세션이 /teleop/state 에 한 번이라도 나왔는가
        self.server_ok = True  # 서버 connection 이 ONLINE (모르면 ONLINE 으로 본다)
        self.aim_at = -math.inf
        self.joints: tuple | None = None  # (받은 시각 [s], names, positions, velocities)
        core.teleop = self

    # ---- MissionCore 가 부른다 (core.lock 안) ----
    @staticmethod
    def handles(action_type) -> bool:
        return action_type in TELEOP_ACTIONS

    def busy(self) -> bool:
        """원격 조작 중이거나 시작 중이면 지시를 MODE 로 거절한다."""
        return self.session_id is not None or self.pending is not None

    def state_field(self) -> dict | None:
        return teleop_state(self.ros_state, self.session_id)

    def on_action(self, action: dict) -> tuple[str, str | None, Callable | None]:
        """즉시 명령 하나 → (status, reason, 잠금 밖에서 부를 일 또는 None)."""
        action_id = action.get("actionId")
        params = action.get("params") if isinstance(action.get("params"), dict) else {}
        sid = params.get("sessionId")
        if action.get("actionType") == "teleopStart":
            return self._on_start(action_id, sid)
        return self._on_end(action_id, sid)

    def _on_start(self, action_id, sid) -> tuple[str, str | None, Callable | None]:
        if not isinstance(sid, str) or not sid:
            return "FAILED", EMPTY_SESSION_ID, None
        if sid == self.session_id and self.ending is None:
            return "FINISHED", None, None  # 같은 세션 (QoS 1 중복, 규격 4.1)
        if sid == self.pending:
            return "RUNNING", None, None
        state = self.core.state
        if self.busy() or state.mode != "IDLE" or state.order_state in LIVE_ORDER_STATES:
            return "FAILED", NOT_IDLE, None
        self.pending = sid
        return (
            "RUNNING",
            None,
            lambda: self.ros.start(
                sid, lambda ok, reason: self._started(action_id, sid, ok, reason)
            ),
        )

    def _on_end(self, action_id, sid) -> tuple[str, str | None, Callable | None]:
        if self.pending is not None and sid == self.pending:
            self.pending_end.append(action_id)  # 시작 답을 받은 뒤 끝낸다
            return "RUNNING", None, None
        if self.session_id is None:
            return "FAILED", NOT_TELEOP, None
        if sid != self.session_id:
            return "FAILED", SESSION_MISMATCH, None
        return "RUNNING", None, lambda: self._end(REQUESTED, action_id)

    # ---- 세션 시작·끝 ----
    def _started(self, action_id, sid: str, accepted: bool, reason: str) -> None:
        """/teleop/start 답 (아무 스레드)."""
        then = None
        with self.lock:
            if self.pending != sid:
                return
            self.pending = None
            ends, self.pending_end = self.pending_end, []
            if not accepted:
                self.core.set_action_state(
                    action_id, "teleopStart", "FAILED", reason or DRIVER_NOT_READY
                )
                for end_id in ends:
                    self.core.set_action_state(end_id, "teleopEnd", "FAILED", NOT_TELEOP)
            else:
                self.session_id, self.started_at = sid, self.clock()
                # teleop_node 는 답하기 전에 새 세션 상태를 낸다. 그 상태가 답보다 먼저 왔을 수 있다
                seen = (self.ros_state or {}).get("session_id") == sid
                self.last_seq, self.seen, self.ending = 0, seen, None
                self.core.state.mode = "TELEOP"
                self.core.set_action_state(action_id, "teleopStart", "FINISHED", None)
                self.core.free_event("TELEOP_STARTED", {"sessionId": sid})
                if ends:
                    then = (REQUESTED, ends)
                elif not self.server_ok:
                    then = (SERVER_LOST, [])  # 시작하는 동안 서버가 끊겼다
        self.core.publish_state()
        if then:
            reason_end, end_ids = then
            self._end(reason_end, *end_ids)

    def _end(self, reason: str, *action_ids) -> None:
        """세션을 끝낸다: /teleop/end 를 부르고 답(또는 시간 초과) 뒤 IDLE (아무 스레드)."""
        with self.lock:
            if self.session_id is None:
                for action_id in action_ids:
                    self.core.set_action_state(action_id, "teleopEnd", "FINISHED", None)
                sid = None
            else:
                self.end_actions += list(action_ids)
                sid = None if self.ending else self.session_id
                self.ending = self.ending or reason
        if sid is None:
            self.core.publish_state()
            return
        # teleop_node 가 답하지 않아도(꺼짐·시간 초과) 세션은 닫는다: 명령을 더 넘기지 않으니
        # teleop_node 는 데드맨(T_hold)으로 서고 T_session 뒤 스스로 세션을 끝낸다
        self.ros.end(sid, lambda _accepted, _reason: self._ended(sid))

    def _ended(self, sid: str) -> None:
        with self.lock:
            if self.session_id != sid:
                return
            self._finish(self.ending or REQUESTED)
        self.core.publish_state()

    def _finish(self, reason: str) -> None:
        """세션을 닫는다 (core.lock 안). TELEOP_ENDED, 모드 IDLE, 기다리던 teleopEnd 는 FINISHED."""
        sid = self.session_id
        self.core.free_event(
            "TELEOP_ENDED",
            {
                "sessionId": sid,
                "reason": reason,
                "durationMs": max(0, self.clock() - self.started_at),
            },
        )
        if self.core.state.mode == "TELEOP":
            self.core.state.mode = "IDLE"
        for action_id in self.end_actions:
            self.core.set_action_state(action_id, "teleopEnd", "FINISHED", None)
        self.session_id, self.ending, self.end_actions = None, None, []
        self.ros_state, self.seen = None, False

    # ---- MQTT 수신 (mission_link) ----
    def on_command(self, msg) -> str:
        """teleop 메시지 하나. 판정을 돌려준다 (로그용)."""
        with self.lock:
            if self.session_id is None or self.ending is not None:
                return DROP_IDLE
            verdict, command = parse_command(
                msg, self.session_id, self.last_seq, self.clock(), self.stale_ms
            )
            if command is not None:
                self.last_seq = command.seq
        if command is not None:
            self.ros.command(command)
        return verdict

    def on_server_connection(self, state) -> None:
        """⚠️ 안전 로직 (사람 검토 대상): 서버가 OFFLINE·CONNECTIONBROKEN 이면 세션을 바로 끝낸다."""
        with self.lock:
            self.server_ok = state not in SERVER_DOWN
            lost = not self.server_ok and self.session_id is not None
        if lost:
            self._end(SERVER_LOST)

    def on_link_lost(self) -> None:
        """⚠️ 안전 로직 (사람 검토 대상): 브로커 연결이 끊기면 서버가 보이지 않으므로
        세션을 바로 끝낸다. 다시 붙으면 retain 된 서버 connection 으로 server_ok 를 다시 정한다.
        """
        with self.lock:
            self.server_ok = False
            lost = self.session_id is not None
        if lost:
            self._end(SERVER_LOST)

    def on_locate(self, msg) -> bool:
        """teleop/locate 요청 하나. requestId 가 없으면 답할 수 없어 버린다 (False)."""
        if not isinstance(msg, dict):
            return False
        request_id = msg.get("requestId")
        if not isinstance(request_id, str) or not request_id or len(request_id) > 64:
            return False
        u, v = _number(msg.get("u")), _number(msg.get("v"))
        if u is None or v is None:
            self._answer_locate(request_id, {"ok": False, "reason": INVALID_REQUEST})
            return True
        self.ros.locate(u, v, lambda result: self._answer_locate(request_id, result))
        return True

    def _answer_locate(self, request_id: str, result: dict | None) -> None:
        self.telemetry("telemetry/teleop/locate", locate_answer(request_id, result))

    # ---- ROS 수신 (mqtt_bridge) ----
    def on_ros_state(self, ros: dict) -> None:
        """/teleop/state 하나 (snake_case dict). 바뀌었으면 state 를 바로 낸다."""
        with self.lock:
            before = _flags(self.ros_state)
            self.ros_state = ros
            changed = _flags(ros) != before
            if self.session_id is not None and ros.get("session_id") == self.session_id:
                self.seen = True
            elif self.session_id is not None and self.seen and self.ending is None:
                # teleop_node 가 세션을 끝냄 (T_session 동안 명령 없음, 팔이 빠짐). 시작 직후
                # 늦게 온 옛 상태로 끝내지 않게, 이 세션이 상태에 한 번 나온 뒤에만 본다
                reason = ros.get("ended_reason")
                self._finish(reason if reason in ENDED_BY_ROBOT else SESSION_TIMEOUT)
                changed = True
        if changed:
            self.core.publish_state()

    def on_aim(self, aim: dict) -> None:
        now = self.monotonic()
        if now - self.aim_at < AIM_PERIOD:
            return
        self.aim_at = now
        self.telemetry("telemetry/teleop/aim", aim_body(aim))

    def on_joint_state(self, names, positions, velocities) -> None:
        self.joints = (self.monotonic(), names, positions, velocities)

    def publish_joints(self) -> bool:
        """10 Hz 로 부른다 (규격 4.5). 최근 /joint_states 가 없으면 보내지 않는다."""
        joints = self.joints
        if joints is None or self.monotonic() - joints[0] > JOINTS_FRESH:
            return False
        body = joints_body(*joints[1:])
        if not body["names"]:
            return False
        self.telemetry("telemetry/joints", body)
        return True
