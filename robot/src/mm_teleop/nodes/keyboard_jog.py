"""키보드 조그의 순수 로직 (ROS 없이 테스트한다). teleop_keyboard.py 가 쓴다.

터미널은 키를 뗀 순간을 알려 주지 않는다. 키를 누르고 있으면 자동 반복으로 같은 글자가 계속 오므로,
글자가 마지막으로 온 뒤 HOLD 초 동안만 누르고 있는 것으로 본다. 손을 떼거나 SSH 가 끊겨 글자가
더 오지 않으면 HOLD 안에 0 이 된다. 처음 누른 뒤 자동 반복이 시작되기 전(보통 0.3~0.5 s)에는
잠깐 섰다가 이어서 움직인다.
함수는 상태를 고치지 않고 새 값을 돌려준다.
"""

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

HOLD = 0.12  # [s] 마지막 글자 뒤 이만큼 누르고 있는 것으로 본다 (자동 반복 간격 30~40 ms 보다 길게)
SPACE_JOINT = 0  # mm_interfaces/TeleopCommand.SPACE_JOINT
SPACE_TCP = 1  # mm_interfaces/TeleopCommand.SPACE_TCP
MODE_KEY = "m"  # 관절 ↔ TCP 조작 바꾸기. 바꾸면 누르던 키는 모두 놓은 것으로 본다
# 관절 조작: 글자 → (관절 번호, 방향). 관절 번호는 TeleopCommand.joint 순서
# 윗줄(qwer)이 - 방향 = 팔을 들어 올림, 아랫줄(asdf)이 + 방향 = 숙임 (11/16 조작자 요청.
# 조종 화면 frontend/src/teleop/jog.ts JOINT_KEYS 와 같다)
KEYS = {
    "q": (0, -1.0),  # shoulder_pan
    "a": (0, 1.0),
    "w": (1, -1.0),  # shoulder_lift
    "s": (1, 1.0),
    "e": (2, -1.0),  # elbow_flex
    "d": (2, 1.0),
    "r": (3, -1.0),  # wrist_flex
    "f": (3, 1.0),
}
# TCP 조작 (공구 접근 방향 기준, README 질문 11·13): 글자 → (TeleopCommand.tcp 번호, 방향)
TCP_KEYS = {
    "w": (0, 1.0),  # 앞 (공구가 향한 쪽)
    "s": (0, -1.0),  # 뒤
    "a": (1, 1.0),  # 왼쪽
    "d": (1, -1.0),  # 오른쪽
    "r": (2, 1.0),  # 위
    "f": (2, -1.0),  # 아래
    "t": (3, 1.0),  # 공구를 위로 기울임 (TCP 는 제자리)
    "g": (3, -1.0),  # 공구를 아래로 기울임
}
SCALES = {**{str(n): n / 10 for n in range(1, 10)}, "0": 1.0}  # 숫자 키 → 속도 비율
DEFAULT_SCALE = 0.5
STOP_KEY = " "

# 시작 자세로 가기. 누르고 있는 동안만 관절 1~4 를 시작 자세 쪽으로 조그한다.
# 다른 조작 키와 같은 관절 비율 명령이라 teleop_node 의 끊김/범위/앞섬 제한과
# relay 의 max_jump 가 그대로 걸린다.
HOME_KEY = "h"
# TeleopCommand.joint 순서
ARM_JOINTS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex")
# ACT v2 시연 공통 시작 자세 [rad]. 2026-11-17 15:57 차체 위(mount:=vehicle)에서 조종으로 잡고
# /joint_states 로 읽음 (hardware:=real, 1초 간격 두 번 같은 값).
# 이전 값 (11/16 손으로 잡은 자세 B, lift 는 드라이버 하한 때문에 -1.66):
# -0.0077, -1.66, 0.9189, 1.3131
# 바꾸려면 노드 매개변수 home_pose 로 넘긴다. (11/11 작업대 자세: 0.0184, -0.8161, -0.1427, 1.5662)
HOME_POSE = (-0.0123, -1.2548, 0.925, 1.3039)
HOME_TOLERANCE = 0.01  # [rad] 이만큼 안이면 그 관절은 도착으로 본다 (약 0.6°)
HOME_SLOW_ZONE = 0.2  # [rad] 이 거리 안에서는 남은 거리에 비례해 줄인다
HOME_MIN_RATIO = 0.05  # 줄이더라도 이보다 느리게는 보내지 않는다 (도착 전에 멈춘 듯 보이지 않게)


