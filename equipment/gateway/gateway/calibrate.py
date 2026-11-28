"""가짜 설비로 기준선 파일을 만든다 (시험·시연용). 실제 설비 기준선은 실측으로 만든다.

시뮬레이션 시각으로 돌리므로 실제 시간을 기다리지 않는다.
"""

from __future__ import annotations

from .analysis import Segment, Segmenter, segment_features
from .baseline import Baseline, build_baseline
from .equipment import VibrationBlock
from .mock_equipment import MockEquipment, MockParams

STEP_MS = 10


class MockRig:
    """가짜 설비 + 구간 나누기를 시뮬레이션 시각으로 돌린다 (기준선 만들기, 테스트)."""

    def __init__(self, params: MockParams | None = None):
        self.params = params or MockParams()
        self.eq = MockEquipment(self.params)
        self.segmenter = Segmenter(self.params.steps_per_rev)
        self.t = 0
        self.eq.poll(self.t)

    def advance(self, ms: int) -> list[list[Segment]]:
        groups = []
        for _ in range(ms // STEP_MS):
            self.t += STEP_MS
            for u in self.eq.poll(self.t):
                if isinstance(u, VibrationBlock):
                    self.segmenter.feed(u)
            groups += self.segmenter.ready(self.t)
        return groups

    def until(self, cond, limit_ms: int) -> None:
        for _ in range(limit_ms // STEP_MS):
            self.advance(STEP_MS)
            if cond():
                return
        raise TimeoutError("가짜 설비가 정한 시간 안에 상태에 닿지 않음")

    def home(self) -> None:
        self.eq.send("ENABLE", None)
        self.eq.send("HOME", None)
        self.until(lambda: self.eq.snapshot().mode == "IDLE", 60_000)


def record_mock_baseline(
    equipment_id: str,
    speeds: list[float],
    per_direction: int = 6,
    seed: int = 7,
    calibration: dict[str, str] | None = None,
) -> Baseline:
    rig = MockRig(MockParams(seed=seed))
    rig.home()
    records = []
    for rps in speeds:
        rig.eq.send("RUN", rps)
        counts = {"+": 0, "-": 0}
        while min(counts.values()) < per_direction:
            for group in rig.advance(1000):
                for s in group:
                    records.append((s.sensor, rps, s.direction, segment_features(s)))
                    if s.sensor == "S_A":
                        counts[s.direction] += 1
            if rig.t > 3_600_000:
                raise TimeoutError("기준선 구간이 모이지 않음")
    return build_baseline(
        equipment_id,
        records,
        calibration=calibration or {"S_A": "cal-sa-mock", "S_B": "cal-sb-mock"},
    )
