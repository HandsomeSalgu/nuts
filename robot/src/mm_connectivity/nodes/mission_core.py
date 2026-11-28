"""로봇–서버 통신 규격(Docs/spec/robot-server-protocol.md)의 로봇 쪽 지시 처리 코어.

ROS·MQTT 를 모르는 순수 파이썬이다. MQTT 수신·발행은 mission_link.py, 단계 실행은
부르는 쪽이 끼운다: 시뮬 robot_isaac/sim_mission.py (Isaac 팔 동작),
실물 mqtt_bridge.py (지금은 stub, mission_stub.py).
설계의 mission_executor(행동 트리) 자리를 MVP 용으로 아주 단순하게 대신한다.

- 지시(order)를 검사해 수락하거나 거절한다 (`state` 의 `orderState`·`rejectedOrder`, 규격 4.2·5.4)
- 단계를 순서대로 실행하고 `STEP_STARTED`·`STEP_FINISHED`·결과 이벤트·`ORDER_FINISHED` 를 낸다 (4.3)
- `eventCount` 는 그 지시에서 낸 이벤트 수(`ORDER_FINISHED` 제외)다

규격과 다르게 단순화한 것 (MVP, README 참고):
- 단계 실패 뒤 모드를 `FAULT` 가 아니라 `IDLE` 로 둔다. `FAULT` 에서 돌아오는 방법(D-16)이 아직 없다
- 즉시 명령(`instantActions`)은 `FAILED`(`NOT_SUPPORTED`)로 답한다. 일시정지·취소는 움직임을
  멈추는 동작이라 사람이 정한다 (CLAUDE.md). 원격 조작 `teleopStart`·`teleopEnd` 만 teleop 에 넘긴다
  (실물 mqtt_bridge 가 teleop_core.TeleopCore 를 붙인다. 시뮬은 붙이지 않아 NOT_SUPPORTED)
- 이벤트를 로컬 대기열(SQLite)에 쌓지 않는다. 끊긴 동안의 이벤트는 잃는다
"""

import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

SCHEMA_VERSION = "1.0"
ORDER_TYPES = {"INSPECTION", "MAINTENANCE", "RETURN"}
ACTIONS = {"CHANGE_BIT", "NAVIGATE", "DOCK", "CHECK_BOLT", "FASTEN", "UNDOCK"}
LIVE_ORDER_STATES = {"ACCEPTED", "RUNNING", "PAUSED"}
DEFAULT_BITS = ("HEX3", "SKT7", "PH2")  # 규격 5.6. 원본은 HW 비트 표 파일


def now_ms() -> int:
    return int(time.time() * 1000)


@dataclass
class StepOutcome:
    """단계 하나의 결과. 결과 이벤트(FASTEN_RESULT 등)는 실행 중에 emit 으로 따로 낸다."""

    ok: bool
    failure_code: str | None = None
    detail: str = ""
    retries: int = 0


# handler(step, order, emit) -> StepOutcome. emit(type, fields) 는 결과 이벤트를 낸다
Emit = Callable[[str, dict], None]
Handler = Callable[[dict, dict, Emit], StepOutcome]


@dataclass
class OrderRun:
    order: dict
    event_count: int = 0
    failed_seq: int | None = None
    failure_code: str | None = None


@dataclass
class RobotState:
    mode: str = "IDLE"
    order_id: str | None = None
    order_state: str | None = None
    rejected: dict | None = None
    step_seq: int | None = None
    step_action: str | None = None
    bit_id: str | None = None
    errors: list = field(default_factory=list)
    action_states: list = field(default_factory=list)


def validate_order(msg: dict, robot_id: str, known_bits) -> str | None:
    """거절 이유(규격 5.4) 또는 None. 모드·BUSY 는 부르는 쪽이 본다."""
    if not isinstance(msg, dict):
        return "INVALID_ORDER"
    if msg.get("robotId") != robot_id or not isinstance(msg.get("orderId"), str):
        return "INVALID_ORDER"
    if msg.get("orderType") not in ORDER_TYPES:
        return "INVALID_ORDER"
    steps = msg.get("steps")
    if not isinstance(steps, list) or not steps:
        return "INVALID_ORDER"
    for i, step in enumerate(steps, start=1):
        if not isinstance(step, dict) or step.get("seq") != i:
            return "INVALID_ORDER"
        if step.get("action") not in ACTIONS or not isinstance(step.get("params", {}), dict):
            return "INVALID_ORDER"
    bits = [msg.get("bitId")] + [
        s.get("params", {}).get("bitId") for s in steps if s["action"] in ("CHANGE_BIT", "FASTEN")
    ]
    if any(b is not None and b not in known_bits for b in bits):
        return "UNKNOWN_BIT"
    return None


