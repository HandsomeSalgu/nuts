"""자동 시연 플래너의 순수 로직 (ROS 없이 테스트한다). auto_demo.py 가 쓴다.

- 계획된 관절 궤적을 일정 주기(30 Hz)의 관절 목표 열로 나눈다. 조종 클라이언트와 같은 입구
  (/teleop/joint_target)로 보내야 녹화기가 action(보낸 목표)을 남긴다
- 에피소드마다 바꿀 값(무작위화)을 뽑는다. 범위 기본값은 0 이라 끄면 매번 같은 시연이 된다
- 볼트 앞 대기 지점, 체결 흉내(wrist_roll 회전) 목표 열, 월드 → 차체 좌표 변환
"""

import bisect
import math
import random
from dataclasses import asdict, dataclass, field


def resample(points, rate: float):
    """[(t, [q...]), ...] (t 오름차순, 첫 t 는 0) → 1/rate 간격의 [(t, [q...])].

    구간 안은 선형 보간이다. 마지막 점은 간격이 맞지 않아도 꼭 넣는다 (목표에 정확히 닿게).
    """
    if not points:
        return []
    if rate <= 0:
        raise ValueError("rate 는 0 보다 커야 한다")
    times = [float(t) for t, _ in points]
    if any(b < a for a, b in zip(times, times[1:], strict=False)):
        raise ValueError("시각이 오름차순이 아니다")
    dt = 1.0 / rate
    end = times[-1]
    out = []
    i = 0
    while i * dt < end - 1e-9:
        t = i * dt
        k = max(bisect.bisect_right(times, t) - 1, 0)  # times[k] <= t < times[k+1]
        t0, t1 = times[k], times[k + 1]
        a = 0.0 if t1 <= t0 else (t - t0) / (t1 - t0)
        q0, q1 = points[k][1], points[k + 1][1]
        out.append((t, [x0 + a * (x1 - x0) for x0, x1 in zip(q0, q1, strict=True)]))
        i += 1
    out.append((end, list(points[-1][1])))
    return out


def ramp(start: float, delta: float, duration: float, rate: float):
    """start 에서 delta 만큼 duration 동안 부드럽게(코사인) 가는 [(t, 값)]. 체결 흉내 회전용."""
    n = max(1, int(math.ceil(duration * rate)))
    return [
        (i / rate if i < n else duration, start + delta * (1 - math.cos(math.pi * i / n)) / 2)
        for i in range(n + 1)
    ]


def clamp_turn(current: float, turn: float, bounds: tuple, margin: float = 0.05) -> float:
    """관절 범위 안에서 갈 수 있는 회전량. 시뮬 wrist_roll 은 범위가 있어 끝까지 못 돌 수 있다."""
    lo, hi = bounds[0] + margin, bounds[1] - margin
    return min(max(current + turn, lo), hi) - current


def standoff_point(target, approach, distance: float):
    """체결 지점에서 접근 방향 반대로 distance [m] 떨어진 점. approach 는 단위 벡터."""
    return tuple(target[i] - distance * approach[i] for i in range(3))


def unit(v):
    n = math.sqrt(sum(a * a for a in v))
    if n < 1e-9:
        raise ValueError("0 벡터")
    return tuple(a / n for a in v)


def world_to_base(base, point, vector):
    """base = (x, y, z, yaw) 월드 기준 차체 자세. 월드 점·방향 → 차체(base_footprint) 기준."""
    x, y, z, yaw = base
    c, s = math.cos(yaw), math.sin(yaw)
    dx, dy = point[0] - x, point[1] - y
    local = (c * dx + s * dy, -s * dx + c * dy, point[2] - z)
    vec = (c * vector[0] + s * vector[1], -s * vector[0] + c * vector[1], vector[2])
    return local, vec


def tilt(approach, yaw: float, pitch: float):
    """접근 방향을 수평(yaw)·수직(pitch) [rad] 만큼 기울인다 (차체 기준)."""
    ax, ay, az = approach
    c, s = math.cos(yaw), math.sin(yaw)
    ax, ay = c * ax - s * ay, s * ax + c * ay
    h = math.hypot(ax, ay)
    if h > 1e-9:
        el = math.atan2(az, h) + pitch
        return unit((ax / h * math.cos(el), ay / h * math.cos(el), math.sin(el)))
    return unit((ax, ay, az))


def wrap(a: float) -> float:
    """각도를 [-pi, pi) 로"""
    return (a + math.pi) % (2 * math.pi) - math.pi