@dataclass(frozen=True)
class Jog:
    scale: float = DEFAULT_SCALE
    # 번호(관절 또는 TCP 축) → (방향, 그 키가 마지막으로 온 시각 [s])
    pressed: Mapping[int, tuple[float, float]] = field(default_factory=lambda: MappingProxyType({}))
    space: int = SPACE_JOINT
    home_at: float | None = (
        None  # HOME_KEY 가 마지막으로 온 시각 [s]. None 이면 시작 자세로 가지 않는다
    )


def press(jog: Jog, key: str, now: float) -> Jog:
    """글자 하나를 받는다. 모르는 글자면 그대로 돌려준다."""
    key = key.lower()
    if key == STOP_KEY:
        return dataclasses.replace(jog, pressed=MappingProxyType({}), home_at=None)
    if key == MODE_KEY:
        space = SPACE_TCP if jog.space == SPACE_JOINT else SPACE_JOINT
        return dataclasses.replace(jog, space=space, pressed=MappingProxyType({}), home_at=None)
    if key in SCALES:
        return dataclasses.replace(jog, scale=SCALES[key])
    if key == HOME_KEY:
        return dataclasses.replace(jog, pressed=MappingProxyType({}), home_at=now)
    keys = TCP_KEYS if jog.space == SPACE_TCP else KEYS
    if key in keys:
        index, sign = keys[key]
        pressed = MappingProxyType({**jog.pressed, index: (sign, now)})
        return dataclasses.replace(jog, pressed=pressed, home_at=None)
    return jog


def homing(jog: Jog, now: float) -> bool:
    """HOME_KEY 를 누르고 있는가 (마지막으로 온 뒤 HOLD 안)."""
    return jog.home_at is not None and now - jog.home_at <= HOLD


def home_ratios(
    jog: Jog, measured: Mapping[str, float], home=HOME_POSE
) -> tuple[float, float, float, float]:
    """시작 자세 쪽으로 가는 관절 비율 4개 (ARM_JOINTS 순서).

    남은 거리가 HOME_SLOW_ZONE 보다 멀면 jog.scale, 가까우면 거리에 비례해 줄인다
    (HOME_MIN_RATIO 아래로는 안 줄임). HOME_TOLERANCE 안이거나 측정값이 없는 관절은 0."""
    out = []
    for joint, goal in zip(ARM_JOINTS, home, strict=True):
        now = measured.get(joint)
        if now is None or now != now:  # 없거나 NaN
            out.append(0.0)
            continue
        error = goal - now
        if abs(error) <= HOME_TOLERANCE:
            out.append(0.0)
            continue
        size = max(jog.scale * min(1.0, abs(error) / HOME_SLOW_ZONE), HOME_MIN_RATIO)
        out.append(size if error > 0 else -size)
    return tuple(out)


def home_remaining(measured: Mapping[str, float], home=HOME_POSE) -> float | None:
    """시작 자세까지 남은 가장 큰 관절 차이 [rad]. 측정값이 하나라도 없으면 None."""
    errors = []
    for joint, goal in zip(ARM_JOINTS, home, strict=True):
        now = measured.get(joint)
        if now is None or now != now:
            return None
        errors.append(abs(goal - now))
    return max(errors)


def ratios(jog: Jog, now: float) -> tuple[float, float, float, float]:
    """지금 보낼 비율 4개 (jog.space 가 관절이면 관절 1~4, TCP 면 x·y·z·기울기).

    키가 HOLD 넘게 안 왔으면 그 값은 0."""
    out = [0.0, 0.0, 0.0, 0.0]
    for index, (sign, at) in jog.pressed.items():
        if now - at <= HOLD:
            out[index] = sign * jog.scale
    return tuple(out)