class MissionCore:
    """지시 수락·거절과 단계 실행. publish(topic_suffix, payload, retain) 로 내보낸다.

    topic_suffix 는 `state`, `event`, `connection` 이다 (토픽 `mm/v1/{robotId}/<suffix>`).
    on_order·on_instant_actions 는 MQTT 수신 스레드에서, run 은 실행 스레드에서 부른다.
    """

    def __init__(
        self,
        robot_id: str,
        publish: Callable[[str, dict, bool], None],
        handlers: dict[str, Handler],
        known_bits=DEFAULT_BITS,
        initial_bit: str | None = None,
        pose: Callable[[], dict | None] = lambda: None,
        clock: Callable[[], int] = now_ms,
    ):
        self.robot_id = robot_id
        self.publish = publish
        self.handlers = handlers
        self.known_bits = set(known_bits)
        self.pose = pose
        self.clock = clock
        self.state = RobotState(bit_id=initial_bit)
        self.seen_orders: set[str] = set()
        self.lock = threading.RLock()
        # 원격 조작 (teleop_core.TeleopCore, 원격 조작 규격 v0.7).
        # 없으면(시뮬) 원격 조작 명령은 NOT_SUPPORTED
        self.teleop = None

    # ---- 메시지 ----
    def header(self) -> dict:
        """메시지 머리 필드 (규격 2장): schemaVersion, ts (정수 ms), robotId."""
        return {"schemaVersion": SCHEMA_VERSION, "ts": self.clock(), "robotId": self.robot_id}

    _header = header

    def state_msg(self) -> dict:
        with self.lock:
            s = self.state
            return {
                **self._header(),
                "mode": s.mode,
                "orderId": s.order_id,
                "orderState": s.order_state,
                "rejectedOrder": s.rejected,
                "stepSeq": s.step_seq,
                "stepAction": s.step_action,
                "pose": self.pose(),
                "bitId": s.bit_id,
                "battery": [],
                "errors": list(s.errors),
                "actionStates": list(s.action_states),
                "teleop": self.teleop.state_field() if self.teleop else None,
            }

    def connection_msg(self, connection_state: str) -> dict:
        return {**self._header(), "connectionState": connection_state}

    def publish_state(self) -> None:
        self.publish("state", self.state_msg(), True)

    def _event(self, run: OrderRun, etype: str, fields: dict) -> None:
        order = run.order
        msg = {
            **self._header(),
            "eventId": str(uuid.uuid4()),
            "type": etype,
            "orderId": order["orderId"],
            "workOrderId": order.get("workOrderId"),
            **fields,
        }
        if etype != "ORDER_FINISHED":
            run.event_count += 1
        self.publish("event", msg, False)

    def free_event(self, etype: str, fields: dict) -> None:
        """지시와 상관없는 이벤트 (TELEOP_STARTED·TELEOP_ENDED 등, orderId·workOrderId 는 null)."""
        msg = {
            **self._header(),
            "eventId": str(uuid.uuid4()),
            "type": etype,
            "orderId": None,
            "workOrderId": None,
            **fields,
        }
        self.publish("event", msg, False)

    def set_action_state(self, action_id, action_type, status: str, reason) -> None:
        """즉시 명령 처리 상태 (규격 4.5 actionStates, 최근 10개).

        status: RUNNING·FINISHED·FAILED.
        """
        with self.lock:
            self.state.action_states = [
                s for s in self.state.action_states if s["actionId"] != action_id
            ][-9:] + [
                {
                    "actionId": action_id,
                    "actionType": action_type,
                    "status": status,
                    "reason": reason,
                }
            ]

    # ---- 수신 ----
    def on_order(self, msg: dict) -> OrderRun | None:
        """수락하면 실행할 OrderRun, 거절·중복이면 None. 결과는 state 로 바로 알린다."""
        with self.lock:
            order_id = msg.get("orderId") if isinstance(msg, dict) else None
            if order_id in self.seen_orders:
                return None  # QoS 1 중복 전달 (규격 4.4)
            if isinstance(order_id, str):
                self.seen_orders.add(order_id)
            reason = validate_order(msg, self.robot_id, self.known_bits)
            if reason is None and self.state.order_state in LIVE_ORDER_STATES:
                reason = "BUSY"
            if reason is None and self.state.mode != "IDLE":
                reason = "MODE"
            if reason is None and self.teleop is not None and self.teleop.busy():
                reason = "MODE"  # 원격 조작 시작 중 (토크를 켜는 동안 모드는 아직 IDLE)
            if reason:
                self.state.rejected = {"orderId": order_id, "reason": reason}
            else:
                self.state.order_id = order_id
                self.state.order_state = "ACCEPTED"
                self.state.mode = "AUTO"
        self.publish_state()  # 수락·거절은 상태 변화라 1 Hz 를 기다리지 않는다 (규격 6.1)
        return None if reason else OrderRun(order=msg)

    def on_instant_actions(self, msg: dict) -> None:
        actions = msg.get("actions") if isinstance(msg, dict) else None
        if not isinstance(actions, list):
            return
        after = []  # 잠금 밖에서 부를 일 (원격 조작 서비스 부르기)
        with self.lock:
            for a in actions:
                if not isinstance(a, dict):
                    continue
                status, reason, then = "FAILED", "NOT_SUPPORTED", None
                if self.teleop is not None and self.teleop.handles(a.get("actionType")):
                    status, reason, then = self.teleop.on_action(a)
                self.set_action_state(a.get("actionId"), a.get("actionType"), status, reason)
                if then is not None:
                    after.append(then)
        self.publish_state()
        for then in after:
            then()

    # ---- 실행 ----
    def run(self, run: OrderRun) -> str:
        """단계를 순서대로 실행하고 ORDER_FINISHED 결과(COMPLETED·FAILED)를 돌려준다."""
        order = run.order
        with self.lock:
            self.state.order_state = "RUNNING"
        self.publish_state()

        def emit(etype: str, fields: dict) -> None:
            if etype == "BIT_CHANGE_RESULT" and fields.get("result") == "OK":
                with self.lock:
                    self.state.bit_id = fields.get("bitId")
            self._event(run, etype, fields)

        for step in order["steps"]:
            seq, action = step["seq"], step["action"]
            with self.lock:
                self.state.step_seq, self.state.step_action = seq, action
            self.publish_state()
            started = self.clock()
            self._event(
                run, "STEP_STARTED", {"stepSeq": seq, "action": action, "startedAt": started}
            )
            try:
                out = self.handlers[action](step, order, emit)
            except Exception as exc:  # 처리 못 한 오류도 실패 보고로 남긴다
                out = StepOutcome(False, "INTERNAL_ERROR", f"{type(exc).__name__}: {exc}"[:500])
            if not out.ok and not out.failure_code:
                out.failure_code = "INTERNAL_ERROR"  # 실패면 코드를 반드시 넣는다 (규격 4.3)
            with self.lock:
                bit = self.state.bit_id
            self._event(
                run,
                "STEP_FINISHED",
                {
                    "stepSeq": seq,
                    "action": action,
                    "result": "SUCCEEDED" if out.ok else "FAILED",
                    "retries": out.retries,
                    "failureCode": None if out.ok else out.failure_code,
                    "detail": out.detail,
                    "startedAt": started,
                    "finishedAt": self.clock(),
                    "bitId": bit,
                },
            )
            if not out.ok:
                run.failed_seq, run.failure_code = seq, out.failure_code
                break

        result = "FAILED" if run.failed_seq else "COMPLETED"
        self._event(
            run,
            "ORDER_FINISHED",
            {
                "result": result,
                "failedStepSeq": run.failed_seq,
                "failureCode": run.failure_code,
                "eventCount": run.event_count,
            },
        )
        with self.lock:
            self.state.order_state = result
            self.state.step_seq = self.state.step_action = None
            self.state.mode = "IDLE"  # 규격은 실패 시 FAULT. MVP 단순화 (모듈 설명)
        self.publish_state()
        return result
