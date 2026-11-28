"""설비 통신 규격(equipment-protocol.md)의 값 목록과 메시지 만들기·읽기. MQTT·HTTP 없음."""

from __future__ import annotations

import json
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

SCHEMA_VERSION = "1.0"
KST = timezone(timedelta(hours=9))

# 2장 ID 규칙 (api.md 2.2)
EQUIPMENT_ID_RE = re.compile(r"^[a-z0-9_-]{1,50}$")

SOURCES = ("REAL", "MOCK", "SIM")  # 5.1

# 5.2 설비 모드와 받는 명령
MODES = ("DISABLED", "NO_HOME", "HOMING", "IDLE", "RUNNING", "PARKING", "FAULT", "UNKNOWN")
ACTIONS = ("ENABLE", "HOME", "RUN", "STOP", "PARK", "DISABLE", "CLEAR_FAULT")
ACCEPTED: dict[str, frozenset[str]] = {
    "DISABLED": frozenset({"ENABLE"}),
    "NO_HOME": frozenset({"HOME", "DISABLE"}),
    "HOMING": frozenset({"STOP", "DISABLE"}),
    "IDLE": frozenset({"RUN", "PARK", "HOME", "DISABLE"}),
    "RUNNING": frozenset({"STOP", "PARK", "RUN", "DISABLE"}),
    "PARKING": frozenset({"STOP", "PARK", "RUN", "DISABLE"}),
    "FAULT": frozenset({"CLEAR_FAULT"}),
    "UNKNOWN": frozenset(),
}
MOVING_MODES = frozenset({"HOMING", "RUNNING", "PARKING"})  # 4.2 1Hz 발행

# 5.3 거절·실패 이유
BAD_FORMAT = "BAD_FORMAT"
INVALID_STATE = "INVALID_STATE"
NO_BASELINE_SPEED = "NO_BASELINE_SPEED"
MCU_UNREACHABLE = "MCU_UNREACHABLE"
FAIL_FAULT = "FAULT"
FAIL_TIMEOUT = "TIMEOUT"
FAIL_SUPERSEDED = "SUPERSEDED"
FAIL_MCU_LINK_LOST = "MCU_LINK_LOST"


def now_ms() -> int:
    return int(time.time() * 1000)


def iso_kst(ts_ms: int) -> str:
    """UTC epoch ms → api.md 2.2 형식 (`2026-10-21T10:40:42.500+09:00`)."""
    return datetime.fromtimestamp(ts_ms / 1000, tz=KST).isoformat(timespec="milliseconds")


def new_event_id() -> str:
    return str(uuid.uuid4())


def topic(equipment_id: str, suffix: str) -> str:
    """3장 토픽. suffix: connection, state, event, cmd."""
    return f"mm/v1/equipment/{equipment_id}/{suffix}"


def _base(equipment_id: str, source: str, ts: int | None) -> dict:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "ts": now_ms() if ts is None else ts,
        "equipmentId": equipment_id,
        "source": source,
    }


def connection_msg(
    equipment_id: str,
    source: str,
    state: str,
    gateway_version: str | None = None,
    ts: int | None = None,
) -> dict:
    """4.1. `gatewayVersion`은 ONLINE일 때만 넣는다."""
    msg = _base(equipment_id, source, ts)
    msg["connectionState"] = state
    if state == "ONLINE":
        msg["gatewayVersion"] = gateway_version
    return msg


def event_msg(equipment_id: str, source: str, event_type: str, ts: int | None = None, **fields):
    """4.3 공통 필드 + 종류별 필드. eventId 는 새로 만든다."""
    msg = _base(equipment_id, source, ts)
    msg["eventId"] = new_event_id()
    msg["type"] = event_type
    msg.update(fields)
    return msg


def dumps(msg: dict) -> str:
    return json.dumps(msg, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- cmd (4.4)


@dataclass(frozen=True)
class Command:
    cmd_id: str
    work_order_id: str | None
    action: str
    shaft_rps: float | None
    ts: int


class CommandFormatError(ValueError):
    """형식이 틀린 명령. 결과는 CMD_REJECTED BAD_FORMAT (5.3)."""

    def __init__(self, detail: str, cmd_id=None, action=None, work_order_id=None):
        super().__init__(detail)
        self.detail = detail
        self.cmd_id = cmd_id if isinstance(cmd_id, str) else None
        self.action = action if action in ACTIONS else None
        self.work_order_id = work_order_id if isinstance(work_order_id, str) else None


def parse_cmd(payload: bytes | str, equipment_id: str) -> Command:
    """`cmd` 메시지를 읽는다. 틀리면 CommandFormatError (4.4, 5.3 BAD_FORMAT)."""
    try:
        msg = json.loads(payload)
    except (ValueError, UnicodeDecodeError) as e:
        raise CommandFormatError(f"JSON 이 아님: {e}") from None
    if not isinstance(msg, dict):
        raise CommandFormatError("JSON 객체가 아님")

    cmd_id = msg.get("cmdId")
    action = msg.get("action")
    wo = msg.get("workOrderId")

    def bad(detail):
        return CommandFormatError(detail, cmd_id, action, wo)

    if not isinstance(cmd_id, str) or not cmd_id:
        raise bad("cmdId 가 없음")
    if msg.get("equipmentId") != equipment_id:
        raise bad(f"equipmentId 가 토픽({equipment_id})과 다름: {msg.get('equipmentId')!r}")
    if action not in ACTIONS:
        raise bad(f"모르는 action: {action!r}")
    if wo is not None and not isinstance(wo, str):
        raise bad("workOrderId 는 문자열 또는 null")
    ts = msg.get("ts")
    if not isinstance(ts, int) or isinstance(ts, bool):
        raise bad("ts 는 정수 ms")

    rps = msg.get("shaftRps")
    if action == "RUN":
        if not isinstance(rps, (int, float)) or isinstance(rps, bool) or not rps > 0:
            raise bad("RUN 에는 양수 shaftRps 가 필요함")
        rps = float(rps)
    else:
        rps = None  # RUN 이 아니면 무시 (모르는 필드처럼)
    return Command(cmd_id=cmd_id, work_order_id=wo, action=action, shaft_rps=rps, ts=ts)
