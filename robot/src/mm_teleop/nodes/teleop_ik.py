"""끝단(TCP) 속도 비율 → 관절 1~4 속도 (ROS 없이 테스트한다). teleop_node.py 가 쓴다 (-167).

안전 코드다 (팔 명령의 방향과 크기). 고치면 MR 에 리뷰어 2명을 지정한다.
README 설계 기록 질문 11~17 (2026-11-10 HW 결정):
- 기준 좌표계는 공구 접근 방향이다 (질문 11). 팔 받침(arm_base_link) 좌표로 나타낸다.
  x = 공구가 향한 방향(접근축, TCP z축), y = 왼쪽(수평이고 팔이 서 있는 수직면에 수직),
  z = x × y (접근축에 수직인 위쪽). 주축(wrist_roll)은 접근축을 도는 관절이라 돌아도 축이 그대로다.
- 위치 3축과 접근 기울기를 감쇠 최소제곱으로 관절 1~4 속도로 바꾼다 (질문 12, -148
  ee_twist_to_joint.py 의 계산을 옮김). 기울기 비율이 0 이면 기울기를 그대로 지킨다 (질문 13).
- 비율 1 일 때 직선 v_linear [m/s] (축마다), 기울기 v_pitch [rad/s]. 관절 속도가 joint_cap 을 넘으면
  모든 관절을 같은 비율로 줄여 방향을 지킨다 (질문 14). 다 뻗은 자세(특이점) 근처도 감쇠와
  이것으로 느려진다 (질문 16).
- 작업 공간: TCP 가 높이 min_z 아래로, 베이스 회전축에서 min_radius 안으로 들어가는 걸음은 같은
  비율로 줄여 한계에서 멈춘다. 멀어지는 쪽은 그대로 간다 (질문 16). TCP 한 점만 본다.
- 금지 상자 (질문 24, 2026-11-11): 차체에 달면 베이스보다 아래까지 닿아야 해서 높이 하한을 바닥까지
  내리고, 차체 몸체와 장착물(LiDAR)은 TCP 가 들어가면 안 되는 축 정렬 상자로 막는다. 상자 쪽으로
  가는 걸음만 같은 방식으로 줄인다. 작업대에서는 상자가 없다 (설정 파일로 고른다).
관절 범위·앞섬 제한은 teleop_motion.advance_coordinated 가 건다 (질문 15). advance_tcp 가 한 주기를
이 순서로 묶는다. TCP 는 주축 축 위에 있다고 본다 (툴체인저 소켓. wrist_roll 은 0 으로 계산한다).
함수는 받은 값을 고치지 않고 새 값을 돌려준다.
"""

import math
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from teleop_motion import ARM_JOINTS, V_ALLOWED, advance_coordinated

BASE_LINK = "arm_base_link"
TCP_LINK = "gripper_frame_link"  # 툴체인저 소켓 축 위, 입구에서 7 mm 안쪽 (robot_description ee)
PAN_JOINT = "shoulder_pan"
UP = np.array([0.0, 0.0, 1.0])  # 팔 받침 기준 위 (팔은 똑바로 선다)

