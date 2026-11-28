"""관절 목표 입구의 순수 로직 (ROS 없이 테스트한다). joint_target_relay.py 가 쓴다.

조종 클라이언트는 /teleop/joint_target (sensor_msgs/JointState, rad) 하나로 관절 목표를 보낸다.
일부 관절만 보내도 된다. 나머지는 마지막 목표(처음엔 /joint_states 측정값)를 유지한다.
여기의 범위 맞춤은 URDF 범위 밖 목표로 JTC 가 거부하지 않게 하는 용도다.
실물 팔 경로의 속도·범위 제한과 끊김 시 정지는 담당자가 정한다 (-160 설명). 실물 구성(real)은
지금 mock 하드웨어로만 띄운다 (robot_moveit_config/launch/teleop_real.launch.py).
"""

import math
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

ARM_4 = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex")
# 제어기 → 관절. 구성마다 ros2_controllers*.yaml 과 같아야 한다
PROFILES = {
    # Isaac 안 ros2_control (robot_moveit_config/config/ros2_controllers.yaml)
    "sim": {
        "arm_controller": (*ARM_4, "wrist_roll"),
        "gripper_controller": ("gripper",),
    },
    # 실물 팔 (ros2_controllers_real.yaml): 서보 5개, 6번 없음. 5번(렌치)은 회전 모드라
    # 속도 명령 인터페이스를 쓰는 JTC 를 따로 둔다 (위치 목표는 같고 제어기가 속도로 따라간다)
    "real": {
        "arm_controller": ARM_4,
        "wrench_controller": ("wrist_roll",),
    },
}
GROUPS = PROFILES["sim"]
ALL_JOINTS = tuple(j for joints in GROUPS.values() for j in joints)


def all_joints(groups: dict) -> tuple:
    return tuple(j for joints in groups.values() for j in joints)


# Servo 출력에서 빼는 관절. 5번(wrist_roll, 렌치)은 조종 페이지의 조이기·풀기만 목표를 보낸다.
# Servo 는 팔 그룹 전체(1~5번)를 내므로, 그대로 넘기면 TCP 만 움직여도 롤 목표가 함께 나간다.
# 실물 5번은 여러 바퀴 이어 붙인 위치(범위 ±20바퀴)라, Servo 가 낸 롤 값
# (측정값과 다른 바퀴, 범위로 자른 값)이 목표가 되면 렌치가 거꾸로 돌 수 있다 (-172 와 맞춘 내용)
SERVO_EXCLUDED = ("wrist_roll",)


def without_joints(names, positions, excluded=SERVO_EXCLUDED):
    """excluded 관절을 뺀 (names, positions)."""
    kept = [(n, p) for n, p in zip(names, positions, strict=False) if n not in excluded]
    return [n for n, _ in kept], [p for _, p in kept]


def limits_from_urdf(urdf_xml: str, joints=ALL_JOINTS) -> dict:
    """URDF 문자열에서 관절별 (lower, upper) [rad]. continuous 등 범위가 없으면 빠진다."""
    out = {}
    for joint in ET.fromstring(urdf_xml).iter("joint"):
        name = joint.get("name")
        limit = joint.find("limit")
        if name in joints and limit is not None and joint.get("type") == "revolute":
            out[name] = (float(limit.get("lower")), float(limit.get("upper")))
    return out


@dataclass
class Update:
    """목표 하나를 반영한 결과. groups 는 이번에 다시 보내야 할 제어기 → 관절 목표 [rad]."""

    groups: dict = field(default_factory=dict)
    clamped: list = field(default_factory=list)  # 범위 밖이라 끝값으로 맞춘 관절
    error: str = ""


