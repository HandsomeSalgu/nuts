"""진동 블록 → 등속 구간 → 특징값 (vibration-measurement.md 2-4·2-6, api.md 6.4 `features`).

- 등속(CONST) 블록만 모은다. 운동 상태가 바뀌거나 방향이 바뀌면 그 구간을 닫는다.
- 구간이 블록 3개(4096샘플, 50% 겹침) = 8192샘플보다 짧으면 버린다
  (6.4 "등속 구간이 짧으면 보내지 않는다").
- 스펙트럼: 주기 Hann 창, Welch 평균(50% 겹침, 한 구간 안에서만). 차수는 주파수 ÷ 축 회전 주파수.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .equipment import VibrationBlock

G = 9.80665
NPERSEG = 4096
MIN_SAMPLES = NPERSEG * 2  # 블록 3개, 50% 겹침
ORDER_KEYS = ("0.5", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10")
HANN_ENBW = 1.5  # 주기 Hann 창의 등가 잡음 대역폭 (bin)
CLIP_LIMIT = 16 * G * 0.99  # ±16g 범위 가장자리
VEL_BAND = (10.0, 800.0)
PAIR_WAIT_MS = 2000  # 다른 센서의 같은 구간을 기다리는 시간


@dataclass
class Segment:
    """닫힌 등속 구간 하나 (센서 하나)."""

    sensor: str
    direction: str
    t_start_ms: int
    t_end_ms: int  # 분석 구간이 끝난 시각 (6.4 measured_at)
    fs_est_hz: float
    shaft_rps: float  # 스텝 수로 계산
    samples: np.ndarray  # (N, 3)
    clipped: int


@dataclass
class _Open:
    direction: str
    blocks: list[VibrationBlock] = field(default_factory=list)


class Segmenter:
    """센서별로 등속 블록을 모아 구간을 만든다.

    구간이 닫히면 같은 때 닫힌 다른 센서 구간과 묶는다.
    """

    def __init__(self, steps_per_rev: int, min_samples: int = MIN_SAMPLES):
        self.steps_per_rev = steps_per_rev
        self.min_samples = min_samples
        self._open: dict[str, _Open] = {}
        self._waiting: list[tuple[int, Segment]] = []  # (닫힌 때, 구간)

    def feed(self, block: VibrationBlock) -> None:
        cur = self._open.get(block.sensor)
        if block.motion == "CONST" and block.direction in ("+", "-"):
            if cur is not None and cur.direction != block.direction:
                self._close(block.sensor, block.t0_ms)
                cur = None
            if cur is None:
                cur = self._open[block.sensor] = _Open(block.direction)
            cur.blocks.append(block)
        elif cur is not None:
            self._close(block.sensor, block.t0_ms)

    def sensor_lost(self, sensor: str, now_ms: int) -> None:
        """센서가 끊기면 열린 구간을 버린다 (6.4 끊긴 센서의 샘플은 보내지 않는다)."""
        self._open.pop(sensor, None)

    def ready(self, now_ms: int) -> list[list[Segment]]:
        """묶어서 분석할 구간들. 두 센서가 다 닫혔거나 PAIR_WAIT_MS 가 지난 것."""
        groups: list[list[Segment]] = []
        rest: list[tuple[int, Segment]] = []
        used: set[int] = set()
        for i, (closed_at, seg) in enumerate(self._waiting):
            if i in used:
                continue
            mate = None
            for j in range(i + 1, len(self._waiting)):
                other = self._waiting[j][1]
                if (
                    j not in used
                    and other.sensor != seg.sensor
                    and other.direction == seg.direction
                    and abs(other.t_end_ms - seg.t_end_ms) <= 1000
                ):
                    mate = j
                    break
            if mate is not None:
                used.update((i, mate))
                groups.append(sorted([seg, self._waiting[mate][1]], key=lambda s: s.sensor))
            elif now_ms - closed_at >= PAIR_WAIT_MS:
                used.add(i)
                groups.append([seg])
            else:
                rest.append((closed_at, seg))
        self._waiting = rest
        return groups

    def _close(self, sensor: str, now_ms: int) -> None:
        cur = self._open.pop(sensor)
        n = sum(len(b.samples) for b in cur.blocks)
        if n < self.min_samples:
            return
        samples = np.vstack([b.samples for b in cur.blocks])
        first, last = cur.blocks[0], cur.blocks[-1]
        span_s = (last.t0_ms - first.t0_ms) / 1000
        before_last = n - len(last.samples)
        fs = before_last / span_s if span_s > 0 else first.fs_hz
        duration = n / fs
        steps = sum(b.steps for b in cur.blocks)
        rps = steps / self.steps_per_rev / duration
        t_end = last.t0_ms + int(round(len(last.samples) / fs * 1000))
        clipped = sum(b.clipped for b in cur.blocks) + int(np.sum(np.abs(samples) >= CLIP_LIMIT))
        seg = Segment(sensor, cur.direction, first.t0_ms, t_end, fs, rps, samples, clipped)
        self._waiting.append((now_ms, seg))


# ---------------------------------------------------------------- 특징값


def _welch_power(x: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """한 축 신호의 평균 파워 스펙트럼 (bin 마다 rms², 단측). 반환 (freqs, power)."""
    n = np.arange(NPERSEG)
    w = 0.5 - 0.5 * np.cos(2 * np.pi * n / NPERSEG)
    step = NPERSEG // 2
    starts = range(0, len(x) - NPERSEG + 1, step)
    acc = None
    count = 0
    for s in starts:
        spec = np.fft.rfft(w * x[s : s + NPERSEG])
        p = np.abs(spec) ** 2
        acc = p if acc is None else acc + p
        count += 1
    power = 2 * acc / count / np.sum(w) ** 2
    power[0] /= 2
    if NPERSEG % 2 == 0:
        power[-1] /= 2
    return np.fft.rfftfreq(NPERSEG, 1 / fs), power


def _line_rms(freqs: np.ndarray, power: np.ndarray, f: float) -> float | None:
    """주파수 f 에 있는 선 성분의 rms (가운데 bin ±1 을 더하고 ENBW 로 나눔)."""
    df = freqs[1] - freqs[0]
    k = int(round(f / df))
    if k < 1 or k + 1 >= len(power):
        return None
    return float(np.sqrt(np.sum(power[k - 1 : k + 2]) / HANN_ENBW))


def _r(v: float | None, nd: int = 6) -> float | None:
    if v is None or not np.isfinite(v):
        return None
    return float(f"{v:.{nd}g}")


def axis_features(x: np.ndarray, fs: float, fr: float) -> dict:
    """한 축 (중력·평균 제거 전 신호). api.md 6.4 `axes.{x,y,z}`."""
    x = x - np.mean(x)
    sigma = float(np.std(x))
    freqs, power = _welch_power(x, fs)
    orders = {k: _r(_line_rms(freqs, power, float(k) * fr)) for k in ORDER_KEYS}

    band = (freqs >= VEL_BAND[0]) & (freqs <= VEL_BAND[1])
    vel = np.sqrt(np.sum(power[band] / (2 * np.pi * freqs[band]) ** 2) / HANN_ENBW)

    sideband = None
    c50 = _line_rms(freqs, power, 50 * fr)
    sbs = [_line_rms(freqs, power, (50 + d) * fr) for d in (-2, -1, 1, 2)]
    if c50 is not None and all(s is not None for s in sbs):
        df = freqs[1] - freqs[0]
        k = int(round(50 * fr / df))
        lo, hi = max(1, k - int(10 * fr / df)), min(len(power), k + int(10 * fr / df))
        near = np.median(power[lo:hi])
        noise_line = np.sqrt(3 * near / HANN_ENBW)
        if c50 >= 3 * noise_line:
            sideband = float(np.sqrt(sum(s * s for s in sbs)) / c50)

    kurt = crest = None
    if sigma > 1e-12:
        kurt = float(np.mean(x**4) / sigma**4)
        crest = float(np.max(np.abs(x)) / sigma)
    return {
        "acc_rms": _r(sigma),
        "vel_rms": _r(vel),
        "orders": orders,
        "sideband_50_ratio": _r(sideband),
        "kurtosis": _r(kurt),
        "crest_factor": _r(crest),
    }


def segment_features(seg: Segment) -> dict:
    """한 구간의 특징값 (기준선·점수 관련 키는 baseline.py 가 채운다)."""
    axes = {
        name: axis_features(seg.samples[:, i], seg.fs_est_hz, seg.shaft_rps)
        for i, name in enumerate("xyz")
    }
    sq = {k: (v["acc_rms"] or 0.0) ** 2 for k, v in axes.items()}
    total_sq = sum(sq.values())
    total = float(np.sqrt(total_sq))
    share = {k: _r(v / total_sq if total_sq > 0 else None, 3) for k, v in sq.items()}
    return {
        "axes": axes,
        "acc_rms_total": _r(total),
        "axis_share": share,
        "quality": {
            "samples": int(len(seg.samples)),
            "fs_estimated_hz": round(seg.fs_est_hz, 2),
            "clipped_samples": int(seg.clipped),
        },
    }