def drive_cmd(
    pose,
    goal,
    pos_tol=0.005,
    yaw_tol=0.01,
    align=0.05,
    k_lin=1.5,
    k_ang=2.0,
    max_lin=0.05,
    max_ang=0.3,
    min_lin=0.01,
    min_ang=0.05,
):
    """차동 구동 차체를 goal (x, y, yaw) 로 되돌리는 속도 (v, w, 끝남).

    시뮬에서 팔을 움직이면 차체가 에피소드마다 약 1 mm 밀린다 (11/03 VM). 녹화 전에 정차 위치로
    되돌린다. 옆으로는 못 가므로 목표점 쪽으로 돌고(가까운 쪽: 앞 또는 뒤) → 직진
    → 목표 방향으로 돈다.
    min_lin·min_ang: 오차가 작을 때 P 제어 명령(0.01 rad/s 등)으로는 시뮬 차체가
    마찰로 아예 안 움직여
    끝나지 않았다 (11/03 VM). 그보다 큰 최소 속도로 보낸다.
    """

    def clip(v, lo, hi):
        return math.copysign(min(max(abs(v), lo), hi), v)

    dx, dy = goal[0] - pose[0], goal[1] - pose[1]
    dist = math.hypot(dx, dy)
    if dist > pos_tol:
        err = wrap(math.atan2(dy, dx) - pose[2])
        sign = 1.0
        if abs(err) > math.pi / 2:  # 뒤로 가는 게 가깝다
            err, sign = wrap(err - math.pi), -1.0
        if abs(err) > align:
            return 0.0, clip(k_ang * err, min_ang, max_ang), False
        w = max(-max_ang, min(max_ang, k_ang * err))  # 가면서 조금씩 방향 보정
        return sign * clip(k_lin * dist, min_lin, max_lin), w, False
    err = wrap(goal[2] - pose[2])
    if abs(err) > yaw_tol:
        return 0.0, clip(k_ang * err, min_ang, max_ang), False
    return 0.0, 0.0, True


@dataclass
class Ranges:
    """무작위화 범위. 각 값 v 는 [-v, v] 균등 분포 (0 이면 끔).

    형상(TCP·설비·볼트)이 정해지기 전이라 기본은 0 이다. 정차 위치(stop_*)는 녹화 전에 차체를 실제로
    몰아서 바꾼다. target_xyz·light_* 는 auto_demo scene:=true 일 때 Isaac 장면의 볼트·태양광도
    같이 바꾼다. scene:=false 면 target_xyz 는 팔 목표만 옮긴다."""

    start_joint: float = 0.0  # [rad] 시작 자세 관절별 흔들기
    target_xyz: tuple = (0.0, 0.0, 0.0)  # [m] 체결 지점 오프셋 (월드 기준)
    approach_yaw: float = 0.0  # [rad]
    approach_pitch: float = 0.0  # [rad]
    speed: float = 0.0  # 속도 배율 ± (기본 배율에 더한다)
    dwell: float = 0.0  # [s] 체결 흉내 시간 ±
    stop_xy: tuple = (0.0, 0.0)  # [m] 정차 위치 오프셋 (스폰 자세 기준 앞·왼쪽)
    stop_yaw: float = 0.0  # [rad]
    light_yaw: float = 0.0  # [rad] 태양광 방향 수평 회전 (월드 z 축)
    light_pitch: float = 0.0  # [rad] 태양광 기울기 (빛의 y 축)


@dataclass
class Sample:
    """에피소드 하나에서 뽑은 값. episode.json notes 로 남긴다."""

    seed: int
    start_offsets: list = field(default_factory=list)  # [rad] 관절별
    target_offset: tuple = (0.0, 0.0, 0.0)
    approach_yaw: float = 0.0
    approach_pitch: float = 0.0
    speed_scale: float = 0.3
    dwell: float = 2.0
    stop_offset: tuple = (0.0, 0.0, 0.0)  # (x, y, yaw) 스폰 자세 기준
    light: tuple = (0.0, 0.0)  # (yaw, pitch) [rad]

    def to_dict(self) -> dict:
        d = asdict(self)
        for k, v in d.items():
            if isinstance(v, float):
                d[k] = round(v, 5)
            elif isinstance(v, (list, tuple)):
                d[k] = [round(x, 5) for x in v]
        return d


