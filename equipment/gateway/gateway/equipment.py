"""게이트웨이가 설비(NUCLEO #1)를 보는 창구.

게이트웨이 본체(app.py)는 이 인터페이스만 쓴다. 구현은 둘이다.

- `MockEquipment` (mock_equipment.py): 가짜 설비. 합성 진동, 명령에 상태로 응답. `source = MOCK`.
- `SerialEquipment` (아래): 실제 NUCLEO #1. **사람이 작성한다** (equipment-protocol.md 2장
  "명령 중계는 사람이 작성", CLAUDE.md "모터 제어"). 시리얼 프레임(Q-1)이 정해진 뒤 채운다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np


@dataclass
class Snapshot:
    """지금 설비 상태. 4.2 `state` 필드와 같다 (게이트웨이가 채우는 `lastCmdId` 제외)."""

    mode: str = "UNKNOWN"
    homed: bool = False
    position: float | None = None  # m
    shaft_rps: float | None = None
    direction: str | None = None  # "+", "-"
    target_rps: float | None = None
    parked: bool = False
    fault: dict | None = None  # {"code", "ts", "detail"}
    links: dict = field(default_factory=lambda: {"mcu": "LOST", "sA": "UNKNOWN", "sB": "UNKNOWN"})
    firmware_version: str | None = None


# ---- 설비가 알려 오는 일 (poll 결과)


@dataclass
class VibrationBlock:
    """진동 블록 하나 (EQ_BLOCK + EQ_SAMPLE 들, software-architecture 7장).

    samples: (N, 3) 가속도 m/s², 축 x·y·z (중력 포함, 게이트웨이가 평균을 뺀다).
    motion: "STOP"·"ACCEL"·"CONST"·"DECEL". 등속(CONST)만 분석한다.
    steps: 블록 동안 출력한 스텝 수 (축 회전 속도 계산).
    """

    sensor: str  # "S_A", "S_B"
    t0_ms: int  # 첫 샘플 시각 (UTC ms)
    fs_hz: float  # 공칭 샘플링 주파수
    motion: str
    direction: str | None
    steps: int
    samples: np.ndarray
    clipped: int = 0


@dataclass
class Homed:
    """4.3 HOMED."""

    home_error_steps: int | None
    home_error: float | None
    microstep: int


@dataclass
class FaultLatched:
    """4.3 EQUIPMENT_FAULT. code 는 5.4."""

    code: str
    detail: str | None = None


@dataclass
class LinkChanged:
    """4.3 LINK_CHANGED. target: MCU·SA·SB, status: OK·LOST."""

    target: str
    status: str


@dataclass
class DataLoss:
    """진동 데이터 손실 카운트 증가분 (4.3 VIBRATION_DATA_LOSS 로 모아 보낸다)."""

    crc_errors: int = 0
    fifo_overruns: dict = field(default_factory=dict)  # {"sA": n}
    lost_blocks: dict = field(default_factory=dict)


Update = VibrationBlock | Homed | FaultLatched | LinkChanged | DataLoss


class Equipment(Protocol):
    source: str  # 5.1

    def start(self) -> None: ...

    def stop(self) -> None:
        """게이트웨이 종료 때 연결만 닫는다. 설비를 멈추지 않는다 (4.1 끊김 ≠ 멈춤)."""

    def snapshot(self) -> Snapshot: ...

    def poll(self, now_ms: int) -> list[Update]:
        """그 사이 들어온 일. 메인 루프가 자주 부른다."""

    def send(self, action: str, shaft_rps: float | None) -> None:
        """형식·모드 검사를 통과한 명령을 설비로 넘긴다. 결과는 snapshot 변화로 본다."""


class SerialEquipment:
    """실제 NUCLEO #1 (USB 시리얼). 사람이 작성한다.

    채울 것: 시리얼 프레임(Q-1, interfaces/mcu/messages.yaml) 읽기 → Snapshot·Update,
    `send()` 의 EQ_CTRL·EQ_CMD 변환, 시간 초과·연결이 끊겼을 때의 동작 (equipment-protocol.md 2장).
    """

    source = "REAL"

    def __init__(self, port: str, baud: int = 921_600):
        self.port = port
        self.baud = baud

    def start(self) -> None:
        raise NotImplementedError("실제 설비 연결은 시리얼 프레임(Q-1)이 정해진 뒤 사람이 작성한다")

    def stop(self) -> None:
        pass

    def snapshot(self) -> Snapshot:
        raise NotImplementedError

    def poll(self, now_ms: int) -> list[Update]:
        raise NotImplementedError

    def send(self, action: str, shaft_rps: float | None) -> None:
        raise NotImplementedError("명령 중계는 사람이 작성한다 (CLAUDE.md 모터 제어)")
