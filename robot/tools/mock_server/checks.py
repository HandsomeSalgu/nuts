"""mock_server 의 지시 만들기·결과 검사 (MQTT 없음, 단위 테스트 대상).

기준: Docs/spec/robot-server-protocol.md (v0.4), Docs/spec/task-state.md 2장·4장.
"""

from dataclasses import dataclass, field

SCHEMA_VERSION = "1.0"
ACCEPT_TIMEOUT = 5.0  # [s] 규격 6.1
EVENT_WAIT = 10.0  # [s] ORDER_FINISHED 뒤 모자란 이벤트를 기다리는 시간 (규격 4.3)
RESULT_EVENT = {  # 단계 → 결과 이벤트 (규격 5.2)
    "CHANGE_BIT": "BIT_CHANGE_RESULT",
    "CHECK_BOLT": "INSPECTION_RESULT",
    "FASTEN": "FASTEN_RESULT",
}
# backend application.yml a201.bolts 와 같은 임시 체결 볼트 표 (설비, 볼트, 비트)
DEFAULT_BOLTS = [
    ("eq-lin-01", "eq-lin-01-b01", "HEX3"),
    ("eq-lin-01", "eq-lin-01-b02", "SKT7"),
    ("eq-lin-01", "eq-lin-01-b03", "PH2"),
]


def steps_for(order_type: str, equipment: str | None, bolts: list, bit: str | None) -> list:
    """지시 종류별 단계 (규격 5.1)"""
    dock = [
        {"action": "NAVIGATE", "params": {"target": f"{equipment}.dock"}},
        {"action": "DOCK", "params": {"equipmentId": equipment}},
    ]
    check = {"action": "CHECK_BOLT", "params": {"boltIds": bolts, "method": "TORQUE_MARK"}}
    if order_type == "INSPECTION":
        steps = [*dock, check]
    elif order_type == "MAINTENANCE":
        steps = [
            {"action": "CHANGE_BIT", "params": {"bitId": bit}},
            *dock,
            {"action": "FASTEN", "params": {"boltIds": bolts, "bitId": bit}},
            check,
        ]
    elif order_type == "RETURN":
        steps = [
            {"action": "UNDOCK", "params": {}},
            {"action": "NAVIGATE", "params": {"target": "home"}},
        ]
    else:
        raise ValueError(order_type)
    return [{"seq": i, **s} for i, s in enumerate(steps, start=1)]


def build_order(
    robot_id: str,
    task_id: int,
    seq: int,
    order_type: str,
    ts: int,
    equipment: str | None = None,
    bolts: list | None = None,
    bit: str | None = None,
) -> dict:
    """규격 4.4 지시. ID 형식은 규격 2장 (wo-{작업}, ord-{작업}-{순번})"""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "ts": ts,
        "robotId": robot_id,
        "orderId": f"ord-{task_id}-{seq}",
        "workOrderId": f"wo-{task_id}",
        "orderType": order_type,
        "equipmentId": None if order_type == "RETURN" else equipment,
        "bitId": bit if order_type == "MAINTENANCE" else None,
        "validationId": None,
        "steps": steps_for(order_type, equipment, bolts or [], bit),
    }