def sample(seed: int, ranges: Ranges, n_joints: int, speed: float, dwell: float) -> Sample:
    """seed 가 같으면 같은 값 (재현용)."""
    rng = random.Random(seed)

    def u(v):
        return rng.uniform(-v, v) if v > 0 else 0.0

    return Sample(
        seed=seed,
        start_offsets=[u(ranges.start_joint) for _ in range(n_joints)],
        target_offset=tuple(u(v) for v in ranges.target_xyz),
        approach_yaw=u(ranges.approach_yaw),
        approach_pitch=u(ranges.approach_pitch),
        speed_scale=min(max(speed + u(ranges.speed), 0.05), 1.0),
        dwell=max(dwell + u(ranges.dwell), 0.0),
        stop_offset=(u(ranges.stop_xy[0]), u(ranges.stop_xy[1]), u(ranges.stop_yaw)),
        light=(u(ranges.light_yaw), u(ranges.light_pitch)),
    )


# ---- 장면 무작위화 (Isaac /set_entity_state 에 넘길 자세) ----
def qmul(a, b):
    """쿼터니언 곱 (x, y, z, w)."""
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    )


def axis_angle(axis, angle: float):
    """단위 축 axis 둘레 angle [rad] 회전 쿼터니언 (x, y, z, w)."""
    s = math.sin(angle / 2)
    return (axis[0] * s, axis[1] * s, axis[2] * s, math.cos(angle / 2))


def light_orientation(base_q, yaw: float, pitch: float):
    """빛의 원래 자세 base_q 를 월드 z 둘레 yaw, 빛 자신의 y 둘레 pitch 만큼 돌린 자세."""
    return qmul(axis_angle((0.0, 0.0, 1.0), yaw), qmul(base_q, axis_angle((0.0, 1.0, 0.0), pitch)))


def offset_position(position, offset):
    return tuple(p + o for p, o in zip(position, offset, strict=True))


def clamp_pose(q, bounds, margin: float = 0.05):
    """관절값을 범위 안으로 (끝에서 margin 만큼 띄운다)."""
    return [min(max(v, lo + margin), hi - margin) for v, (lo, hi) in zip(q, bounds, strict=True)]


# ---- 풀린 볼트 조이기 ----
def base_to_world(base, vector):
    """차체(base_footprint) 기준 방향 → 월드 방향. base = (x, y, z, yaw)."""
    c, s = math.cos(base[3]), math.sin(base[3])
    return (c * vector[0] - s * vector[1], s * vector[0] + c * vector[1], vector[2])


def quat_from_axes(x, y, z):
    """회전 행렬의 열(링크 x·y·z 축의 월드 방향) → 쿼터니언 (x, y, z, w)."""
    m = ((x[0], y[0], z[0]), (x[1], y[1], z[1]), (x[2], y[2], z[2]))
    tr = m[0][0] + m[1][1] + m[2][2]
    if tr > 0:
        s = 2 * math.sqrt(tr + 1)
        return ((m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, s / 4)
    i = max(range(3), key=lambda k: m[k][k])
    j, k = (i + 1) % 3, (i + 2) % 3
    s = 2 * math.sqrt(1 + m[i][i] - m[j][j] - m[k][k])
    q = [0.0, 0.0, 0.0, (m[k][j] - m[j][k]) / s]
    q[i] = s / 4
    q[j] = (m[j][i] + m[i][j]) / s
    q[k] = (m[k][i] + m[i][k]) / s
    return tuple(q)


def screw_orientation(approach, wing):
    """볼트(체결 대상 링크) 자세 (x, y, z, w). 링크 +x = approach(공구 방향),
    링크 +y = wing(비트 날개 방향)을 approach 에 수직으로 투영한 방향. 볼트 홈이 링크 y·z 축이라
    비트 날개와 홈이 맞는다 (십자라 90° 마다 같다)."""
    x = unit(approach)
    d = sum(a * b for a, b in zip(wing, x, strict=True))
    y = unit(tuple(w - d * a for w, a in zip(wing, x, strict=True)))
    z = (x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0])
    return quat_from_axes(x, y, z)


def screw_progress(turned: float, turn: float) -> float:
    """조인 비율 0~1. turn = 조일 전체 회전량 [rad],
    turned = 지금까지 돈 양 (같은 부호가 조이는 쪽)."""
    if abs(turn) < 1e-9:
        return 1.0
    return min(max(turned / turn, 0.0), 1.0)


def screw_path(q_start, q_end, turn: float, duration: float, rate: float):
    """조이기 관절 목표 열 [(t, q)]. 주축(q[4])은 turn 만큼 부드럽게(코사인) 돌고,
    나머지 관절은 같은 비율로 q_start → q_end (볼트가 내려가는 만큼 팔도 내려간다)."""
    out = []
    for t, v in ramp(q_start[4], turn, duration, rate):
        f = screw_progress(v - q_start[4], turn)
        q = [a + (b - a) * f for a, b in zip(q_start[:4], q_end[:4], strict=True)]
        out.append((t, q + [v]))
    return out
