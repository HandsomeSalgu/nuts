"""터치 이동(점 공간) 한 제어 주기 (ROS 없이 테스트한다). teleop_node.py 가 쓴다 (-68).

안전 코드다 (팔 명령의 방향과 크기). 고치면 MR 에 리뷰어 2명을 지정한다.
README 설계 기록 질문 18~26 (2026-11-10~12 HW 결정):
- 누르고 있는 동안만 목표 쪽으로 간다 (질문 18). 손을 떼면 다른 조작과 같이 멈춘다 (teleop_node).
- 볼트에 수직으로 다가간다 (질문 25, 질문 19 를 바꿈): 설비 볼트는 모두 머리가 위라
  (하드웨어 구조 4-3) 목표 TCP = 터치한 점 바로 위 standoff, 공구는 정확히 아래(기울기 -90°).
  목표에 서면 공구 축이 점을 지나고, 그다음은 TCP 앞(x = 아래) 조작으로 볼트 축을 따라 내려간다.
  5축 팔은 공구 축이 늘 베이스 회전축을 지나는 수직면 안에 있어 아래를 보는 방향은 닿는 곳
  어디서든 낼 수 있다.
- 목표까지 직선으로 가면서 기울기도 함께 바꾼다 (질문 26). 남은 거리와 남은 각도가 동시에 끝나게
  둘 중 오래 걸리는 쪽(거리 ÷ 비율 × v_linear, 각도 ÷ 비율 × v_pitch)에 맞춰 나눈다. 매 주기 다시
  계산하므로 끝에서 함께 맞는다. 접근 방향 기준 TCP 비율로 바꿔 teleop_ik.advance_tcp 에 넘기므로
  TCP 조작과 같은 IK 와 제한(관절 속도 상한, 작업 공간, 범위, 앞섬)을 모두 거친다.
- 목표 관절 값이 목표 TCP 에 POINT_TOLERANCE, 기울기 PITCH_TOLERANCE 안으로 닿으면 더 움직이지
  않는다. 팔(측정값)이 따라와
  관절마다 목표와 RELEASE_LEAD 안이 되면 reached 를 알린다 (리뷰 보완: 목표는 측정보다 최대 max_lead
  앞서므로, 그 전에 손을 떼면 teleop_motion.release 가 목표를 측정 위치로 당겨 못 미친 채 선다).
- 다가가는 방식은 approach 로 고른다 (2026-11-17, -185, 이승민 동의):
  vertical (기본) 위 질문 25 방식. 낮은 점(차체 위에서는 팔 받침보다 2~10 cm 아래, 앞 14~30 cm,
           십자 비트 110 mm 기준 계산)만 닿는다.
  keep     11/11 방식 (9b1a3d9, 질문 19): 목표 TCP = 점에서 접근 방향 반대로 standoff. 접근 방향은
           베이스 회전축에서 점을 향하는 수평 방향을 지금 기울기만큼 숙인 것이고, 기울기는 지킨다.
           앞에 선 물체처럼 높은 점에도 닿지만 공구가 볼트에 수직이라는 보장은 없다.
  above    keep 으로 가되 목표 TCP = 점 바로 위 standoff (vertical 과 같은 곳). 지금 기울기를 지키며
           그 위치까지 직선으로 간 뒤, 위치를 지킨 채 공구를 수직(-90°)으로 숙인다 (TCP 조작
           '숙이기'와 같은 계산). 숙이는 중에 위치가 POINT_TOLERANCE 밖으로 밀리면 기울기를 지키며
           먼저 되돌아간다. 기울기를 지킨 걸음이 범위·작업 공간에 걸리면(공구가 수평에 가까울 때
           낮은 점 등) 그 주기는 vertical 처럼 가면서 숙인다. 끝 자세는 vertical 과 같아서
           vertical 로 못 서는 곳(높은 점)은 수직까지 못 숙이고 걸린 곳에서 멈춘다 (limited).
- point_forward (-185, 11/17 실물 보정): vertical/above 의 목표를 베이스 회전축에서 점을 향하는
  수평 방향으로 이만큼 [m] 더 민다 (+ = 앞, 팔에서 먼 쪽). 깊이/카메라 위치 오차를 실물에서
  맞춘 값이다.
위치는 모두 팔 받침(arm_base_link) 기준이다. 함수는 받은 값을 고치지 않고 새 값을 돌려준다.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import teleop_ik as ik
from teleop_motion import ARM_JOINTS, RELEASE_LEAD

POINT_STANDOFF = 0.03  # [m] 터치한 점 위 목표 거리 (질문 25)
# [m] 이보다 가까운 설정은 거부한다 (리뷰 보완: 0 이면 깊이 오차 1~2 mm 만큼 공구가 물체를 민다)
MIN_STANDOFF = 0.01
MAX_STANDOFF = 0.10  # [m] 이보다 먼 설정은 거부한다
POINT_TOLERANCE = 0.001  # [m] 목표 TCP 와 이만큼 가까우면 닿은 것으로 본다
APPROACH_PITCH = -math.pi / 2  # [rad] 다가가는 공구 기울기: 정확히 아래 (질문 25)
PITCH_TOLERANCE = math.radians(1.0)  # [rad] 이만큼 안이면 기울기도 닿은 것으로 본다 (질문 26)
UP = np.array([0.0, 0.0, 1.0])
VERTICAL = "vertical"  # 공구를 수직으로 세워 점 바로 위로 (질문 25, 기본)
KEEP = "keep"  # 지금 기울기를 지키며 점 앞으로 (11/11 방식, 질문 19)
ABOVE = "above"  # 지금 기울기로 점 바로 위까지 간 뒤 수직으로 숙인다 (-185)
APPROACHES = (VERTICAL, KEEP, ABOVE)
# [m] keep: 점이 베이스 회전축에 이보다 가까우면 수평 방향을 정할 수 없다
# (작업 공간 하한보다 훨씬 안쪽)
MIN_AXIS_DISTANCE = 0.01
MAX_FORWARD = 0.03  # [m] point_forward 는 +- 이 안이어야 한다 (보정값이라 크면 설정 실수)


def check_params(standoff: float, approach: str = VERTICAL, forward: float = 0.0) -> str:
    """매개변수 검사. 문제가 있으면 사유, 없으면 빈 문자열."""
    if not MIN_STANDOFF <= standoff <= MAX_STANDOFF:  # NaN 도 거부
        return f"point_standoff 는 {MIN_STANDOFF} 이상 {MAX_STANDOFF} m 이하여야 한다: {standoff}"
    if not -MAX_FORWARD <= forward <= MAX_FORWARD:  # NaN 도 거부
        return f"point_forward 는 -{MAX_FORWARD} 이상 {MAX_FORWARD} m 이하여야 한다: {forward}"
    if approach not in APPROACHES:
        return f"point_approach 는 {APPROACHES} 중 하나여야 한다: {approach!r}"
    return ""


def goal_position(point, standoff: float) -> np.ndarray:
    """vertical: 터치한 점 point [m] 바로 위 standoff 의 목표 TCP 위치 (질문 25)."""
    return np.array(point, dtype=float) + standoff * UP


def shift_forward(chain: ik.Chain, point, forward: float) -> np.ndarray:
    """point 를 베이스 회전축에서 점을 향하는 수평 방향으로 forward [m] 민 점 (point_forward).

    forward 가 0 이거나 점이 회전축 위(MIN_AXIS_DISTANCE 안)면 그대로 돌려준다."""
    p = np.array(point, dtype=float)
    dx, dy = p[0] - chain.pan_origin[0], p[1] - chain.pan_origin[1]
    flat = math.hypot(dx, dy)
    if forward == 0.0 or not flat >= MIN_AXIS_DISTANCE:
        return p
    return p + forward * np.array([dx / flat, dy / flat, 0.0])


def front_goal(chain: ik.Chain, point, pitch: float, standoff: float) -> np.ndarray | None:
    """keep: 터치한 점 point [m] 앞 목표 TCP 위치 (질문 19, 11/11). 점이 베이스 회전축 위면 None.

    pitch 는 접근 기울기 [rad] (teleop_ik.pitch 와 같음. 0 = 수평, - = 아래로 숙임)."""
    p = np.array(point, dtype=float)
    dx, dy = p[0] - chain.pan_origin[0], p[1] - chain.pan_origin[1]
    flat = math.hypot(dx, dy)
    if not flat >= MIN_AXIS_DISTANCE:
        return None
    approach = np.array([math.cos(pitch) * dx / flat, math.cos(pitch) * dy / flat, math.sin(pitch)])
    return p - standoff * approach


@dataclass(frozen=True)
class PointAdvance:
    target: Mapping[str, float]  # 새 관절 1~4 목표 [rad]
    limited: tuple[str, ...]  # 걸린 관절과 작업 공간 한계 (TeleopState.limited)
    pitch_ref: float | None  # 다음 주기에 지킬 기울기
    reached: bool  # 목표 TCP 에 닿고 팔도 따라와 멈춤 (TeleopState.reached)


def advance_point(
    chain: ik.Chain | None,
    target: Mapping[str, float],
    point,
    speed: float,
    measured: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    limits: ik.TcpLimits,
    standoff: float,
    approach: str = VERTICAL,
    pitch_ref: float | None = None,
    forward: float = 0.0,
) -> PointAdvance:
    """터치한 점 쪽으로 한 제어 주기만큼 관절 목표를 옮긴다 (teleop_node 가 부른다).

    speed 는 빠르기 비율 [0, 1]. 0 이면 움직이지 않는다 (정지 명령). 목표는 지금 목표 관절 값의
    TCP 와 기울기에서 잰다 (측정값이 아니다. TCP 조작과 같음). 사슬이 없으면 움직이지 않고
    tcp_unavailable. 돌려주는 pitch_ref 는 teleop_node 가 TCP 조작으로 바꿀 때 이어서 지킨다.
    approach 가 keep 이면 pitch_ref(없으면 지금 기울기)를 지키며 점 앞으로 간다 (11/11 방식).
    above 이면 같은 방식으로 점 바로 위까지 간 뒤 그 자리에서 수직으로 숙인다.
    forward 는 point_forward (vertical/above 만)."""
    if speed == 0.0:
        return PointAdvance(target, (), None, False)
    if chain is None:
        return PointAdvance(target, ("tcp_unavailable",), None, False)
    if approach == KEEP:
        return _advance_keep(
            chain, target, point, speed, pitch_ref, measured, ranges, limits, standoff
        )
    if forward != 0.0:
        point = shift_forward(chain, point, forward)
    if approach == ABOVE:
        return _advance_above(
            chain, target, point, speed, pitch_ref, measured, ranges, limits, standoff
        )
    return _advance_vertical(chain, target, point, speed, measured, ranges, limits, standoff)


def _advance_vertical(
    chain: ik.Chain,
    target: Mapping[str, float],
    point,
    speed: float,
    measured: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    limits: ik.TcpLimits,
    standoff: float,
) -> PointAdvance:
    """vertical 방식 한 주기 (질문 25, 26). 위치와 기울기를 함께 바꿔 동시에 끝낸다."""
    q = dict(target)
    error = goal_position(point, standoff) - ik.tcp_pose(chain, q)[:3, 3]
    distance = float(np.linalg.norm(error))
    turn = ik.wrap_angle(APPROACH_PITCH - ik.pitch(chain, q))
    moving, tilting = distance > POINT_TOLERANCE, abs(turn) > PITCH_TOLERANCE
    if not moving and not tilting:
        return PointAdvance(target, (), APPROACH_PITCH, settled(target, measured))
    # 거리와 각도가 동시에 끝나게 오래 걸리는 쪽에 시간을 맞춘다 (질문 26). 적어도 한 주기라
    # 마지막 걸음은 남은 만큼만 간다 (목표를 넘지 않음). 비율은 축마다 v_linear·v_pitch 기준이고
    # 빠르기가 speed × 그 값 이하라 1 을 넘지 않는다 (계산 오차만 자른다)
    duration = max(
        distance / (speed * limits.v_linear) if moving else 0.0,
        abs(turn) / (speed * limits.v_pitch) if tilting else 0.0,
        limits.dt,
    )
    velocity = error / duration if moving else np.zeros(3)
    linear = np.clip(ik.approach_frame(chain, q).T @ velocity / limits.v_linear, -1.0, 1.0)
    pitch_ratio = float(np.clip(turn / duration / limits.v_pitch, -1.0, 1.0)) if tilting else 0.0
    # 기울기를 바꾸는 동안은 지킬 기울기가 없고(advance_tcp 가 None 을 돌려줌), 다 바꾸면
    # 아래를 지킨다
    held = None if tilting else APPROACH_PITCH
    tcp = (*(float(r) for r in linear), pitch_ratio)
    moved = ik.advance_tcp(chain, target, tcp, held, measured, ranges, limits)
    return PointAdvance(moved.target, moved.limited, moved.pitch_ref, False)


def _advance_keep(
    chain: ik.Chain,
    target: Mapping[str, float],
    point,
    speed: float,
    pitch_ref: float | None,
    measured: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    limits: ik.TcpLimits,
    standoff: float,
) -> PointAdvance:
    """keep 방식 한 주기 (11/11 9b1a3d9 의 advance_point 와 같은 계산). 점이 베이스 회전축 위면
    움직이지 않고 tcp_min_radius 를 알린다."""
    q = dict(target)
    held = ik.pitch(chain, q) if pitch_ref is None else pitch_ref
    goal = front_goal(chain, point, held, standoff)
    if goal is None:
        return PointAdvance(target, ("tcp_min_radius",), held, False)
    error = goal - ik.tcp_pose(chain, q)[:3, 3]
    distance = float(np.linalg.norm(error))
    if distance <= POINT_TOLERANCE:
        return PointAdvance(target, (), held, settled(target, measured))
    return _line_step(chain, target, error, distance, speed, held, measured, ranges, limits)


def _line_step(
    chain: ik.Chain,
    target: Mapping[str, float],
    error: np.ndarray,
    distance: float,
    speed: float,
    held: float,
    measured: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    limits: ik.TcpLimits,
) -> PointAdvance:
    """기울기 held 를 지키며 목표 TCP 쪽으로 직선 한 걸음 (keep·above 공통, distance > 0)."""
    # 마지막 걸음은 목표를 넘지 않게 남은 거리만큼만. 비율은 축마다 v_linear 기준이고, 직선 빠르기가
    # speed × v_linear 이하라 직교 좌표계로 바꿔도 축마다 1 을 넘지 않는다 (계산 오차만 자른다)
    velocity = error * (min(speed * limits.v_linear, distance / limits.dt) / distance)
    ratios = np.clip(ik.approach_frame(chain, target).T @ velocity / limits.v_linear, -1.0, 1.0)
    tcp = (*(float(r) for r in ratios), 0.0)
    moved = ik.advance_tcp(chain, target, tcp, held, measured, ranges, limits)
    return PointAdvance(moved.target, moved.limited, moved.pitch_ref, False)


def _advance_above(
    chain: ik.Chain,
    target: Mapping[str, float],
    point,
    speed: float,
    pitch_ref: float | None,
    measured: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    limits: ik.TcpLimits,
    standoff: float,
) -> PointAdvance:
    """above 방식 한 주기. 점 바로 위가 멀면 기울기를 지키며 직선으로 가고, 닿았으면 그 자리에서
    수직으로 숙인다 (vertical 한 주기와 같다: 거리가 없으면 위치를 지키며 기울기만 바꾼다).
    기울기를 지킨 걸음이 범위·작업 공간에 걸리면(공구가 수평에 가까울 때 낮은 점 등) 그 주기는
    vertical 처럼 가면서 숙인다. 끝 자세는 어느 쪽이든 같다 (점 바로 위, 공구 수직)."""
    q = dict(target)
    error = goal_position(point, standoff) - ik.tcp_pose(chain, q)[:3, 3]
    distance = float(np.linalg.norm(error))
    if distance > POINT_TOLERANCE:
        held = ik.pitch(chain, q) if pitch_ref is None else pitch_ref
        step = _line_step(chain, target, error, distance, speed, held, measured, ranges, limits)
        if not step.limited:
            return step
    return _advance_vertical(chain, target, point, speed, measured, ranges, limits, standoff)


def settled(target: Mapping[str, float], measured: Mapping[str, float]) -> bool:
    """관절 1~4 측정값이 모두 목표와 RELEASE_LEAD 안이다 (손을 떼도 목표가 당겨지지 않는다).

    측정값이 없는(오래된) 관절이 있으면 False."""
    return all(
        joint in measured and abs(target[joint] - measured[joint]) <= RELEASE_LEAD
        for joint in ARM_JOINTS
    )
