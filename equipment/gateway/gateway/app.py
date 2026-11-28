"""게이트웨이 본체: 설비 ↔ 분석 ↔ HTTP·MQTT 를 잇는 메인 루프.

스레드: 메인 루프(설비 poll, 명령 처리, 분석, state 발행), paho 네트워크 스레드(cmd 수신 →
대기열), 업로더 스레드(HTTP). 명령은 메인 루프에서만 처리한다.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from dataclasses import asdict

from . import __version__
from . import protocol as P
from .analysis import Segment, Segmenter, segment_features
from .baseline import Baseline, Judge, change_ratio_ab, score
from .commands import CommandHandler
from .equipment import DataLoss, Equipment, FaultLatched, Homed, LinkChanged, VibrationBlock
from .uploader import ANOMALY_PATH, vibration_path

log = logging.getLogger(__name__)

STATE_PERIOD_MS = 1000  # 움직이는 동안 1Hz (4.2)
DATA_LOSS_MIN_INTERVAL_MS = 10_000  # 4.3 VIBRATION_DATA_LOSS 최대 10초에 1번
LINK_KEY = {"MCU": "mcu", "SA": "sA", "SB": "sB"}
SENSOR_LINK = {"S_A": "sA", "S_B": "sB"}


# 움직이는 동안 계속 변하는 값. 이것만 바뀐 것은 "변화"로 보지 않고 1Hz 주기로 보낸다 (4.2).
CONTINUOUS = ("ts", "position", "shaftRps")


def _discrete(msg: dict) -> dict:
    return {k: v for k, v in msg.items() if k not in CONTINUOUS}


class Gateway:
    def __init__(
        self,
        equipment_id: str,
        equipment: Equipment,
        store,
        uploader,
        link=None,
        baseline: Baseline | None = None,
        steps_per_rev: int = 3200,
        timeouts_s: dict[str, float] | None = None,
        clock=P.now_ms,
    ):
        self.equipment_id = equipment_id
        self.eq = equipment
        self.store = store
        self.uploader = uploader
        self.uploader.on_drop = self._on_upload_dropped
        self.link = link
        self.baseline = baseline
        self.clock = clock
        self.judge = Judge(baseline.threshold if baseline else 3.0)
        self.segmenter = Segmenter(steps_per_rev)
        self.cmds = CommandHandler(
            equipment_id,
            equipment,
            store,
            self._emit_event,
            lambda rps: bool(baseline and baseline.has_speed(rps)),
            timeouts_s,
        )
        self._cmd_inbox: queue.Queue[bytes] = queue.Queue()
        self._last_state: dict | None = None
        self._last_state_ms = 0
        self._force_state = threading.Event()
        self._pub_lock = threading.RLock()
        self._inflight: dict[int, int] = {}  # mid → event_outbox id
        self._loss = DataLoss()
        self._loss_since: int | None = None
        self._loss_sent_ms = 0
        self._stop = threading.Event()
        if link is not None:
            link.on_cmd = self._cmd_inbox.put
            link.on_online = self._on_online
            link.on_published = self._on_published

    # ---------------------------------------------------------------- 실행

    def run(self, period_s: float = 0.02) -> None:
        self.eq.start()
        self.uploader.start()
        if self.link is not None:
            self.link.start()
        log.info(
            "게이트웨이 %s 시작 (%s, source=%s)", __version__, self.equipment_id, self.eq.source
        )
        try:
            while not self._stop.is_set():
                self.tick()
                time.sleep(period_s)
        finally:
            if self.link is not None:
                self.link.stop()
            self.uploader.stop()
            self.eq.stop()

    def stop(self) -> None:
        self._stop.set()

    def tick(self) -> None:
        now = self.clock()
        while True:
            try:
                payload = self._cmd_inbox.get_nowait()
            except queue.Empty:
                break
            self.cmds.on_cmd(payload, now)
        for u in self.eq.poll(now):
            self._handle_update(u, now)
        self.cmds.tick(now)
        for group in self.segmenter.ready(now):
            self._analyze(group)
        self._flush_data_loss(now)
        self._publish_state(now)
        self._flush_events()

    # ---------------------------------------------------------------- 설비 소식

    def _handle_update(self, u, now: int) -> None:
        if isinstance(u, VibrationBlock):
            self.segmenter.feed(u)
        elif isinstance(u, Homed):
            self.cmds.note_homed()
            self._emit_event(
                self._event(
                    "HOMED",
                    homeErrorSteps=u.home_error_steps,
                    homeError=u.home_error,
                    microstep=u.microstep,
                )
            )
        elif isinstance(u, FaultLatched):
            self._emit_event(
                self._event("EQUIPMENT_FAULT", fault={"code": u.code, "detail": u.detail})
            )
        elif isinstance(u, LinkChanged):
            self._emit_event(
                self._event("LINK_CHANGED", link={"target": u.target, "status": u.status})
            )
            if u.status != "OK":
                for sensor, key in SENSOR_LINK.items():
                    if u.target in ("MCU", key.upper()):
                        self.segmenter.sensor_lost(sensor, now)
        elif isinstance(u, DataLoss):
            if self._loss_since is None:
                self._loss_since = now
            self._loss.crc_errors += u.crc_errors
            for name in ("fifo_overruns", "lost_blocks"):
                acc = getattr(self._loss, name)
                for k, v in getattr(u, name).items():
                    acc[k] = acc.get(k, 0) + v

    def _flush_data_loss(self, now: int) -> None:
        if self._loss_since is None or now - self._loss_sent_ms < DATA_LOSS_MIN_INTERVAL_MS:
            return
        sensors = {}
        for key in ("sA", "sB"):
            fo = self._loss.fifo_overruns.get(key, 0)
            lb = self._loss.lost_blocks.get(key, 0)
            if fo or lb:
                sensors[key] = {"fifoOverruns": fo, "lostBlocks": lb}
        self._emit_event(
            self._event(
                "VIBRATION_DATA_LOSS",
                loss={
                    "sinceTs": self._loss_since,
                    "crcErrors": self._loss.crc_errors,
                    "sensors": sensors,
                },
            )
        )
        self._loss, self._loss_since, self._loss_sent_ms = DataLoss(), None, now

    # ---------------------------------------------------------------- 진동 → HTTP

    def _analyze(self, group: list[Segment]) -> None:
        samples, results = [], {}
        for seg in group:
            feats = segment_features(seg)
            entry = (
                self.baseline.find(seg.sensor, seg.shaft_rps, seg.direction)
                if self.baseline
                else None
            )
            sc, rel = score(entry, feats) if entry else (None, None)
            results[seg.sensor] = (seg, feats, entry, sc, rel)
        ratio = None
        if "S_A" in results and "S_B" in results:
            ratio = change_ratio_ab(results["S_A"][4], results["S_B"][4])

        verdicts = []
        for sensor, (seg, feats, entry, sc, rel) in results.items():
            v = self.judge.judge(sensor, sc)
            verdicts.append(v)
            feats.update(
                anomaly_score=None if sc is None else round(sc, 4),
                rel_change=None if rel is None else round(rel, 4),
                change_ratio_ab=None if ratio is None else round(ratio, 4),
                threshold=self.judge.threshold if entry else None,
                baseline_id=entry.baseline_id if entry else None,
                calibration_id=(self.baseline.calibration.get(sensor) if self.baseline else None),
            )
            quality = feats.pop("quality")
            feats["quality"] = quality
            samples.append(
                {
                    "sensor_id": sensor,
                    "measured_at": P.iso_kst(seg.t_end_ms),
                    "source": self.eq.source,
                    "level": v.level,
                    "operating": {"shaft_rps": round(seg.shaft_rps, 3), "direction": seg.direction},
                    "features": feats,
                }
            )
            log.info(
                "진동 %s %s %.2frps %s 점수=%s 단계=%s",
                sensor,
                P.iso_kst(seg.t_end_ms),
                seg.shaft_rps,
                seg.direction,
                None if sc is None else f"{sc:.2f}",
                v.level,
            )
        self.uploader.enqueue(vibration_path(self.equipment_id), {"samples": samples})

        if self.judge.update_state(verdicts):
            worst = max((v for v in verdicts if v.score is not None), key=lambda v: v.score)
            seg, feats, entry, sc, rel = results[worst.sensor]
            body = {
                "external_id": P.new_event_id(),
                "equipment_id": self.equipment_id,
                "detected_at": P.iso_kst(seg.t_end_ms),
                "level": "CRITICAL",
                "source": self.eq.source,
                "detail": {
                    "anomaly_score": round(worst.score, 4),
                    "threshold": self.judge.threshold,
                    "consecutive": worst.consecutive,
                    "dominant_sensor": worst.sensor,
                    "change_ratio_ab": None if ratio is None else round(ratio, 4),
                    "baseline_id": entry.baseline_id if entry else None,
                    "operating": {"shaft_rps": round(seg.shaft_rps, 3), "direction": seg.direction},
                },
            }
            log.warning(
                "이상 판정 → 7.1 %s (%s 점수 %.2f)", body["external_id"], worst.sensor, worst.score
            )
            self.uploader.enqueue(ANOMALY_PATH, body)

    def _on_upload_dropped(self, path: str, status: int) -> None:
        # 7.1 이 서버에 닿지 못하고 버려졌으면(미등록 설비, 장치 키 오류 등) 이상 상태를 푼다.
        # 그대로 두면 설정을 고친 뒤에도 진동이 정상으로 돌아올 때까지 7.1 을 다시 보내지 않는다
        if path == ANOMALY_PATH:
            log.warning("7.1 이 %s 로 버려짐 - 이상이 계속되면 다음 구간에서 다시 보낸다", status)
            self.judge.rearm()

    # ---------------------------------------------------------------- MQTT state·event

    def state_msg(self, ts: int | None = None) -> dict:
        s = self.eq.snapshot()
        d = asdict(s)
        msg = P.connection_msg(self.equipment_id, self.eq.source, "x", ts=ts)
        del msg["connectionState"]
        msg.update(
            mode=d["mode"],
            homed=d["homed"],
            position=d["position"],
            shaftRps=d["shaft_rps"],
            direction=d["direction"],
            targetRps=d["target_rps"],
            parked=d["parked"],
            lastCmdId=self.cmds.last_cmd_id,
            fault=d["fault"],
            links=d["links"],
            firmwareVersion=d["firmware_version"],
        )
        return msg

    def _publish_state(self, now: int) -> None:
        msg = self.state_msg(now)
        last = self._last_state
        changed = last is None or _discrete(msg) != _discrete(last)
        periodic = msg["mode"] in P.MOVING_MODES and now - self._last_state_ms >= STATE_PERIOD_MS
        forced = self._force_state.is_set()
        if not (changed or periodic or forced):
            return
        if self.link is None or not self.link.connected.is_set():
            self._last_state = msg  # 다시 접속하면 그때 보낸다
            return
        self._force_state.clear()
        self.link.publish("state", msg, retain=True)
        self._last_state, self._last_state_ms = msg, now

    def _event(self, kind: str, **fields) -> dict:
        return P.event_msg(self.equipment_id, self.eq.source, kind, ts=self.clock(), **fields)

    def _emit_event(self, msg: dict) -> None:
        log.info("event %s %s", msg["type"], msg.get("cmdId") or "")
        self.store.push_event(msg)

    def _on_online(self) -> None:
        """다시 접속: state 를 다시 보내고, 대기열의 event 를 처음부터 다시 보낸다 (6장)."""
        with self._pub_lock:
            self._inflight.clear()
        self._force_state.set()

    def _on_published(self, mid: int) -> None:
        with self._pub_lock:
            row = self._inflight.pop(mid, None)
            if row is not None:
                self.store.drop_event(row)

    def _flush_events(self) -> None:
        if self.link is None or not self.link.connected.is_set():
            return
        with self._pub_lock:
            sent = set(self._inflight.values())
            for row_id, payload in self.store.pending_events():
                if row_id in sent:
                    continue
                info = self.link.publish("event", json.loads(payload))
                if info.rc != 0:
                    break
                self._inflight[info.mid] = row_id