@dataclass
class OrderWatch:
    """지시 하나에 대한 로봇 응답을 모으고 규격대로 검사한다."""

    order: dict
    robot_id: str
    sent_at: float  # [s] 보낸 시각 (부르는 쪽 시계)
    accepted_at: float | None = None
    rejected: dict | None = None
    events: dict = field(default_factory=dict)  # eventId → 이벤트 (중복 제거)
    duplicates: int = 0
    finished: dict | None = None
    finished_at: float | None = None
    problems: list = field(default_factory=list)

    @property
    def order_id(self) -> str:
        return self.order["orderId"]

    def on_state(self, msg: dict, now: float) -> None:
        if self.accepted_at is None and msg.get("orderId") == self.order_id:
            self.accepted_at = now
        rejected = msg.get("rejectedOrder") or {}
        if self.rejected is None and rejected.get("orderId") == self.order_id:
            self.rejected = rejected

    def on_event(self, msg: dict, now: float) -> None:
        if msg.get("orderId") != self.order_id:
            return
        if msg.get("type") in ("STEP_STARTED", "STEP_FINISHED") and self.accepted_at is None:
            self.accepted_at = now  # 단계 보고도 수락으로 본다 (규격 6.1)
        eid = msg.get("eventId")
        if eid in self.events:
            self.duplicates += 1
            return
        self.events[eid] = msg
        if msg.get("type") == "ORDER_FINISHED":
            self.finished, self.finished_at = msg, now

    def accept_timed_out(self, now: float) -> bool:
        return (
            self.accepted_at is None
            and self.rejected is None
            and now - self.sent_at > ACCEPT_TIMEOUT
        )

    def body_events(self) -> list:
        return [e for e in self.events.values() if e.get("type") != "ORDER_FINISHED"]

    def complete(self, now: float) -> bool:
        """판단해도 되는가: ORDER_FINISHED 를 받았고 eventCount 만큼 받았거나 10 s 지남"""
        if self.finished is None:
            return False
        want = self.finished.get("eventCount")
        return len(self.body_events()) >= (want or 0) or now - self.finished_at > EVENT_WAIT

    def verify(self) -> list:
        """규격 위반 목록. 빈 목록이면 통과."""
        p = []
        if self.rejected:
            return [f"거절됨: {self.rejected.get('reason')}"]
        if self.accepted_at is None:
            p.append("수락 확인 없음")
        elif self.accepted_at - self.sent_at > ACCEPT_TIMEOUT:
            p.append(f"수락이 {self.accepted_at - self.sent_at:.1f} s 뒤 (기준 {ACCEPT_TIMEOUT} s)")
        if self.finished is None:
            return [*p, "ORDER_FINISHED 없음"]

        for e in self.events.values():
            for key in ("schemaVersion", "ts", "robotId", "eventId", "type", "workOrderId"):
                if key not in e:
                    p.append(f"{e.get('type')}: {key} 없음")
            if e.get("robotId") != self.robot_id:
                p.append(f"{e.get('type')}: robotId {e.get('robotId')}")
            if not isinstance(e.get("ts"), int):
                p.append(f"{e.get('type')}: ts 가 정수 ms 가 아님")
            if e.get("workOrderId") != self.order.get("workOrderId"):
                p.append(f"{e.get('type')}: workOrderId {e.get('workOrderId')}")

        fin = self.finished
        body = self.body_events()
        if fin.get("eventCount") != len(body):
            p.append(f"eventCount {fin.get('eventCount')} ≠ 받은 이벤트 {len(body)}")
        if fin.get("result") == "FAILED" and not fin.get("failureCode"):
            p.append("ORDER_FINISHED FAILED 인데 failureCode 없음")

        steps = {s["seq"]: s for s in self.order["steps"]}
        started = {e["stepSeq"]: e for e in body if e.get("type") == "STEP_STARTED"}
        ended = {e["stepSeq"]: e for e in body if e.get("type") == "STEP_FINISHED"}
        last = fin.get("failedStepSeq") or max(steps)
        for seq in range(1, last + 1):
            action = steps[seq]["action"]
            if seq not in started:
                p.append(f"단계 {seq} {action}: STEP_STARTED 없음")
            if seq not in ended:
                p.append(f"단계 {seq} {action}: STEP_FINISHED 없음")
                continue
            e = ended[seq]
            if e.get("action") != action:
                p.append(f"단계 {seq}: action {e.get('action')} ≠ {action}")
            if e.get("result") == "FAILED" and not e.get("failureCode"):
                p.append(f"단계 {seq} {action}: FAILED 인데 failureCode 없음")
            if e.get("result") != "SUCCEEDED" or action not in RESULT_EVENT:
                continue
            results = [x for x in body if x.get("type") == RESULT_EVENT[action]]
            if action == "CHANGE_BIT":
                if not results:
                    p.append("BIT_CHANGE_RESULT 없음")
                continue
            got = {x.get("boltId") for x in results}
            for bolt in steps[seq]["params"].get("boltIds", []):
                if bolt not in got:
                    p.append(f"단계 {seq} {action}: {bolt} 의 {RESULT_EVENT[action]} 없음")
        if fin.get("result") == "COMPLETED" and fin.get("failedStepSeq"):
            p.append("COMPLETED 인데 failedStepSeq 있음")
        return p


# ---- 원격 조작 (Docs/spec/teleop-protocol.md v0.7) ----
TELEOP_STATE_KEYS = {"sessionId", "lastSeq", "holding", "armed", "limited", "reached"}
LOCATE_KEYS = {"requestId", "ok", "reason", "point", "distance", "reachable", "unreachable", "goal"}
HEADER_KEYS = ("schemaVersion", "ts", "robotId")


def teleop_actions(robot_id: str, action_id: str, kind: str, session_id: str, ts: int) -> dict:
    """instantActions teleopStart·teleopEnd (규격 4.1, schemaVersion 1.1)"""
    return {
        "schemaVersion": "1.1",
        "ts": ts,
        "robotId": robot_id,
        "actions": [
            {"actionId": action_id, "actionType": kind, "params": {"sessionId": session_id}}
        ],
    }


def teleop_command(robot_id: str, session_id: str, seq: int, ts: int, joint: dict) -> dict:
    """teleop JOINT (규격 4.2). joint: 관절 → 속도 비율"""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "ts": ts,
        "robotId": robot_id,
        "sessionId": session_id,
        "seq": seq,
        "space": "JOINT",
        "joint": joint,
        "spindle": 0,
    }


def locate_request(robot_id: str, request_id: str, u: float, v: float, ts: int) -> dict:
    """teleop/locate (규격 4.6)"""
    return {
        "schemaVersion": SCHEMA_VERSION,
        "ts": ts,
        "robotId": robot_id,
        "requestId": request_id,
        "u": u,
        "v": v,
    }