class JointTargetCore:
    def __init__(
        self,
        limits: dict,
        max_velocity: float,
        min_duration: float,
        groups=None,
        max_jump: float = math.inf,
    ):
        self.limits = limits
        self.max_velocity = max_velocity  # [rad/s] 이동 시간 계산용
        self.min_duration = min_duration  # [s]
        # [rad] 범위로 자른 목표가 측정 위치에서 이보다 멀면 목표 전체를 버린다. 실물 안전망
        # (질문 9, HW 결정): 잘못된 발행자의 먼 목표로 팔이 한 번에 크게 움직이지
        # 않게 한다. inf 면 검사하지 않는다 (시뮬. go_ready 가 일부러 먼 목표를 보낸다)
        self.max_jump = max_jump
        self.groups = dict(groups or GROUPS)  # 제어기 → 관절
        self.joints = all_joints(self.groups)
        self.target = {}  # 관절 → 마지막 목표 [rad]

    @property
    def ready(self) -> bool:
        return all(j in self.target for j in self.joints)

    def seed(self, names, positions):
        """측정값으로 아직 목표가 없는 관절을 채운다 (시작 시 제자리 유지)."""
        for name, pos in zip(names, positions, strict=False):
            if name in self.joints and name not in self.target and math.isfinite(pos):
                self.target[name] = float(pos)

    def apply(self, names, positions, measured=None) -> Update:
        """클라이언트 목표 하나. 메시지 전체를 검사하고 문제가 있으면 아무것도 바꾸지 않는다.

        measured(관절 → 측정 위치)가 이미 범위 밖이면 그쪽 끝을 측정값까지 넓힌다.
        범위 끝으로 자른 목표가 관절을 범위 안쪽으로 끌어당기지 않게 하려는 것이다
        (실물 5번 렌치가 범위 밖에서 목표를 받으면 거꾸로 돈다).
        더 밖으로 가는 목표는 여전히 측정값에서 멈춘다."""
        if len(names) != len(positions):
            return Update(error=f"name {len(names)}개, position {len(positions)}개로 다름")
        if not names:
            return Update(error="관절이 없음")
        unknown = [n for n in names if n not in self.joints]
        if unknown:
            return Update(error=f"모르는 관절: {unknown}")
        if len(set(names)) != len(names):
            return Update(error="같은 관절이 두 번 있음")
        bad = [n for n, p in zip(names, positions, strict=True) if not math.isfinite(p)]
        if bad:
            return Update(error=f"숫자가 아닌 값: {bad}")
        if not self.ready:
            return Update(error="아직 /joint_states 를 받지 못함")

        upd = Update()
        goals = {}
        for name, pos in zip(names, positions, strict=True):
            lo, hi = self.limits.get(name, (-math.inf, math.inf))
            now = (measured or {}).get(name)
            if now is not None and math.isfinite(now):
                lo, hi = min(lo, now), max(hi, now)
            if not lo <= pos <= hi:
                upd.clamped.append(name)
                pos = min(max(pos, lo), hi)
            goals[name] = float(pos)
        far = self._too_far(goals, measured or {})
        if far:
            return Update(error=f"측정 위치에서 너무 먼 목표 (> {self.max_jump} rad): {far}")
        self.target.update(goals)
        for group, joints in self.groups.items():
            if any(n in joints for n in names):
                upd.groups[group] = [self.target[j] for j in joints]
        return upd

    def _too_far(self, goals: dict, measured: dict) -> list:
        """max_jump 을 넘거나 측정값이 없어 거리를 잴 수 없는 관절."""
        if math.isinf(self.max_jump):
            return []
        far = []
        for name, goal in goals.items():
            now = measured.get(name)
            if now is None or not math.isfinite(now) or abs(goal - now) > self.max_jump:
                far.append(name)
        return far

    def duration(self, current: dict, goal: dict) -> float:
        """현재 측정값에서 목표까지 max_velocity 로 가는 시간 [s] (min_duration 이상)."""
        dist = max((abs(goal[j] - current[j]) for j in goal if j in current), default=0.0)
        return max(self.min_duration, dist / self.max_velocity)
