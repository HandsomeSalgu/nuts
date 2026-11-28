"""속도 비율 → 관절 목표 (ROS 없이 테스트한다). teleop_node.py 가 쓴다.

안전 코드다 (팔 명령의 속도와 크기). 고치면 MR 에 리뷰어 2명을 지정한다.
README 설계 기록 질문 1·4·5·10 (2026-11-09 HW 결정):
- 제어 주기마다 목표 += 비율 × 최대 속도 × 주기. 비율 1 일 때 속도는 모든 관절 V_MAX (질문 4-1).
- 목표는 관절 범위(URDF 범위와 설정으로 좁힌 범위가 겹치는 구간) 안에 둔다 (질문 5-2).
  이미 범위 밖인 관절은 안으로 끌어당기지 않고 더 밖으로만 못 가게 한다 (relay 와 같은 규칙).
- 목표가 측정 위치보다 MAX_LEAD 넘게 앞서게 되면 그 관절은 더 나아가지 않는다 (질문 4-3).
  팔이 막히거나 서보가 못 따라와도 목표가 멀리 달아나지 않는다.
  측정 위치 쪽으로 돌아오는 것은 늘 된다.
- 제어기 전송은 joint_target_relay 가 한다 (질문 0). 도달 시간은 relay 의 min_duration 이다.
함수는 받은 값을 고치지 않고 새 값을 돌려준다.
"""

import math
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from types import MappingProxyType

# TeleopCommand.joint 순서. 관절 5(wrist_roll, 주축)는 질문 6 을 정할 때까지 목표를 내지 않는다
ARM_JOINTS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex")
V_MAX = 0.3  # [rad/s] 비율 1 일 때 관절 속도 (질문 4-1)
MAX_LEAD = 0.1  # [rad] 목표가 측정 위치보다 앞설 수 있는 거리 (질문 4-3)
# [rad] 손을 뗄 때 목표가 측정 위치보다 이만큼 넘게 떨어져 있으면 측정 위치로 당긴다 (질문 10).
# 평소 따라가는 차이(약 0.02 rad, 중력 처짐 포함)보다 크게 둔다.
# 작으면 손을 뗄 때마다 팔이 내려앉는다
RELEASE_LEAD = 0.05
# 서보 자체 속도 한계(so101_real.ros2_control.xacro goal_velocity 300 step/s = 0.46 rad/s)보다
# 낮아야 한다. 넘으면 목표가 팔보다 계속 앞서 나간다
V_ALLOWED = 0.45


def check_params(v_max: float, max_lead: float) -> str:
    """매개변수 검사. 문제가 있으면 사유, 없으면 빈 문자열."""
    if not 0.0 < v_max <= V_ALLOWED:  # NaN 도 거부
        return f"max_velocity 는 0 보다 크고 {V_ALLOWED} rad/s 이하여야 한다: {v_max}"
    if not 0.0 < max_lead < math.inf:
        return f"max_lead 는 0 보다 큰 유한한 값이어야 한다: {max_lead}"
    return ""


def urdf_limits(urdf_xml: str) -> dict[str, tuple[float, float]]:
    """URDF 문자열에서 ARM_JOINTS 의 (lower, upper) [rad]. lower·upper 가 있는 revolute 관절만."""
    out = {}
    for joint in ET.fromstring(urdf_xml).iter("joint"):
        name = joint.get("name")
        limit = joint.find("limit")
        if name not in ARM_JOINTS or joint.get("type") != "revolute" or limit is None:
            continue
        lower, upper = limit.get("lower"), limit.get("upper")
        if lower is not None and upper is not None:
            out[name] = (float(lower), float(upper))
    return out


def effective_ranges(
    urdf: Mapping[str, tuple[float, float]], joint_min, joint_max
) -> tuple[dict[str, tuple[float, float]], str]:
    """URDF 범위와 설정(joint_min, joint_max: ARM_JOINTS 순서 4개)이 겹치는 구간. (범위, 오류).

    설정은 URDF 범위를 좁히기만 한다 (넓힐 수 없다). 오류가 있으면 범위는 빈 dict 다."""
    if len(joint_min) != len(ARM_JOINTS) or len(joint_max) != len(ARM_JOINTS):
        return {}, f"joint_min, joint_max 는 관절 {len(ARM_JOINTS)}개 값이어야 한다"
    ranges = {}
    for joint, narrow_lo, narrow_hi in zip(ARM_JOINTS, joint_min, joint_max, strict=True):
        if joint not in urdf:
            return {}, f"URDF 에 {joint} 범위가 없다"
        if math.isnan(narrow_lo) or math.isnan(narrow_hi):
            return {}, f"{joint} 의 joint_min/joint_max 가 NaN 이다"
        lo, hi = max(urdf[joint][0], narrow_lo), min(urdf[joint][1], narrow_hi)
        if not lo < hi:
            return {}, f"{joint} 범위가 비었다: [{lo}, {hi}]"
        ranges[joint] = (lo, hi)
    return ranges, ""


