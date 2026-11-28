"""가짜 설비 (software-architecture.md 10장 `tools/mock_equipment`). `source = MOCK`.

실제 설비 없이 게이트웨이를 끝까지 돌려 보려고 만든 시뮬레이터다. 하드웨어를 움직이지 않는다.

- 모형 설비(NEMA17 + 리드 스크류 + 이송 블록)를 단순한 운동으로 흉내 낸다:
  가속 → 등속 → 감속 → 반대 방향.
- 진동은 합성한다: 차수 성분(0.5X~3X), 모터 50X 와 회전 주기 변조, 잡음, 중력(z).
- `inject_loose()`로 모터 브래킷 풀림(S_A 1X·2X·0.5X 증가, 충격)을, `inject_fault()`로 고장을,
  `set_mcu_link()`로 NUCLEO 연결 끊김을 흉내 낸다.

값은 vibration-measurement.md 0장의 출발값(ODR 1600Hz, 리드 8mm)을 따른다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .equipment import DataLoss, FaultLatched, Homed, LinkChanged, Snapshot, Update, VibrationBlock

G = 9.80665
FS = 1600.0  # Hz, ADXL345 ODR
STEP_S = 0.01  # 운동 계산 간격 (16샘플 = FIFO 워터마크)
STEPS_PER_BLOCK = 10  # 블록 하나 = 0.1 s = 160샘플
MAX_CATCH_UP_S = 2.0


@dataclass
class MockParams:
    lead_m: float = 0.008  # 리드
    stroke_min_m: float = 0.010
    stroke_max_m: float = 0.160
    park_m: float = 0.010
    start_position_m: float = 0.050  # 켜질 때 실제 위치 (원점은 모름)
    accel_rps2: float = 4.0
    home_rps: float = 2.0
    park_rps: float = 2.0
    steps_per_rev: int = 3200  # 200 스텝 × 마이크로스텝 16
    microstep: int = 16
    firmware_version: str = "mock_equipment 0.1.0"
    seed: int = 1


class MockEquipment:
    source = "MOCK"

    def __init__(self, params: MockParams | None = None):
        self.p = params or MockParams()
        self.rng = np.random.default_rng(self.p.seed)
        self._t_ms: int | None = None
        self._mode = "DISABLED"
        self._homed = False
        self._pos_revs = self.p.start_position_m / self.p.lead_m  # 실제 위치 (회전 수)
        self._v = 0.0  # 회전/초, 부호가 방향
        self._goal: str | None = None  # RUN·STOP·HOME·PARK
        self._target = None  # RUN 목표 rps
        self._run_dir = 1
        self._parked = False
        self._fault: dict | None = None
        self._mcu_ok = True
        self._theta = 0.0  # 축 회전각 (rad)
        self._steps_f = 0.0  # 출력한 스텝 수 (누적)
        self._steps_prev = 0.0
        self._homed_once = False
        self._loose = 0.0
        self._pending: list[Update] = []
        self._block: dict[str, list[np.ndarray]] = {"S_A": [], "S_B": []}
        self._block_motions: list[str] = []
        self._block_dir: str | None = None
        self._block_t0: int | None = None
        self._block_steps0 = 0

    # ------------------------------------------------------------- 인터페이스

    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def snapshot(self) -> Snapshot:
        if not self._mcu_ok:
            return Snapshot(
                mode="UNKNOWN",
                links={"mcu": "LOST", "sA": "UNKNOWN", "sB": "UNKNOWN"},
                firmware_version=self.p.firmware_version,
            )
        moving = abs(self._v) > 1e-9
        return Snapshot(
            mode=self._mode,
            homed=self._homed,
            position=round(self._pos_revs * self.p.lead_m, 5) if self._homed else None,
            shaft_rps=round(abs(self._v), 4),
            direction=("+" if self._v > 0 else "-") if moving else None,
            target_rps=self._target if self._goal == "RUN" else None,
            parked=self._parked,
            fault=self._fault,
            links={"mcu": "OK", "sA": "OK", "sB": "OK"},
            firmware_version=self.p.firmware_version,
        )

    def send(self, action: str, shaft_rps: float | None) -> None:
        if not self._mcu_ok:
            return  # 끊긴 동안은 닿지 않는다
        m = self._mode
        if action == "ENABLE" and m == "DISABLED":
            self._mode, self._homed = "NO_HOME", False
        elif action == "DISABLE":
            self._mode, self._goal, self._target, self._v = "DISABLED", None, None, 0.0
            self._homed = self._parked = False
        elif action == "CLEAR_FAULT" and m == "FAULT":
            self._mode, self._fault = "DISABLED", None
        elif action == "HOME" and m in ("NO_HOME", "IDLE"):
            self._mode, self._goal, self._parked = "HOMING", "HOME", False
        elif action == "RUN" and m in ("IDLE", "RUNNING", "PARKING"):
            self._mode, self._goal, self._target, self._parked = "RUNNING", "RUN", shaft_rps, False
            if abs(self._v) < 1e-9:
                self._run_dir = 1 if self._pos_revs < self._mid_revs() else -1
        elif action == "STOP" and m in ("HOMING", "RUNNING", "PARKING"):
            self._goal, self._target = "STOP", None
        elif action == "PARK" and m in ("IDLE", "RUNNING", "PARKING"):
            self._mode, self._goal, self._target, self._parked = "PARKING", "PARK", None, False

    def poll(self, now_ms: int) -> list[Update]:
        if self._t_ms is None:
            self._t_ms = now_ms
        if now_ms - self._t_ms > MAX_CATCH_UP_S * 1000:
            self._t_ms = now_ms - int(MAX_CATCH_UP_S * 1000)
        while now_ms - self._t_ms >= STEP_S * 1000:
            self._step()
        out, self._pending = self._pending, []
        return out

    # ------------------------------------------------------------- 흉내용 조작

    def inject_loose(self, level: float) -> None:
        """모터 브래킷 풀림 정도. 0 = 정상, 1 = 볼트 하나 풀림."""
        self._loose = max(0.0, level)

    def inject_fault(self, code: str, detail: str | None = None) -> None:
        self._mode, self._goal, self._target, self._v = "FAULT", None, None, 0.0
        self._homed = self._parked = False
        self._fault = {"code": code, "ts": self._t_ms, "detail": detail}
        self._pending.append(FaultLatched(code, detail))

    def set_mcu_link(self, ok: bool) -> None:
        if ok != self._mcu_ok:
            self._mcu_ok = ok
            self._pending.append(LinkChanged("MCU", "OK" if ok else "LOST"))

    def inject_data_loss(self, crc_errors=0, sensor="sA", fifo_overruns=0, lost_blocks=0):
        self._pending.append(DataLoss(crc_errors, {sensor: fifo_overruns}, {sensor: lost_blocks}))

    # ------------------------------------------------------------- 운동

    def _mid_revs(self) -> float:
        return (self.p.stroke_min_m + self.p.stroke_max_m) / 2 / self.p.lead_m

    def _toward(self, goal_revs: float, speed: float) -> tuple[float, bool]:
        """goal 로 가는 속도. (새 속도, 도착)"""
        a, dt = self.p.accel_rps2, STEP_S
        d = goal_revs - self._pos_revs
        sign = 1.0 if d >= 0 else -1.0
        if abs(d) < 1e-6 and abs(self._v) <= a * dt:
            return 0.0, True
        stop_dist = self._v * self._v / (2 * a)
        if self._v * sign > 0 and abs(d) <= stop_dist + abs(self._v) * dt:
            v = self._v - sign * a * dt  # 감속
            if v * sign <= 0:
                return 0.0, True
            return v, False
        v = self._v + sign * a * dt
        return max(-speed, min(speed, v)), False

    def _step(self) -> None:
        dt, a = STEP_S, self.p.accel_rps2
        v0 = self._v
        lead = self.p.lead_m
        if self._mode in ("DISABLED", "FAULT", "NO_HOME", "IDLE") or not self._mcu_ok:
            v1 = 0.0 if self._mode in ("DISABLED", "FAULT") else self._v
        elif self._goal == "STOP":
            v1 = math.copysign(max(0.0, abs(self._v) - a * dt), self._v)
            if abs(v1) < 1e-9:
                v1 = 0.0
                self._goal = None
                self._mode = "IDLE" if self._homed else "NO_HOME"
        elif self._goal == "HOME":
            v1, arrived = self._toward(0.0, self.p.home_rps)  # 원점 스위치 = 실제 위치 0
            if arrived:
                self._finish_home()
        elif self._goal == "PARK":
            v1, arrived = self._toward(self.p.park_m / lead, self.p.park_rps)
            if arrived:
                self._goal, self._mode, self._parked = None, "IDLE", True
        elif self._goal == "RUN":
            end = self.p.stroke_max_m if self._run_dir > 0 else self.p.stroke_min_m
            v1, arrived = self._toward(end / lead, self._target)
            if arrived:
                self._run_dir = -self._run_dir
        else:
            v1 = 0.0

        # 위치·각도·스텝
        revs = (v0 + v1) / 2 * dt
        self._pos_revs += revs
        self._steps_prev = self._steps_f
        self._steps_f += abs(revs) * self.p.steps_per_rev
        self._v = v1
        motion = self._motion(v0, v1)
        self._emit_samples(v0, v1, motion)

    def _finish_home(self) -> None:
        err_steps = int(self.rng.integers(-3, 4)) if self._homed_once else None
        err_m = None if err_steps is None else err_steps / self.p.steps_per_rev * self.p.lead_m
        self._pos_revs = 0.0
        self._homed = self._homed_once = True
        self._goal, self._mode = None, "IDLE"
        self._pending.append(Homed(err_steps, err_m, self.p.microstep))

    def _motion(self, v0: float, v1: float) -> str:
        if abs(v0) < 1e-9 and abs(v1) < 1e-9:
            return "STOP"
        if self._goal == "RUN" and abs(abs(v1) - self._target) < 1e-9 and abs(v0 - v1) < 1e-9:
            return "CONST"
        if abs(v1) > abs(v0) + 1e-12:
            return "ACCEL"
        if abs(v1) < abs(v0) - 1e-12:
            return "DECEL"
        return "CONST"

    # ------------------------------------------------------------- 진동 합성

    def _emit_samples(self, v0: float, v1: float, motion: str) -> None:
        n = int(round(FS * STEP_S))
        t = np.arange(n) / FS
        acc = (v1 - v0) / STEP_S
        theta = self._theta + 2 * math.pi * (v0 * t + 0.5 * acc * t * t)
        self._theta += 2 * math.pi * (v0 + v1) / 2 * STEP_S
        moving = abs(v0) + abs(v1) > 1e-9
        loose = self._loose
        for sensor in ("S_A", "S_B"):
            x = self.rng.normal(0.0, 0.02, (n, 3))
            x[:, 2] += G
            if moving:
                x += self._orders(theta, sensor, loose)
            self._block[sensor].append(x)

        if self._block_t0 is None:
            self._block_t0 = self._t_ms
            self._block_steps0 = int(self._steps_prev)
            self._block_dir = None
        self._block_motions.append(motion)
        if abs(v1) > 1e-9:
            self._block_dir = "+" if v1 > 0 else "-"
        self._t_ms += int(STEP_S * 1000)

        if len(self._block_motions) >= STEPS_PER_BLOCK:
            motions = set(self._block_motions)
            label = (
                "CONST"
                if motions == {"CONST"}
                else next(m for m in self._block_motions if m != "CONST")
            )
            steps = int(self._steps_f) - self._block_steps0
            if self._mcu_ok:
                for sensor in ("S_A", "S_B"):
                    self._pending.append(
                        VibrationBlock(
                            sensor=sensor,
                            t0_ms=self._block_t0,
                            fs_hz=FS,
                            motion=label,
                            direction=self._block_dir if label != "STOP" else None,
                            steps=steps,
                            samples=np.vstack(self._block[sensor]),
                        )
                    )
            self._block = {"S_A": [], "S_B": []}
            self._block_motions = []
            self._block_t0 = None

    def _orders(self, theta: np.ndarray, sensor: str, loose: float) -> np.ndarray:
        """차수 성분 (m/s² 피크). 축 [x, y, z]."""
        if sensor == "S_A":
            one = np.array([0.45, 0.10, 0.04]) * (1 + 3.0 * loose)
            half = np.array([0.0, 0.0, 0.0]) + np.array([0.15, 0.05, 0.20]) * loose
            two = np.array([0.02, 0.01, 0.01]) + np.array([0.25, 0.08, 0.15]) * loose
            m50 = np.array([0.15, 0.08, 0.05])
            mod = 0.2 + 0.6 * loose
        else:
            one = np.array([0.25, 0.06, 0.03]) * (1 + 0.3 * loose)
            half = np.zeros(3)
            two = np.array([0.01, 0.01, 0.005])
            m50 = np.array([0.04, 0.02, 0.01])
            mod = 0.1
        th = theta[:, None]
        out = (
            one * np.sin(th)
            + half * np.sin(0.5 * th + 0.3)
            + two * np.sin(2 * th + 0.7)
            + 0.01 * np.sin(3 * th + 1.1)
            + m50 * np.sin(50 * th) * (1 + mod * np.sin(th))
        )
        if loose > 0 and sensor == "S_A":
            # 브래킷이 바닥에 닿았다 떨어지는 충격: 한 바퀴에 한 번
            hit = (np.mod(theta, 2 * math.pi) < 0.08).astype(float)
            out[:, 2] += 1.5 * loose * hit
        return out
