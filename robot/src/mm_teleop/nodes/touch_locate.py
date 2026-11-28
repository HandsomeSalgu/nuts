"""손목 카메라 화소 → 팔 받침 기준 점, 갈 수 있는지, 공구가 향한 곳 (ROS 없이 테스트한다).

touch_target.py 가 쓴다 (-68). 팔을 움직이지 않는다 (읽기만, 안전 코드 아님).
README 설계 기록 질문 20~22 (2026-11-10~11 HW 결정):
- 깊이는 색 영상에 맞춘(aligned) 깊이 영상이라 색 영상 화소 (u, v) 를 그대로 쓴다 (질문 21).
  (u, v) 둘레 WINDOW×WINDOW 화소 중 유효한 깊이의 중앙값이 거리다.
- 거부: 유효 화소가 MIN_VALID_FRACTION 미만, 거리가 MIN_DEPTH~MAX_DEPTH 밖 (D405 최소 7 cm),
  깊이 퍼짐(유효 깊이의 10~90 백분위 차)이 MAX_SPREAD 초과 (모서리·구멍 테두리), 팔이 움직이는 중.
- 화소 → 카메라 좌표는 핀홀 모형 (camera_info K, 왜곡은 무시. 화소 중심이 정수 좌표).
  카메라 → 팔 받침은 관절 값으로 URDF(CAD)에서 구한다 (touch_target 이 TF 로 받는다).
  작업대에서 두 단계로 재서 확인한다 (질문 22).
- 갈 수 있는지: 목표 TCP (teleop_point.goal_position, 점 바로 위) 가 작업 공간 한계 안이고, 지금
  자세에서 시작한 반복 IK 가 관절 범위 안에서 위치와 수직 기울기(APPROACH_PITCH, 질문 25)를 맞추면
  갈 수 있다.
  가는 길(직선)이 한계에 걸리는지는 보지 않는다 (움직일 때 teleop_node 가 limited 로 알린다).
- 공구가 향한 곳 (질문 19 의 화면 십자): 공구 축(TCP 에서 접근 방향)을 영상에 투영하고, 축 위 점이
  처음으로 깊이 영상의 표면 뒤로 들어가는 곳을 표면과 만나는 곳으로 본다.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
import teleop_ik as ik
import teleop_point as tp
from teleop_motion import ARM_JOINTS

# /teleop/locate 거부 사유 (TeleopLocate.srv reason)
NOT_READY = "NOT_READY"  # 깊이 영상·camera_info 를 아직 못 받았거나 형식을 모름
STALE_IMAGE = "STALE_IMAGE"  # 마지막 깊이 영상이 MAX_IMAGE_AGE 보다 오래됨
OUT_OF_IMAGE = "OUT_OF_IMAGE"  # (u, v) 가 영상 밖
NO_DEPTH = "NO_DEPTH"  # 유효한 깊이 화소가 모자람
TOO_NEAR = "TOO_NEAR"  # MIN_DEPTH 보다 가까움
TOO_FAR = "TOO_FAR"  # MAX_DEPTH 보다 멂
NOT_FLAT = "NOT_FLAT"  # 깊이가 고르지 않음 (모서리, 구멍 테두리)
NO_JOINT_STATE = "NO_JOINT_STATE"  # 관절 측정값이 그동안 이어지지 않음
ARM_MOVING = "ARM_MOVING"  # 영상을 찍을 때 팔이 움직이고 있었음
NO_TRANSFORM = "NO_TRANSFORM"  # 카메라 → 팔 받침 변환(TF)이 없음
# 못 가는 사유 (TeleopLocate.srv unreachable)
NO_CHAIN = "NO_CHAIN"  # URDF 의 관절 범위·TCP 사슬을 아직 못 읽음
TCP_MIN_Z = "TCP_MIN_Z"  # 목표 TCP 가 높이 하한 아래
TCP_KEEPOUT = "TCP_KEEPOUT"  # 목표 TCP 가 금지 상자(차체·장착물) 안 (질문 24)
TCP_MIN_RADIUS = "TCP_MIN_RADIUS"  # 목표 TCP 가 베이스 회전축에 너무 가까움
JOINT_RANGE = "JOINT_RANGE"  # 관절 범위 안에서 목표에 못 감
OUT_OF_REACH = "OUT_OF_REACH"  # 팔이 닿지 않음

WINDOW = 7  # [px] 거리를 재는 정사각형 한 변 (질문 21)
MIN_VALID_FRACTION = 0.5
MIN_DEPTH = 0.07  # [m] D405 최소 거리
MAX_DEPTH = 0.50  # [m]
MAX_SPREAD = 0.01  # [m]
SPREAD_PERCENTILES = (10.0, 90.0)  # 튀는 화소 몇 개로 거부하지 않게 양 끝 10 % 는 뺀다
DEPTH_UNIT_16U = 0.001  # [m] 16UC1 한 눈금 (REP 118. realsense2_camera 는 mm 로 낸다)
MAX_IMAGE_AGE = 0.5  # [s]
# [s] 깊이 영상을 받기 이만큼 전부터 지금까지 팔이 서 있어야 한다. 사람이 본 화면 영상은
# 깊이 영상보다 늦게 도착하므로 그 지연까지 덮는다
MOTION_WINDOW = 0.5
# [rad] 그동안 관절마다 움직인 폭(최대 − 최소) 상한. 0.02 rad/s × 0.5 s (질문 21).
# 순간 속도는 서보 한 눈금(0.0015 rad) 떨림에도 0.02 rad/s 를 넘으므로 폭으로 본다
MAX_MOTION = 0.01
# [s] 마지막 관절 측정값이 이보다 오래되면 측정이 끊긴 것으로 본다. 0.1 이었는데 차체 위에서
# 머리 카메라까지 켜니 Pi 가 바빠 관절값 처리가 0.1 s 넘게 밀려 NO_JOINT_STATE 로 계속 거부됐다
# (11/16 실물, -185).
# 팔이 멈춘 뒤 정지 화면에서 점을 고르는 쓰임이고 움직임은 MOTION_WINDOW 동안 따로 보므로,
# MOTION_WINDOW·MAX_IMAGE_AGE 와 같은 0.5 s 로 둔다
MAX_STATE_GAP = 0.5

REACH_ITERATIONS = 100  # 갈 수 있는지 볼 때 반복 IK 횟수 상한
REACH_STEP = 0.2  # [rad] 반복 한 번에 관절이 움직이는 상한
REACH_POSITION_TOLERANCE = 0.002  # [m]
REACH_PITCH_TOLERANCE = 0.02  # [rad] 약 1.1°
# [rad] 못 갈 때 사유를 가르려고 관절 범위를 이만큼 넓혀 다시 풀어 본다 (닿으면 JOINT_RANGE)
FREE_RANGE = (-math.pi, math.pi)

AIM_MAX = 0.30  # [m] TCP 앞 이 거리까지 공구 축을 본다
AIM_STEP = 0.005  # [m]
AIM_WINDOW = 3  # [px] 축 위 점의 표면 깊이를 재는 정사각형 한 변
MIN_PROJECT_Z = 0.01  # [m] 카메라 앞 이보다 가까운 점은 투영하지 않는다


def depth_image(encoding: str, width: int, height: int, step: int, data, bigendian: bool):
    """sensor_msgs/Image 깊이 → 깊이 [m] 배열 (height × width, 유효하지 않은 화소는 NaN).

    16UC1 (mm, 0 = 없음) 과 32FC1 (m) 만 읽는다. 형식이 다르거나 크기가 맞지 않으면 None."""
    kinds = {"16UC1": ("u2", DEPTH_UNIT_16U), "32FC1": ("f4", 1.0)}
    if encoding not in kinds or width <= 0 or height <= 0:
        return None
    code, unit = kinds[encoding]
    dtype = np.dtype(code).newbyteorder(">" if bigendian else "<")
    if step < width * dtype.itemsize or step % dtype.itemsize or len(data) < step * height:
        return None
    rows = np.frombuffer(data, dtype=dtype, count=step * height // dtype.itemsize)
    depth = rows.reshape(height, step // dtype.itemsize)[:, :width].astype(np.float64) * unit
    depth[~(np.isfinite(depth) & (depth > 0.0))] = np.nan
    return depth


@dataclass(frozen=True)
class DepthSample:
    depth: float  # [m] 유효 깊이의 중앙값. 유효 화소가 없으면 NaN
    valid_fraction: float  # 정사각형 안 유효 화소 비율 (영상 밖 화소는 무효로 센다)
    spread: float  # [m] 유효 깊이의 10~90 백분위 차


def sample_depth(depth: np.ndarray, u: float, v: float, window: int = WINDOW) -> DepthSample | None:
    """(u, v) 둘레 window × window 화소의 깊이. (u, v) 가 영상 밖이면 None."""
    if not (math.isfinite(u) and math.isfinite(v)):
        return None
    height, width = depth.shape
    col, row = math.floor(u + 0.5), math.floor(v + 0.5)
    if not (0 <= col < width and 0 <= row < height):
        return None
    half = window // 2
    patch = depth[max(0, row - half) : row + half + 1, max(0, col - half) : col + half + 1]
    valid = patch[np.isfinite(patch)]
    fraction = valid.size / (window * window)
    if valid.size == 0:
        return DepthSample(math.nan, 0.0, math.nan)
    low, high = np.percentile(valid, SPREAD_PERCENTILES)
    return DepthSample(float(np.median(valid)), fraction, float(high - low))


def depth_problem(sample: DepthSample) -> str:
    """거리를 믿을 수 없는 사유 (질문 21). 믿을 수 있으면 빈 문자열."""
    if sample.valid_fraction < MIN_VALID_FRACTION:
        return NO_DEPTH
    if sample.depth < MIN_DEPTH:
        return TOO_NEAR
    if sample.depth > MAX_DEPTH:
        return TOO_FAR
    if sample.spread > MAX_SPREAD:
        return NOT_FLAT
    return ""


def deproject(u: float, v: float, z: float, k: Sequence[float]) -> np.ndarray:
    """화소 (u, v) 와 광축 방향 거리 z [m] → 카메라 광학 좌표 (x 오른쪽, y 아래, z 앞) [m].

    k 는 camera_info K (3x3 을 행 순서로 9개)."""
    fx, cx, fy, cy = k[0], k[2], k[4], k[5]
    return np.array([(u - cx) * z / fx, (v - cy) * z / fy, z])


def project(p, k: Sequence[float]) -> tuple[float, float]:
    """카메라 광학 좌표 점 → 화소 (u, v). p 의 z 는 0 보다 커야 한다."""
    return k[0] * p[0] / p[2] + k[2], k[4] * p[1] / p[2] + k[5]


def pixel_point(depth: np.ndarray, k: Sequence[float], u: float, v: float):
    """(거부 사유, 카메라 광학 좌표 점 또는 None, 거리 [m]). 사유가 빈 문자열이면 점을 찾았다."""
    sample = sample_depth(depth, u, v)
    if sample is None:
        return OUT_OF_IMAGE, None, math.nan
    problem = depth_problem(sample)
    if problem:
        return problem, None, sample.depth
    return "", deproject(u, v, sample.depth, k), sample.depth


def matrix(translation, quaternion) -> np.ndarray:
    """TF 변환 (이동 x, y, z 와 사원수 x, y, z, w) → 4x4."""
    x, y, z, w = (float(c) for c in quaternion)
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    m = np.eye(4)
    m[:3, :3] = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    m[:3, 3] = [float(c) for c in translation]
    return m


def transform(m: np.ndarray, p) -> np.ndarray:
    return m[:3, :3] @ np.asarray(p, dtype=float) + m[:3, 3]


def joint_motion(
    history: Sequence[tuple[float, Mapping[str, float]]], start: float, now: float
) -> float | None:
    """start ~ now [s] 동안 관절 1~4 마다 움직인 폭(최대 − 최소) 중 가장 큰 값 [rad].

    history 는 (받은 시각 [s], 관절 → 위치 [rad]) 를 시간 순서로. start 직전 값도 넣어 start 의
    위치로 본다. 측정이 start 전부터 now − MAX_STATE_GAP 뒤까지 이어지지 않거나 관절이 빠지면
    None."""
    if not history or history[0][0] > start or history[-1][0] < now - MAX_STATE_GAP:
        return None
    first = max(i for i, (t, _) in enumerate(history) if t <= start)
    window = [positions for _, positions in history[first:]]
    widest = 0.0
    for joint in ARM_JOINTS:
        values = [positions[joint] for positions in window if joint in positions]
        if len(values) < len(window):
            return None
        widest = max(widest, max(values) - min(values))
    return widest


@dataclass(frozen=True)
class Reach:
    reachable: bool
    reason: str  # 못 가는 사유. 갈 수 있으면 빈 문자열
    goal: np.ndarray | None  # 목표 TCP 위치 [m]. 정하지 못하면 None
    # above: 목표 위치에서 공구를 수직까지 숙일 수 있는지 (아니면 걸린 곳에서 멈춘다). 그 밖은 None
    vertical: bool | None = None


def check_reach(
    chain: ik.Chain | None,
    q: Mapping[str, float],
    point,
    ranges: Mapping[str, tuple[float, float]] | None,
    min_z: float,
    min_radius: float,
    standoff: float,
    keepout: tuple[ik.Box, ...] = (),
    approach: str = tp.VERTICAL,
    forward: float = 0.0,
) -> Reach:
    """터치한 점에 갈 수 있는지. approach 가 vertical 이면 점 바로 위 목표 TCP 에 공구를 수직으로
    세워 (질문 25), keep 이면 지금 기울기를 지키며 점 앞 목표 TCP 로 (11/11, 질문 19).
    above 이면 점 바로 위 목표 TCP 에 지금 기울기로 서거나, 수직으로 설 수 있으면 갈 수 있다.
    거기서 수직까지 숙일 수 있는지는 Reach.vertical 로 따로 알린다 (못 숙여도 갈 수는 있다).
    forward 는 point_forward (vertical/above 의 목표를 앞으로 미는 보정, teleop_point 와 같음).

    q 는 지금 관절 측정값이고 IK 를 여기서 시작한다 (지금 자세에서 이어지는 해)."""
    if chain is None or ranges is None:
        return Reach(False, NO_CHAIN, None)
    if approach == tp.KEEP:
        pitch = ik.pitch(chain, q)
        goal = tp.front_goal(chain, point, pitch, standoff)
        if goal is None:
            return Reach(False, TCP_MIN_RADIUS, None)
    elif approach == tp.ABOVE:
        pitch = ik.pitch(chain, q)
        goal = tp.goal_position(tp.shift_forward(chain, point, forward), standoff)
    else:
        pitch = tp.APPROACH_PITCH
        goal = tp.goal_position(tp.shift_forward(chain, point, forward), standoff)
    if goal[2] < min_z:
        return Reach(False, TCP_MIN_Z, goal)
    if ik.axis_radius(chain, goal) < min_radius:
        return Reach(False, TCP_MIN_RADIUS, goal)
    if any(ik.inside_box(goal, box) for box in keepout):
        return Reach(False, TCP_KEEPOUT, goal)
    arrived, converged = solve_pose(chain, q, goal, pitch, ranges)
    if approach == tp.ABOVE:
        # 지금 기울기로 서거나, 못 서면 가면서 숙여 수직으로 서면 갈 수 있다 (teleop_point above)
        start = arrived if converged else q
        _, tilted = solve_pose(chain, start, goal, tp.APPROACH_PITCH, ranges)
        if converged or tilted:
            return Reach(True, "", goal, tilted)
        pitch = tp.APPROACH_PITCH  # 아래 사유 가르기는 끝 자세(수직) 기준
    elif converged:
        return Reach(True, "", goal)
    # 범위를 풀면 닿는지로 사유를 가른다 (리뷰 보완: 범위 끝에서 시작한 관절 때문에
    # 닿지 않는 점을 JOINT_RANGE 로 알리지 않게)
    free = {joint: FREE_RANGE for joint in ARM_JOINTS}
    _, free_converged = solve_pose(chain, q, goal, pitch, free)
    return Reach(False, JOINT_RANGE if free_converged else OUT_OF_REACH, goal)


def solve_pose(
    chain: ik.Chain,
    q: Mapping[str, float],
    goal: np.ndarray,
    pitch: float,
    ranges: Mapping[str, tuple[float, float]],
) -> tuple[dict[str, float], bool]:
    """TCP 위치 goal 과 기울기 pitch 를 맞추는 관절 1~4 값 (반복 감쇠 최소제곱, 범위 안에서).

    (마지막 관절 값, 맞췄는지). q 에서 시작하므로 지금 자세에서 이어지는 해를 찾는다."""
    current = {j: min(max(q[j], ranges[j][0]), ranges[j][1]) for j in ARM_JOINTS}
    for _ in range(REACH_ITERATIONS):
        task = ik.task_vector(chain, current)
        error = np.array([*(goal - task[:3]), ik.wrap_angle(pitch - task[3])])
        if (
            np.linalg.norm(error[:3]) <= REACH_POSITION_TOLERANCE
            and abs(error[3]) <= REACH_PITCH_TOLERANCE
        ):
            return current, True
        jac = ik.task_jacobian(chain, current, task)
        step = jac.T @ np.linalg.solve(jac @ jac.T + ik.DAMPING**2 * np.eye(4), error)
        if not np.all(np.isfinite(step)):
            break
        peak = float(np.max(np.abs(step)))
        if peak > REACH_STEP:
            step = step * (REACH_STEP / peak)
        current = {
            j: min(max(current[j] + float(d), ranges[j][0]), ranges[j][1])
            for j, d in zip(ARM_JOINTS, step, strict=True)
        }
    return current, False


@dataclass(frozen=True)
class Aim:
    axis: tuple[
        tuple[float, float], ...
    ]  # 영상 안에 드는 공구 축 위 점들의 화소 (u, v), TCP 쪽부터
    hit: (
        tuple[float, float, float] | None
    )  # (u, v, TCP 에서 표면까지 축 방향 거리 [m]). 못 찾으면 None


def aim(origin, direction, k: Sequence[float], depth: np.ndarray, min_distance: float = 0.0) -> Aim:
    """공구 축을 깊이 영상에 비춘다. origin 은 카메라 광학 좌표의 TCP 위치, direction 은 접근 방향.

    TCP 에서 min_distance [m] 보다 가까운 곳은 표면으로 보지 않는다 (공구 자신이 영상에 비치면
    그만큼 띄운다. 작업대에서 확인)."""
    height, width = depth.shape
    origin = np.asarray(origin, dtype=float)
    direction = np.asarray(direction, dtype=float)
    axis = []
    hit = None
    for s in np.arange(0.0, AIM_MAX + AIM_STEP / 2, AIM_STEP):
        p = origin + s * direction
        if p[2] < MIN_PROJECT_Z:
            continue
        u, v = project(p, k)
        if not (-0.5 <= u < width - 0.5 and -0.5 <= v < height - 0.5):
            continue
        axis.append((float(u), float(v)))
        if hit is not None or s < min_distance:
            continue
        surface = sample_depth(depth, u, v, AIM_WINDOW)
        if surface is not None and math.isfinite(surface.depth) and p[2] >= surface.depth:
            hit = (float(u), float(v), float(s))
    return Aim(tuple(axis), hit)