V_LINEAR = 0.05  # [m/s] 비율 1 일 때 축마다 직선 속도 (질문 14)
V_PITCH = 0.3  # [rad/s] 비율 1 일 때 기울기 속도 (질문 14)
V_LINEAR_ALLOWED = 0.1  # [m/s] 이보다 빠른 설정은 거부한다
MIN_Z = 0.02  # [m] TCP 높이 하한, 팔 받침 바닥면 기준 (질문 16, 작업대에서 재서 고친다)
MIN_RADIUS = 0.10  # [m] TCP 와 베이스 회전축 사이 거리 하한 (질문 16, 작업대에서 재서 고친다)
# [m] 작업 공간 한계를 이만큼 넘는 것까지는 허용한다 (리뷰 보완). 한계에 붙어 수평으로 갈 때
# 한 걸음의 계산 오차(선형 근사, 감쇠, 기울기 유지)로 TCP 가 0.01 mm 만 내려가도
# 모든 걸음이 0 이 되어 서 버리는 것을 막는다
WORKSPACE_SLACK = 0.0005
DAMPING = 0.02  # 감쇠 최소제곱 λ (-148 과 같음)
# 관절이 모자랄 때(특이점 근처)는 접근 기울기를 양보하고 위치를 먼저 맞춘다 (-148 과 같음)
TASK_WEIGHT = np.diag([1.0, 1.0, 1.0, 0.3])
JACOBIAN_STEP = 1e-6  # [rad] 수치 미분 간격
# 기울기를 지킬 때 조금씩 생기는 어긋남(한 걸음마다 선형 근사 오차)을 되돌리는 이득과 상한
PITCH_HOLD_GAIN = 1.0  # [1/s]
PITCH_HOLD_MAX = 0.05  # [rad/s]
TCP_ZERO = (0.0, 0.0, 0.0, 0.0)
KEEPOUT_VALUES = 6  # 금지 상자 하나의 매개변수 수: x_min, x_max, y_min, y_max, z_min, z_max
KEEPOUT_NONE = [0.0] * KEEPOUT_VALUES  # tcp_keepout 기본값: 부피 0 상자 하나 = 상자 없음


def check_params(v_linear: float, v_pitch: float, min_z: float, min_radius: float) -> str:
    """매개변수 검사. 문제가 있으면 사유, 없으면 빈 문자열."""
    if not 0.0 < v_linear <= V_LINEAR_ALLOWED:  # NaN 도 거부
        return (
            f"max_linear_velocity 는 0 보다 크고 {V_LINEAR_ALLOWED} m/s 이하여야 한다: {v_linear}"
        )
    if not 0.0 < v_pitch <= V_ALLOWED:
        return f"max_pitch_velocity 는 0 보다 크고 {V_ALLOWED} rad/s 이하여야 한다: {v_pitch}"
    if not math.isfinite(min_z):
        return f"tcp_min_z 는 유한한 값이어야 한다: {min_z}"
    if not 0.0 <= min_radius < math.inf:
        return f"tcp_min_radius 는 0 이상의 유한한 값이어야 한다: {min_radius}"
    return ""


@dataclass(frozen=True)
class Box:
    """TCP 가 들어가면 안 되는 축 정렬 상자, 팔 받침 기준 [m] (질문 24)."""

    lo: tuple[float, float, float]  # (x, y, z) 최소
    hi: tuple[float, float, float]  # (x, y, z) 최대


def keepout_from_params(values) -> tuple[tuple[Box, ...], str]:
    """tcp_keepout 매개변수 → 상자들. (상자들, 문제가 있으면 사유).

    값은 상자마다 [x_min, x_max, y_min, y_max, z_min, z_max] 를 이어 붙인 목록이다.
    부피가 0 인 상자(모두 0 등)는 빼므로 [0.0] * 6 은 '상자 없음'이다."""
    values = [float(v) for v in values]
    if len(values) % KEEPOUT_VALUES:
        return (), f"tcp_keepout 은 {KEEPOUT_VALUES}개씩이어야 한다: {len(values)}개"
    if not all(math.isfinite(v) for v in values):
        return (), f"tcp_keepout 은 유한한 값이어야 한다: {values}"
    boxes = []
    for i in range(0, len(values), KEEPOUT_VALUES):
        v = values[i : i + KEEPOUT_VALUES]
        lo, hi = (v[0], v[2], v[4]), (v[1], v[3], v[5])
        if any(a > b for a, b in zip(lo, hi, strict=True)):
            return (), f"tcp_keepout 상자 {i // KEEPOUT_VALUES + 1}: 최소가 최대보다 크다 {v}"
        if all(a < b for a, b in zip(lo, hi, strict=True)):
            boxes.append(Box(lo, hi))
    return tuple(boxes), ""