def released_joints(previous_ratios, ratios) -> tuple[str, ...]:
    """비율이 0 이 아니다가 0 이 된 관절 (손을 뗌, 끊김으로 멈춤 포함). 순서는 ARM_JOINTS."""
    pairs = zip(ARM_JOINTS, previous_ratios, ratios, strict=True)
    return tuple(joint for joint, before, now in pairs if before != 0.0 and now == 0.0)


def release(
    target: Mapping[str, float],
    measured: Mapping[str, float],
    joints,
    threshold: float = RELEASE_LEAD,
) -> Mapping[str, float]:
    """손을 뗀 관절의 목표가 측정 위치에서 threshold 넘게 떨어져 있으면 측정 위치로 당긴다.

    막힌 팔이 손을 뗀 뒤에도 장애물을 계속 밀지 않게 한다 (질문 10, 2026-11-09 HW 결정).
    손을 뗀 순간에만 부르므로, 가만히 있는 팔을 밀어도 목표는 따라가지 않는다.
    측정값이 없거나 유한하지 않은 관절은 그대로 둔다."""
    new = dict(target)
    for joint in joints:
        now = measured.get(joint)
        if now is not None and math.isfinite(now) and abs(new[joint] - now) > threshold:
            new[joint] = float(now)
    return MappingProxyType(new)


def advance(
    target: Mapping[str, float],
    ratios,
    measured: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    dt: float,
    v_max: float,
    max_lead: float,
) -> tuple[Mapping[str, float], tuple[str, ...]]:
    """한 제어 주기만큼 목표를 옮긴다. (새 목표, 범위 끝·앞섬 제한·측정값 없음으로 멈춘 관절).

    ratios 는 ARM_JOINTS 순서의 비율 4개. 측정값이나 범위가 없는 관절은 움직이지 않는다."""
    new = {}
    limited = []
    for joint, ratio in zip(ARM_JOINTS, ratios, strict=True):
        current = target[joint]
        new[joint] = current
        if ratio == 0.0:
            continue
        now, bounds = measured.get(joint), ranges.get(joint)
        if now is None or not math.isfinite(now) or bounds is None:
            limited.append(joint)
            continue
        # 이미 범위 밖이면 그 자리까지 넓힌다: 안으로 끌어당기지 않고 더 밖으로만 못 가게 한다
        lo, hi = min(bounds[0], current), max(bounds[1], current)
        proposed = current + ratio * v_max * dt
        clamped = min(max(proposed, lo), hi)
        lead = abs(clamped - now)
        if lead > max_lead and lead > abs(current - now):
            limited.append(joint)
            continue
        new[joint] = clamped
        if clamped != proposed:
            limited.append(joint)
    return MappingProxyType(new), tuple(limited)


def advance_coordinated(
    target: Mapping[str, float],
    step: Mapping[str, float],
    measured: Mapping[str, float],
    ranges: Mapping[str, tuple[float, float]],
    max_lead: float,
) -> tuple[Mapping[str, float], tuple[str, ...]]:
    """관절 1~4 를 함께 옮긴다 (TCP 조작). (새 목표, 범위 끝·앞섬 제한·측정값 없음에 걸린 관절).

    step 은 관절 → 이번 주기 변화량 [rad]. 한 관절이라도 범위 끝이나 앞섬 제한에 걸리면 모든 관절의
    걸음을 같은 비율로 줄인다. 끝단이 가던 방향에서 벗어나지 않고, 걸린 쪽으로는 전체가 멈춘다
    (질문 15, 2026-11-10 HW 결정). 범위·앞섬 규칙은 advance 와 같다: 이미 범위 밖이면 더 밖으로만
    못 가고, 측정 위치 쪽으로 돌아오는 것은 늘 된다.
    움직여야 하는 관절의 측정값이나 범위가 없으면 아무 관절도 옮기지 않는다."""
    scale = 1.0
    limited = []
    for joint in ARM_JOINTS:
        delta = step.get(joint, 0.0)
        if delta == 0.0:
            continue
        current = target[joint]
        now, bounds = measured.get(joint), ranges.get(joint)
        if now is None or not math.isfinite(now) or bounds is None or not math.isfinite(delta):
            scale = 0.0
            limited.append(joint)
            continue
        lo, hi = min(bounds[0], current), max(bounds[1], current)
        if delta > 0.0:
            room = min(hi - current, now + max_lead - current)
        else:
            room = min(current - lo, current - (now - max_lead))
        allowed = max(0.0, room) / abs(delta)
        if allowed < 1.0:
            limited.append(joint)
            scale = min(scale, allowed)
    if scale == 0.0:  # 0 × NaN 이 목표에 들어가지 않게 그대로 돌려준다
        return MappingProxyType(dict(target)), tuple(limited)
    new = {joint: target[joint] + scale * step.get(joint, 0.0) for joint in ARM_JOINTS}
    return MappingProxyType(new), tuple(limited)
