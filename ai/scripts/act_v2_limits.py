"""ACT v2 실행 스크립트(act_v2_rosbridge_trial.py)의 안전 규칙.

torch·ROS 없이 테스트한다.

정책이 낸 관절 목표를 팔에 보내기 전에 여기서 자른다. 로봇 쪽 joint_target_relay 도 범위를 자르고
측정 위치에서 0.2 rad 넘게 먼 목표를 버리지만(-167 질문 9), 그 전에 여기서 더 작게 자른다.
"""

import math

# TeleopCommand.joint 순서 = 데이터셋 observation.state / action 순서 (convert.py --act-v1)
ARM_JOINTS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex")

# 시연 시작 자세 [rad]. mm_teleop keyboard_jog.HOME_POSE, frontend jog.ts HOME_POSE 와 같은 값
HOME_POSE = (-0.0123, -1.2548, 0.925, 1.3039)

# URDF 관절 범위 [rad] (teleop_node 로그 '관절 범위', 11/16) 에서 MARGIN 만큼 안쪽까지만 보낸다
URDF_LIMITS = {
    "shoulder_pan": (-1.920, 1.920),
    "shoulder_lift": (-1.745, 1.745),
    "elbow_flex": (-1.690, 1.690),
    "wrist_flex": (-1.658, 1.658),
}
MARGIN = 0.05  # [rad] 약 3°
# 관절별 여유 [rad]. wrist_flex 만 0.01 (약 0.6°): 11/17 터치 이동(above)으로 볼트 위에서
# 수직으로 선 시연 끝 자세가 wrist_flex 1.62~1.658 이라 0.05 면 끝 정렬이 1~3° 모자란다.
# 범위 자체는 로봇 쪽 joint_target_relay 가 한 번 더 자른다.
MARGINS = {name: MARGIN for name in URDF_LIMITS} | {"wrist_flex": 0.01}

START_TOL = 0.05  # [rad] 시작할 때 시작 자세와 관절마다 이만큼 안이어야 한다 (약 3°)
# [rad] 한 프레임(1/30 s)에 보내는 목표가 바뀌는 최대 폭 (약 3°, v1 MAX_STEP 과 같음)
MAX_STEP = 0.05
MAX_LEAD = 0.1  # [rad] 목표가 측정 위치보다 앞설 수 있는 최대 폭 (teleop_node max_lead 와 같음)
MAX_JOINT_AGE = 0.3  # [s] 관절 측정값이 이보다 오래되면 멈춘다
MAX_IMAGE_AGE = 0.5  # [s] 영상이 이보다 오래되면 멈춘다


def start_errors(measured, home=HOME_POSE, tol=START_TOL):
    """시작 자세에서 tol 넘게 벗어난 관절 [(이름, 차이 rad)].

    측정값이 없는 관절도 넣는다 (차이 nan)."""
    out = []
    for name, goal in zip(ARM_JOINTS, home, strict=True):
        now = measured.get(name)
        if now is None or not math.isfinite(now):
            out.append((name, math.nan))
        elif abs(now - goal) > tol:
            out.append((name, now - goal))
    return out


def limit_target(action, measured, previous):
    """정책 목표(관절 4개 rad) → 보낼 목표와 잘린 관절 수.

    1) previous(지난번에 보낸 목표)에서 MAX_STEP 넘게 바뀌지 않게
    2) measured(지금 측정 위치)에서 MAX_LEAD 넘게 앞서지 않게
    3) URDF 범위에서 MARGINS(관절별) 안쪽으로
    순서대로 자른다. 값이 nan 이면 지난 목표를 그대로 둔다."""
    out, clipped = [], 0
    for i, name in enumerate(ARM_JOINTS):
        want = float(action[i])
        prev = float(previous[i])
        now = float(measured[name])
        if not math.isfinite(want):
            out.append(prev)
            clipped += 1
            continue
        target = min(max(want, prev - MAX_STEP), prev + MAX_STEP)
        target = min(max(target, now - MAX_LEAD), now + MAX_LEAD)
        low, high = URDF_LIMITS[name]
        margin = MARGINS[name]
        target = min(max(target, low + margin), high - margin)
        clipped += not math.isclose(target, want, abs_tol=1e-9)
        out.append(target)
    return out, clipped


def stale(now, joint_time, image_times):
    """멈출 이유 (빈 문자열이면 괜찮음). image_times = {카메라: 받은 시각 [s]}."""
    if joint_time is None or now - joint_time > MAX_JOINT_AGE:
        return "관절 측정값 끊김"
    for camera, t in image_times.items():
        if t is None or now - t > MAX_IMAGE_AGE:
            return f"{camera} 영상 끊김"
    return ""