def describe_workspace(min_z: float, min_radius: float, keepout: tuple[Box, ...]) -> str:
    """시작할 때 남기는 작업 공간 설정 (작업대·차체 어느 설정인지 로그로 확인한다)."""
    boxes = ", ".join(
        "x {:.3f}~{:.3f} y {:.3f}~{:.3f} z {:.3f}~{:.3f}".format(
            *(v for pair in zip(b.lo, b.hi, strict=True) for v in pair)
        )
        for b in keepout
    )
    return (
        f"작업 공간: 높이 하한 {min_z} m, 축 거리 하한 {min_radius} m, "
        f"금지 상자 {len(keepout)}개 {boxes}"
    )


def inside_box(point, box: Box) -> bool:
    """점이 상자 안(면 위는 밖)인지."""
    return all(a < float(p) < b for p, a, b in zip(point, box.lo, box.hi, strict=True))


def _depth(point: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> float:
    """상자 안이면 가장 가까운 면까지 거리 (양수), 밖이면 0 이하."""
    return float(min(np.min(point - lo), np.min(hi - point)))


def box_scale(before, after, box: Box) -> float:
    """TCP 가 before → after 직선으로 갈 때 상자에 들어가지 않게 줄일 배율 (1 = 그대로).

    상자 면에서 WORKSPACE_SLACK 만큼 안쪽까지 간다 (높이 하한과 같은 여유). 면을 따라 가는 걸음은
    그대로다. 이미 그보다 안쪽이면 더 깊이(가장 가까운 면에서 더 멀리) 들어가는 걸음은 0,
    그 밖은 그대로."""
    lo = np.array(box.lo) + WORKSPACE_SLACK
    hi = np.array(box.hi) - WORKSPACE_SLACK
    start, end = np.asarray(before, dtype=float), np.asarray(after, dtype=float)
    depth = _depth(start, lo, hi)
    if depth > 0.0:
        return 0.0 if _depth(end, lo, hi) > depth else 1.0
    # 직선이 상자를 지나는 구간 [enter, leave] (걸음 비율 0~1). 축마다 두 면 사이에 있는 구간의 겹침
    enter, leave = 0.0, 1.0
    for a, d, low, high in zip(start, end - start, lo, hi, strict=True):
        if d == 0.0:
            if not low < a < high:
                return 1.0
            continue
        t1, t2 = (low - a) / d, (high - a) / d
        enter, leave = max(enter, min(t1, t2)), min(leave, max(t1, t2))
    return enter if enter < leave else 1.0


@dataclass(frozen=True)
class Chain:
    """arm_base_link → gripper_frame_link 관절 사슬."""

    # (부모 기준 고정 변환 4x4, 관절 이름, 회전축 3 또는 None(고정 관절)) 를 뿌리부터
    steps: tuple
    pan_origin: tuple[float, float]  # 베이스 회전축이 지나는 점 (x, y) [m]
    # 관절 1~4 가 모두 0 이고 베이스 회전도 0 일 때 팔이 뻗은 수평 방향 (단위 벡터)
    forward: tuple[float, float, float]


def chain_from_urdf(urdf_xml: str) -> tuple[Chain | None, str]:
    """URDF 문자열에서 사슬을 만든다. (사슬, 오류). 오류가 있으면 사슬은 None.

    URDF 가 XML 이 아니면 ParseError 를 그대로 올린다 (teleop_motion.urdf_limits 와 같음)."""
    by_child = {}
    for joint in ET.fromstring(urdf_xml).findall("joint"):  # ros2_control 의 joint 는 제외된다
        child = joint.find("child")
        if child is not None:
            by_child[child.get("link")] = joint
    steps = []
    link = TCP_LINK
    visited = set()
    while link != BASE_LINK:
        joint = by_child.get(link)
        if joint is None or link in visited:
            return None, f"URDF 에 {BASE_LINK} → {TCP_LINK} 사슬이 없다 ({link} 에서 끊기거나 돎)"
        visited.add(link)
        kind = joint.get("type")
        if kind not in ("fixed", "revolute", "continuous"):
            return None, f"{joint.get('name')}: 사슬에 쓸 수 없는 관절 종류 {kind}"
        axis = None
        if kind != "fixed":
            element = joint.find("axis")
            text = element.get("xyz") if element is not None else "1 0 0"  # URDF 기본 축
            vector = np.array([float(x) for x in text.split()])
            if vector.shape != (3,) or not np.linalg.norm(vector) > 1e-9:
                return None, f"{joint.get('name')}: 회전축이 잘못됐다 ({text})"
            axis = _unit(vector)
        steps.append((_origin(joint.find("origin")), joint.get("name"), axis))
        parent = joint.find("parent")
        link = parent.get("link") if parent is not None else None
    steps = tuple(reversed(steps))
    names = [name for _, name, axis in steps if axis is not None]
    missing = [joint for joint in ARM_JOINTS if joint not in names]
    if missing:
        return None, f"{BASE_LINK} → {TCP_LINK} 사슬에 관절이 없다: {missing}"
    m = np.eye(4)
    for fixed, name, _ in steps:
        m = m @ fixed
        if name == PAN_JOINT:
            break
    pan_origin = (float(m[0, 3]), float(m[1, 3]))
    reach = tcp_pose(Chain(steps, pan_origin, (1.0, 0.0, 0.0)), {})[:3, 3]
    flat = np.array([reach[0] - pan_origin[0], reach[1] - pan_origin[1], 0.0])
    if np.linalg.norm(flat) < 0.05:
        return None, "관절이 모두 0 일 때 TCP 가 베이스 회전축 위에 있어 앞 방향을 정할 수 없다"
    return Chain(steps, pan_origin, tuple(float(x) for x in _unit(flat))), ""


def tcp_pose(chain: Chain, q: Mapping[str, float]) -> np.ndarray:
    """팔 받침 기준 TCP 자세 4x4. q 에 없는 관절은 0 으로 본다."""
    m = np.eye(4)
    for fixed, name, axis in chain.steps:
        m = m @ fixed
        if axis is not None:
            m = m @ _rotation(axis, q.get(name, 0.0))
    return m


def heading(chain: Chain, q: Mapping[str, float]) -> np.ndarray:
    """팔이 서 있는 수직면의 앞 방향 (수평 단위 벡터). 베이스 회전만으로 정해진다."""
    pan_axis = _pan_axis(chain)
    return _rotation(pan_axis, q.get(PAN_JOINT, 0.0))[:3, :3] @ np.array(chain.forward)


def approach_frame(chain: Chain, q: Mapping[str, float]) -> np.ndarray:
    """접근 방향 좌표계 3x3 (열이 x 앞, y 왼쪽, z 위). 팔 받침 기준 (질문 11)."""
    approach = tcp_pose(chain, q)[:3, 2]
    left = _unit(np.cross(UP, heading(chain, q)))
    forward = _unit(approach - (approach @ left) * left)  # 팔의 수직면 안으로 (작은 옆 어긋남 제거)
    return np.column_stack((forward, left, np.cross(forward, left)))


def pitch(chain: Chain, q: Mapping[str, float]) -> float:
    """접근 기울기 [rad]. 0 = 수평으로 앞, + = 위로 들림. 수직(±π/2)을 지나도 이어진다."""
    approach = tcp_pose(chain, q)[:3, 2]
    return math.atan2(float(approach @ UP), float(approach @ heading(chain, q)))


@dataclass(frozen=True)
class TcpStep:
    velocities: tuple[float, float, float, float]  # 관절 1~4 속도 [rad/s], ARM_JOINTS 순서
    # 다음 주기에 지킬 기울기 [rad]. 기울기를 바꾸는 중이거나 멈춰 있으면 None
    # (움직이기 시작할 때 그때 기울기를 잡는다)
    pitch_ref: float | None


def joint_velocities(
    chain: Chain,
    q: Mapping[str, float],
    ratios,
    pitch_ref: float | None,
    v_linear: float,
    v_pitch: float,
    joint_cap: float,
) -> TcpStep:
    """TCP 비율 (x, y, z, pitch) → 관절 1~4 속도. q 는 지금 관절 목표 (측정값이 아니다)."""
    if all(r == 0.0 for r in ratios):
        return TcpStep(TCP_ZERO, None)
    frame = approach_frame(chain, q)
    task = task_vector(chain, q)
    linear = frame @ (np.array(ratios[:3], dtype=float) * v_linear)
    if ratios[3] != 0.0:
        pitch_rate, next_ref = ratios[3] * v_pitch, None
    else:
        next_ref = task[3] if pitch_ref is None else pitch_ref
        error = wrap_angle(next_ref - task[3])
        pitch_rate = min(max(PITCH_HOLD_GAIN * error, -PITCH_HOLD_MAX), PITCH_HOLD_MAX)
    weighted = TASK_WEIGHT @ task_jacobian(chain, q, task)
    wanted = TASK_WEIGHT @ np.array([*linear, pitch_rate])
    qdot = weighted.T @ np.linalg.solve(weighted @ weighted.T + DAMPING**2 * np.eye(4), wanted)
    if not np.all(np.isfinite(qdot)):
        return TcpStep(TCP_ZERO, None)
    peak = float(np.max(np.abs(qdot)))
    if peak > joint_cap:
        qdot = qdot * (joint_cap / peak)
    return TcpStep(tuple(float(v) for v in qdot), next_ref)


def workspace_scale(
    chain: Chain,
    q: Mapping[str, float],
    step: Mapping[str, float],
    min_z: float,
    min_radius: float,
    keepout: tuple[Box, ...] = (),
) -> tuple[float, tuple[str, ...]]:
    """관절 걸음 step [rad] 을 얼마나 줄여야 TCP 가 작업 공간 한계를 넘지 않는지.

    (배율 0~1, 걸린 한계 이름). 한계에서 WORKSPACE_SLACK 만큼 더 들어간 곳까지 간다. 이미 그보다
    안쪽이면 더 들어가는 걸음은 0, 나오는 걸음은 그대로다. 한 걸음 안에서는 선형으로 본다.
    금지 상자(keepout)는 box_scale 로 보고, 하나라도 걸리면 tcp_keepout 이다."""
    before = tcp_pose(chain, q)[:3, 3]
    after = tcp_pose(chain, {**q, **{j: q.get(j, 0.0) + d for j, d in step.items()}})[:3, 3]
    checks = (
        ("tcp_min_z", before[2], after[2], min_z),
        ("tcp_min_radius", axis_radius(chain, before), axis_radius(chain, after), min_radius),
    )
    scale = 1.0
    hit = []
    for name, now, then, limit in checks:
        floor = limit - WORKSPACE_SLACK
        if then >= floor or then >= now:
            continue
        scale = min(scale, max(0.0, (now - floor) / (now - then)))
        hit.append(name)
    box = min((box_scale(before, after, b) for b in keepout), default=1.0)
    if box < 1.0:
        scale = min(scale, box)
        hit.append("tcp_keepout")
    return scale, tuple(hit)


@dataclass(frozen=True)
class TcpLimits:
    """TCP 조작 한 주기에 쓰는 설정 (teleop_node 매개변수)."""

    v_linear: float  # [m/s] 비율 1 일 때 축마다 직선 속도
    v_pitch: float  # [rad/s] 비율 1 일 때 기울기 속도
    joint_cap: float  # [rad/s] 관절 속도 상한 (max_velocity)
    max_lead: float  # [rad] 목표가 측정 위치보다 앞설 수 있는 거리
    min_z: float  # [m] TCP 높이 하한
    min_radius: float  # [m] TCP 와 베이스 회전축 거리 하한
    dt: float  # [s] 제어 주기
    keepout: tuple[Box, ...] = ()  # TCP 금지 상자 (질문 24). 작업대에서는 없음


@dataclass(frozen=True)
class TcpAdvance:
    target: Mapping[str, float]  # 새 관절 1~4 목표 [rad]
    limited: tuple[str, ...]  # 걸린 관절과 작업 공간 한계 (TeleopState.limited)
    pitch_ref: float | None  # 다음 주기에 지킬 기울기


def advance_tcp(
    chain: Chain | None,
    target: Mapping[str, float],
    ratios,
    pitch_ref: float | None,
    measured: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    limits: TcpLimits,
) -> TcpAdvance:
    """TCP 비율 (x, y, z, pitch) 로 한 제어 주기만큼 관절 목표를 옮긴다 (teleop_node 가 부른다).

    순서: 지금 목표에서 IK → 관절 속도 상한(질문 14) → 작업 공간(질문 16) → 범위·앞섬(질문 15).
    뒤의 두 단계는 걸음 전체를 같은 비율로 줄이기만 하므로 끝단이 가던 방향은 그대로다.
    사슬이 없으면 움직이지 않고, 비율이 있으면 limited 에 tcp_unavailable 을 넣는다."""
    if chain is None:
        unavailable = ("tcp_unavailable",) if any(r != 0.0 for r in ratios) else ()
        return TcpAdvance(target, unavailable, None)
    q = dict(target)
    step = joint_velocities(
        chain, q, ratios, pitch_ref, limits.v_linear, limits.v_pitch, limits.joint_cap
    )
    pairs = zip(ARM_JOINTS, step.velocities, strict=True)
    delta = {joint: v * limits.dt for joint, v in pairs}
    scale, hit = workspace_scale(chain, q, delta, limits.min_z, limits.min_radius, limits.keepout)
    delta = {joint: d * scale for joint, d in delta.items()}
    new, limited = advance_coordinated(target, delta, measured, ranges, limits.max_lead)
    return TcpAdvance(new, limited + hit, step.pitch_ref)


def task_vector(chain: Chain, q: Mapping[str, float]) -> np.ndarray:
    """[x, y, z, 기울기] (팔 받침 기준 TCP 위치 [m], 접근 기울기 [rad])"""
    return np.array([*tcp_pose(chain, q)[:3, 3], pitch(chain, q)])


def task_jacobian(chain: Chain, q: Mapping[str, float], task: np.ndarray) -> np.ndarray:
    """task_vector 를 관절 1~4 로 수치 미분한 4x4."""
    jac = np.zeros((4, len(ARM_JOINTS)))
    for i, joint in enumerate(ARM_JOINTS):
        moved = task_vector(chain, {**q, joint: q.get(joint, 0.0) + JACOBIAN_STEP})
        diff = moved - task
        diff[3] = wrap_angle(diff[3])
        jac[:, i] = diff / JACOBIAN_STEP
    return jac


def axis_radius(chain: Chain, point) -> float:
    """점과 베이스 회전축 사이 수평 거리 [m] (팔 받침 기준 점)."""
    return math.hypot(point[0] - chain.pan_origin[0], point[1] - chain.pan_origin[1])


def _pan_axis(chain: Chain) -> np.ndarray:
    """베이스 회전 관절의 축 (팔 받침 기준)."""
    m = np.eye(4)
    for fixed, name, axis in chain.steps:
        m = m @ fixed
        if name == PAN_JOINT:
            return m[:3, :3] @ axis
    raise ValueError(f"사슬에 {PAN_JOINT} 가 없다")  # chain_from_urdf 가 먼저 막는다


def wrap_angle(angle: float) -> float:
    """[-π, π) 로 감는다."""
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def _unit(v: np.ndarray) -> np.ndarray:
    return v / np.linalg.norm(v)


def _origin(element) -> np.ndarray:
    """URDF <origin xyz rpy> → 4x4. 없으면 단위 행렬."""
    m = np.eye(4)
    if element is None:
        return m
    x, y, z = (float(v) for v in (element.get("xyz") or "0 0 0").split())
    roll, pitch_, yaw = (float(v) for v in (element.get("rpy") or "0 0 0").split())
    cr, sr = math.cos(roll), math.sin(roll)
    cp, sp = math.cos(pitch_), math.sin(pitch_)
    cy, sy = math.cos(yaw), math.sin(yaw)
    m[:3, :3] = [
        [cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
        [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
        [-sp, cp * sr, cp * cr],
    ]
    m[:3, 3] = (x, y, z)
    return m


def _rotation(axis: np.ndarray, angle: float) -> np.ndarray:
    """축-각 회전 4x4 (로드리게스)."""
    x, y, z = axis
    k = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
    m = np.eye(4)
    m[:3, :3] = np.eye(3) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)
    return m
