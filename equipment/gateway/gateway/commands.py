"""서버 `cmd` 검사와 결과 이벤트 (equipment-protocol.md 4.4, 5.2, 5.3, 6장).

게이트웨이는 판단하지 않는다. 형식·모드·기준선 속도만 검사해 설비(Equipment.send)로 넘기고,
설비 상태(snapshot)를 보며 명령한 상태에 도달했는지만 본다.
시간 초과는 결과(CMD_FAILED TIMEOUT)를 알리기만 하고 설비를 멈추지 않는다.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass

from . import protocol as P
from .equipment import Equipment, Snapshot

log = logging.getLogger(__name__)

# 명령별 대기 시간 (s). **임시값** — HW 실측으로 정한다 (Q-2).
DEFAULT_TIMEOUTS_S = {
    "ENABLE": 3.0,
    "DISABLE": 3.0,
    "CLEAR_FAULT": 3.0,
    "HOME": 30.0,
    "RUN": 15.0,
    "STOP": 10.0,
    "PARK": 30.0,
}
RPS_TOLERANCE = 0.02  # 목표 속도와 2% 안이면 등속 도달


@dataclass
class Active:
    cmd: P.Command
    deadline_ms: int
    homed_seen: bool = False


def _stopped(s: Snapshot) -> bool:
    return not s.shaft_rps


def already_there(action: str, s: Snapshot, rps: float | None) -> bool:
    """이미 명령한 상태면 바로 CMD_DONE (5.3)."""
    m = s.mode
    if action == "ENABLE":
        return m in ("NO_HOME", "HOMING", "IDLE", "RUNNING", "PARKING")
    if action == "DISABLE":
        return m == "DISABLED"
    if action == "CLEAR_FAULT":
        return m == "DISABLED"
    if action == "STOP":
        return m in ("IDLE", "NO_HOME") and _stopped(s)
    if action == "PARK":
        return m == "IDLE" and s.parked and _stopped(s)
    if action == "RUN":
        return m == "RUNNING" and reached_speed(s, rps)
    return False  # HOME 은 다시 잡는다


def reached_speed(s: Snapshot, rps: float | None) -> bool:
    if rps is None or s.shaft_rps is None or s.target_rps is None:
        return False
    return abs(s.target_rps - rps) <= 1e-9 and abs(s.shaft_rps - rps) <= RPS_TOLERANCE * rps


def reached(active: Active, s: Snapshot) -> bool:
    a = active.cmd.action
    if a == "ENABLE":
        return s.mode in ("NO_HOME", "IDLE")
    if a == "HOME":
        return active.homed_seen and s.mode == "IDLE" and s.homed
    if a == "RUN":
        return s.mode == "RUNNING" and reached_speed(s, active.cmd.shaft_rps)
    if a == "STOP":
        return s.mode in ("IDLE", "NO_HOME") and _stopped(s)
    if a == "PARK":
        return s.mode == "IDLE" and s.parked and _stopped(s)
    if a in ("DISABLE", "CLEAR_FAULT"):
        return s.mode == "DISABLED"
    return False


class CommandHandler:
    def __init__(
        self,
        equipment_id: str,
        equipment: Equipment,
        store,
        emit: Callable[[dict], None],
        has_baseline_speed: Callable[[float], bool],
        timeouts_s: dict[str, float] | None = None,
    ):
        self.equipment_id = equipment_id
        self.eq = equipment
        self.store = store
        self.emit = emit
        self.has_baseline_speed = has_baseline_speed
        self.timeouts_s = {**DEFAULT_TIMEOUTS_S, **(timeouts_s or {})}
        self.active: Active | None = None
        self._restore()

    @property
    def last_cmd_id(self) -> str | None:
        return self.store.get_meta("last_cmd_id")

    def _restore(self) -> None:
        """재시작 전에 끝나지 않은 명령은 마지막 것만 이어서 본다."""
        rows = self.store.unfinished_commands()
        for i, (cmd_id, action, wo, rps, received) in enumerate(rows):
            cmd = P.Command(cmd_id, wo, action, rps, received)
            if i < len(rows) - 1:
                self._finish(cmd, "CMD_FAILED", P.FAIL_SUPERSEDED, rows[-1][0], self.eq.snapshot())
            else:
                deadline = received + int(self.timeouts_s[action] * 1000)
                self.active = Active(cmd, deadline)

    # ---------------------------------------------------------------- 받기

    def on_cmd(self, payload: bytes | str, now_ms: int) -> None:
        snap = self.eq.snapshot()
        try:
            cmd = P.parse_cmd(payload, self.equipment_id)
        except P.CommandFormatError as e:
            log.warning("cmd 형식 오류: %s", e.detail)
            if e.cmd_id is not None:
                self.store.set_meta("last_cmd_id", e.cmd_id)
                prev = self.store.command(e.cmd_id)
                if prev is not None:
                    self._replay(e.cmd_id, prev)
                    return
                self.store.add_command(e.cmd_id, e.action or "-", e.work_order_id, None, now_ms)
            ev = self._event(
                "CMD_REJECTED",
                cmdId=e.cmd_id,
                action=e.action,
                workOrderId=e.work_order_id,
                reason=P.BAD_FORMAT,
                detail=e.detail,
                mode=snap.mode,
            )
            if e.cmd_id is not None:
                self.store.finish_command(e.cmd_id, ev)
            self.emit(ev)
            return

        self.store.set_meta("last_cmd_id", cmd.cmd_id)
        prev = self.store.command(cmd.cmd_id)
        if prev is not None:
            self._replay(cmd.cmd_id, prev)
            return
        self.store.add_command(cmd.cmd_id, cmd.action, cmd.work_order_id, cmd.shaft_rps, now_ms)
        log.info("cmd %s %s %s", cmd.cmd_id, cmd.action, cmd.shaft_rps or "")

        reason = detail = None
        if snap.links.get("mcu") != "OK" or snap.mode == "UNKNOWN":
            reason, detail = P.MCU_UNREACHABLE, "NUCLEO 와 연결이 끊김"
        elif already_there(cmd.action, snap, cmd.shaft_rps):
            self._supersede(cmd, snap)
            self._finish(cmd, "CMD_DONE", None, None, snap)
            return
        elif cmd.action not in P.ACCEPTED.get(snap.mode, ()):
            reason, detail = P.INVALID_STATE, f"{snap.mode} 에서 {cmd.action} 를 받지 않음"
        elif cmd.action == "RUN" and not self.has_baseline_speed(cmd.shaft_rps):
            reason, detail = P.NO_BASELINE_SPEED, f"{cmd.shaft_rps:g} rps 기준선이 없음"
        if reason is not None:
            self._finish(cmd, "CMD_REJECTED", reason, detail, snap)
            return

        self._supersede(cmd, snap)
        self.eq.send(cmd.action, cmd.shaft_rps)
        self.active = Active(cmd, now_ms + int(self.timeouts_s[cmd.action] * 1000))

    def _replay(self, cmd_id: str, prev: tuple) -> None:
        """같은 cmdId: 다시 실행하지 않는다. 결과가 있으면 같은 eventId 로 다시 보낸다 (6장)."""
        result = prev[4]
        if result is None:
            log.info("cmd %s 진행 중 - 다시 실행하지 않음", cmd_id)
            return
        log.info("cmd %s 이미 처리함 - 결과를 다시 보냄", cmd_id)
        self.emit(json.loads(result))

    def _supersede(self, new: P.Command, snap: Snapshot) -> None:
        if self.active is not None:
            old = self.active.cmd
            self.active = None
            self._finish(old, "CMD_FAILED", P.FAIL_SUPERSEDED, new.cmd_id, snap)

    # ---------------------------------------------------------------- 지켜보기

    def note_homed(self) -> None:
        if self.active is not None and self.active.cmd.action == "HOME":
            self.active.homed_seen = True

    def tick(self, now_ms: int) -> None:
        if self.active is None:
            return
        snap = self.eq.snapshot()
        act = self.active
        if act.cmd.action != "CLEAR_FAULT" and snap.mode == "FAULT":
            code = (snap.fault or {}).get("code")
            self._done(act, "CMD_FAILED", P.FAIL_FAULT, code, snap)
        elif snap.links.get("mcu") != "OK":
            self._done(act, "CMD_FAILED", P.FAIL_MCU_LINK_LOST, None, snap)
        elif reached(act, snap):
            self._done(act, "CMD_DONE", None, None, snap)
        elif now_ms >= act.deadline_ms:
            limit = self.timeouts_s[act.cmd.action]
            self._done(act, "CMD_FAILED", P.FAIL_TIMEOUT, f"{limit:g} s 안에 도달하지 못함", snap)

    def _done(self, act, kind, reason, detail, snap) -> None:
        self.active = None
        self._finish(act.cmd, kind, reason, detail, snap)

    # ---------------------------------------------------------------- 결과

    def _event(self, kind: str, **fields) -> dict:
        return P.event_msg(self.equipment_id, self.eq.source, kind, **fields)

    def _finish(self, cmd: P.Command, kind, reason, detail, snap: Snapshot) -> None:
        fields = {"cmdId": cmd.cmd_id, "action": cmd.action, "workOrderId": cmd.work_order_id}
        if kind != "CMD_DONE":
            fields.update(reason=reason, detail=detail)
        fields["mode"] = snap.mode
        ev = self._event(kind, **fields)
        self.store.finish_command(cmd.cmd_id, ev)
        log.info("%s %s %s", kind, cmd.cmd_id, reason or "")
        self.emit(ev)