def _header_problems(name: str, msg: dict, robot_id: str) -> list:
    p = [f"{name}: {k} 없음" for k in HEADER_KEYS if k not in msg]
    if msg.get("robotId") not in (None, robot_id):
        p.append(f"{name}: robotId {msg.get('robotId')}")
    if "ts" in msg and not isinstance(msg["ts"], int):
        p.append(f"{name}: ts 가 정수 ms 가 아님")
    return p


def check_teleop_state(state: dict, session_id: str) -> list:
    """원격 조작 중 state (규격 4.3)"""
    p = []
    if state.get("mode") != "TELEOP":
        p.append(f"state.mode {state.get('mode')} (TELEOP 이어야)")
    teleop = state.get("teleop")
    if not isinstance(teleop, dict):
        return [*p, "state.teleop 없음"]
    missing = TELEOP_STATE_KEYS - set(teleop)
    if missing:
        p.append(f"state.teleop 에 {sorted(missing)} 없음")
    if teleop.get("sessionId") != session_id:
        p.append(f"state.teleop.sessionId {teleop.get('sessionId')}")
    return p


def check_teleop_event(event: dict, etype: str, session_id: str, robot_id: str) -> list:
    """TELEOP_STARTED·TELEOP_ENDED (규격 4.4): orderId·workOrderId 는 null"""
    p = _header_problems(etype, event, robot_id)
    if "eventId" not in event:
        p.append(f"{etype}: eventId 없음")
    if event.get("sessionId") != session_id:
        p.append(f"{etype}: sessionId {event.get('sessionId')}")
    if event.get("orderId") is not None or event.get("workOrderId") is not None:
        p.append(f"{etype}: orderId·workOrderId 가 null 이 아님")
    if etype == "TELEOP_ENDED":
        if not event.get("reason"):
            p.append("TELEOP_ENDED: reason 없음")
        if not isinstance(event.get("durationMs"), int):
            p.append("TELEOP_ENDED: durationMs 가 정수가 아님")
    return p


def check_locate(answer: dict, request_id: str, robot_id: str) -> list:
    """telemetry/teleop/locate (규격 4.6)"""
    p = _header_problems("locate", answer, robot_id)
    missing = LOCATE_KEYS - set(answer)
    if missing:
        p.append(f"locate: {sorted(missing)} 없음")
    if answer.get("requestId") != request_id:
        p.append(f"locate: requestId {answer.get('requestId')}")
    for key in ("point", "goal"):
        value = answer.get(key)
        if value is not None and set(value) != {"x", "y", "z"}:
            p.append(f"locate: {key} 형식 {value}")
    if answer.get("ok") is False and answer.get("point") is not None:
        p.append("locate: ok false 인데 point 가 있음")
    return p


def check_aim(aim: dict, robot_id: str) -> list:
    """telemetry/teleop/aim (규격 4.7)"""
    p = _header_problems("aim", aim, robot_id)
    for key in ("width", "height", "axisU", "axisV"):
        if key not in aim:
            p.append(f"aim: {key} 없음")
    if len(aim.get("axisU", [])) != len(aim.get("axisV", [])):
        p.append("aim: axisU·axisV 길이가 다름")
    hit = aim.get("hit")
    if hit is not None and set(hit) != {"u", "v", "distance"}:
        p.append(f"aim: hit 형식 {hit}")
    return p


def check_joints(joints: dict, robot_id: str) -> list:
    """telemetry/joints (규격 4.5)"""
    p = _header_problems("joints", joints, robot_id)
    names, positions = joints.get("names"), joints.get("positions")
    if not isinstance(names, list) or not isinstance(positions, list):
        return [*p, "joints: names·positions 가 목록이 아님"]
    if len(names) != len(positions):
        p.append("joints: names·positions 길이가 다름")
    velocities = joints.get("velocities", [])
    if velocities and len(velocities) != len(names):
        p.append("joints: velocities 길이가 다름")
    return p


def judge(inspections: list, bolt_table: list) -> tuple[str, dict]:
    """점검 결과로 판정 (task-state.md 4장). (판정, 비트 → 정비할 볼트 목록)

    inspections: INSPECTION_RESULT 이벤트들, bolt_table: [(설비, 볼트, 비트), ...] 순서가 정비 순서
    """
    table = {b: bit for _, b, bit in bolt_table}
    expected = [b for _, b, _ in bolt_table]
    got = {e.get("boltId"): e.get("robotVerdict") for e in inspections}
    loose = [b for b in expected if got.get(b) == "LOOSE_SUSPECTED"]
    if (
        not got
        or any(b not in table for b in got)
        or any(b not in got for b in expected)
        or any(not table.get(b) for b in loose)
    ):
        return "UNDETERMINED", {}
    if loose:
        by_bit = {}
        for b in loose:
            by_bit.setdefault(table[b], []).append(b)
        return "LOOSE", by_bit
    if all(v == "OK" for v in got.values()):
        return "NO_ISSUE", {}
    return "UNDETERMINED", {}
