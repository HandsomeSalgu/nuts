"""기준선, 이상 점수, 판정 단계 (api.md 6.4 `level`, 7.1).

**임시 제안 (규격 미정, equipment-protocol.md Q-4·Q-5, api.md A-3·A-4·A-13):**

- 기준선은 센서·속도·방향마다 특징값의 평균·표준편차다. 파일 하나(JSON)에 담는다.
- 이상 점수 = 아래 SCORE_KEYS 특징값의 |z| 중 최댓값. z 의 분모는 max(표준편차, 평균의 5%) 로
  흩어짐이 너무 작은 기준선에서 점수가 튀지 않게 한다 (vibration-measurement.md 2-6 "평균 + 3σ").
- 단계: 점수 < 임계값 NORMAL, 이상이지만 연속 3번 미만 WARNING, 연속 3번 이상 CRITICAL.
  기준선이 없으면 점수·단계는 null 이다.
- 이상 이벤트(7.1)는 어느 센서든 CRITICAL 이 되는 순간 한 번 보낸다. 모든 센서가 임계값 아래로
  돌아오면 이상 상태가 끝나고, 다음에 다시 CRITICAL 이 되면 또 보낸다.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

BASELINE_SCHEMA = "a201-equipment-baseline/0.1"
DEFAULT_THRESHOLD = 3.0
CONSECUTIVE = 3
STD_FLOOR_RATIO = 0.05
SPEED_TOLERANCE = 0.05  # 기준선 속도와 5% 안이면 같은 속도

SCORE_KEYS = tuple(
    f"{ax}.{k}"
    for ax in "xyz"
    for k in ("acc_rms", "vel_rms", "orders.0.5", "orders.1", "orders.2", "kurtosis")
) + ("acc_rms_total",)


def flatten(features: dict) -> dict[str, float]:
    """특징값 → {"x.acc_rms": v, "x.orders.1": v, …, "acc_rms_total": v} (None 은 뺀다)."""
    out: dict[str, float] = {}
    for ax, vals in features["axes"].items():
        for k, v in vals.items():
            if k == "orders":
                for ok, ov in v.items():
                    if ov is not None:
                        out[f"{ax}.orders.{ok}"] = ov
            elif v is not None:
                out[f"{ax}.{k}"] = v
    if features.get("acc_rms_total") is not None:
        out["acc_rms_total"] = features["acc_rms_total"]
    return out


def dir_tag(direction: str) -> str:
    return "p" if direction == "+" else "n"


@dataclass
class Entry:
    sensor: str
    shaft_rps: float
    direction: str
    baseline_id: str
    stats: dict[str, tuple[float, float]]  # 키 → (평균, 표준편차)


@dataclass
class Baseline:
    equipment_id: str
    threshold: float = DEFAULT_THRESHOLD
    calibration: dict[str, str] = field(default_factory=dict)  # 센서 → calibration_id
    entries: list[Entry] = field(default_factory=list)

    def speeds(self) -> list[float]:
        return sorted({e.shaft_rps for e in self.entries})

    def has_speed(self, rps: float) -> bool:
        """`RUN` 속도에 기준선이 있나 (4.4 NO_BASELINE_SPEED)."""
        return any(abs(s - rps) <= SPEED_TOLERANCE * s for s in self.speeds())

    def find(self, sensor: str, rps: float, direction: str) -> Entry | None:
        best = None
        for e in self.entries:
            if e.sensor != sensor or e.direction != direction:
                continue
            if abs(e.shaft_rps - rps) <= SPEED_TOLERANCE * e.shaft_rps:
                if best is None or abs(e.shaft_rps - rps) < abs(best.shaft_rps - rps):
                    best = e
        return best

    # ---- 파일

    @classmethod
    def load(cls, path: str | Path) -> Baseline:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("schema") != BASELINE_SCHEMA:
            raise ValueError(f"기준선 파일 형식이 다름: {data.get('schema')!r}")
        entries = [
            Entry(
                e["sensor"],
                float(e["shaft_rps"]),
                e["direction"],
                e["baseline_id"],
                {k: (float(m), float(s)) for k, (m, s) in e["stats"].items()},
            )
            for e in data["entries"]
        ]
        return cls(
            data["equipment_id"],
            float(data.get("threshold", DEFAULT_THRESHOLD)),
            dict(data.get("calibration", {})),
            entries,
        )

    def save(self, path: str | Path) -> None:
        data = {
            "schema": BASELINE_SCHEMA,
            "equipment_id": self.equipment_id,
            "threshold": self.threshold,
            "calibration": self.calibration,
            "entries": [
                {
                    "sensor": e.sensor,
                    "shaft_rps": e.shaft_rps,
                    "direction": e.direction,
                    "baseline_id": e.baseline_id,
                    "stats": {k: [round(m, 9), round(s, 9)] for k, (m, s) in e.stats.items()},
                }
                for e in self.entries
            ],
        }
        # 처음 받은 저장소에는 var/ 가 없다. 폴더가 없어도 만들고 저장한다
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def build_baseline(
    equipment_id: str,
    records: list[tuple[str, float, str, dict]],
    version: int = 1,
    threshold: float = DEFAULT_THRESHOLD,
    calibration: dict[str, str] | None = None,
) -> Baseline:
    """정상 상태 기록 (센서, 명령 속도, 방향, 특징값) 들로 기준선을 만든다."""
    groups: dict[tuple[str, float, str], list[dict[str, float]]] = {}
    for sensor, rps, direction, feats in records:
        groups.setdefault((sensor, rps, direction), []).append(flatten(feats))
    entries = []
    for (sensor, rps, direction), rows in sorted(groups.items()):
        stats = {}
        for key in SCORE_KEYS:
            vals = [r[key] for r in rows if key in r]
            if len(vals) >= 2:
                m = sum(vals) / len(vals)
                s = math.sqrt(sum((v - m) ** 2 for v in vals) / (len(vals) - 1))
                stats[key] = (m, s)
        bid = f"bl-{equipment_id}-{rps:g}rps-{dir_tag(direction)}-{version:03d}"
        entries.append(Entry(sensor, rps, direction, bid, stats))
    return Baseline(equipment_id, threshold, calibration or {}, entries)


def score(entry: Entry, features: dict) -> tuple[float | None, float | None]:
    """(anomaly_score, rel_change). rel_change = acc_rms_total / 기준선 평균 - 1."""
    flat = flatten(features)
    zs = []
    for key, (m, s) in entry.stats.items():
        if key in flat:
            denom = max(s, STD_FLOOR_RATIO * abs(m), 1e-12)
            zs.append(abs(flat[key] - m) / denom)
    sc = max(zs) if zs else None
    rel = None
    if "acc_rms_total" in entry.stats and "acc_rms_total" in flat:
        m = entry.stats["acc_rms_total"][0]
        if m > 0:
            rel = flat["acc_rms_total"] / m - 1
    return sc, rel


def change_ratio_ab(rel_a: float | None, rel_b: float | None) -> float | None:
    """|S_A 변화| ÷ max(|S_B 변화|, 0.05) (api.md 6.4)."""
    if rel_a is None or rel_b is None:
        return None
    return abs(rel_a) / max(abs(rel_b), 0.05)


@dataclass
class Verdict:
    sensor: str
    score: float | None
    level: str | None
    consecutive: int


class Judge:
    """센서별 연속 횟수와 설비의 이상 상태."""

    def __init__(self, threshold: float = DEFAULT_THRESHOLD, needed: int = CONSECUTIVE):
        self.threshold = threshold
        self.needed = needed
        self.counts: dict[str, int] = {}
        self.anomaly = False

    def judge(self, sensor: str, sc: float | None) -> Verdict:
        if sc is None:
            return Verdict(sensor, None, None, self.counts.get(sensor, 0))
        if sc >= self.threshold:
            self.counts[sensor] = self.counts.get(sensor, 0) + 1
        else:
            self.counts[sensor] = 0
        n = self.counts[sensor]
        level = "NORMAL" if n == 0 else ("CRITICAL" if n >= self.needed else "WARNING")
        return Verdict(sensor, sc, level, n)

    def rearm(self) -> None:
        """이상 상태를 푼다. 아직 이상이면 다음 구간에서 7.1 을 다시 보낸다."""
        self.anomaly = False

    def update_state(self, verdicts: list[Verdict]) -> bool:
        """이번 구간 판정 뒤 이상 상태를 갱신. 이상 상태로 막 들어갔으면 True (7.1 을 보낼 때)."""
        critical = any(v.level == "CRITICAL" for v in verdicts)
        all_normal = all(v.level == "NORMAL" for v in verdicts if v.level is not None)
        entered = critical and not self.anomaly
        if critical:
            self.anomaly = True
        elif all_normal and any(v.level is not None for v in verdicts):
            self.anomaly = False
        return entered
