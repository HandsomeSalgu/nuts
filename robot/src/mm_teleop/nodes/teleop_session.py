"""원격 조작 세션 규칙 (ROS 없이 테스트한다). teleop_node.py 가 쓴다.

명세 Docs/spec/teleop-protocol.md 4.1(teleopStart·teleopEnd)과 4.2(sessionId·seq)를 따른다.
세션은 /teleop/start 부터 /teleop/end 까지다 (README 설계 기록 질문 2).
세션 밖 명령, 다른 세션의 명령, 마지막으로 받은 번호 이하의 명령은 버린다.

함수는 세션을 고치지 않고 새 값을 돌려준다. 세션이 없으면(IDLE) None 이다.
팔을 움직이는 규칙(비율 → 관절 목표, 끊김 처리, 속도 상한)은 여기에 없다 (질문 3 이후).
"""

import dataclasses
import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

# 시작 자세를 잡는 관절: 실물 팔 제어기(ros2_controllers_real.yaml)의 관절 1~5
JOINTS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll")
# 관절 측정값을 믿는 시간 [s]. 이보다 오래된 값으로는 세션을 시작하지 않고(첫 목표가 옛 자세가 되면
# 시작하자마자 팔이 그쪽으로 끌려간다) 목표도 옮기지 않는다 (teleop_motion.advance).
# /joint_states 는 제어 주기(50 Hz)로 오므로 메시지 5개분이다.
# 서보 자체 속도(0.46 rad/s)로도 이 동안 0.046 rad 만 간다
MAX_STATE_AGE = 0.1

# 거부 사유. 앞의 넷은 명세 4.1 의 이름이다. 명세의 STOPPED·FAULT 와 '지시 실행 중'인 NOT_IDLE 은
# 로봇 모드를 아는 쪽(나중의 로봇 에이전트)이 정한다. 이 노드는 세션만 안다
NOT_IDLE = "NOT_IDLE"
DRIVER_NOT_READY = "DRIVER_NOT_READY"
NOT_TELEOP = "NOT_TELEOP"
SESSION_MISMATCH = "SESSION_MISMATCH"
# 명세에 없는 사유. 기본값("")으로 만든 명령이 세션에 붙지 않게 빈 세션 ID 를 막는다
EMPTY_SESSION_ID = "EMPTY_SESSION_ID"
# 명세에 없는 사유. 첫 세션 시작 때 팔(토크·관절 제어기)을 켜지 못했다
# (teleop_power.py). 자세한 까닭은 teleop_node 로그에 남는다
ARM_POWER_FAILED = "ARM_POWER_FAILED"
# 명령을 버린 사유 (기록용)
OLD_SEQ = "OLD_SEQ"
# teleop_node 가 스스로 세션을 끝낸 사유 (명세 4.4 TELEOP_ENDED reason, TeleopState.ended_reason)
SESSION_TIMEOUT = "SESSION_TIMEOUT"
ARM_LOST = "ARM_LOST"  # 팔이 오류로 빠짐 (-207 다시 붙이기)


def fresh_positions(samples: Mapping[str, tuple[float, float]], now: float) -> dict[str, float]:
    """관절 → (위치, 받은 시각) 에서 MAX_STATE_AGE 안에 받은 위치만 고른다 (관절마다 따로 본다)."""
    return {joint: pos for joint, (pos, at) in samples.items() if now - at <= MAX_STATE_AGE}


def oldest_age(samples: Mapping[str, tuple[float, float]], now: float) -> float:
    """JOINTS 중 가장 오래된 측정값의 나이 [s]. 하나라도 받은 적 없으면 inf."""
    return max(now - samples[joint][1] if joint in samples else math.inf for joint in JOINTS)


@dataclass(frozen=True)
class Session:
    session_id: str
    start_pose: Mapping[str, float]  # 시작할 때 측정한 관절 위치 [rad]. 첫 관절 목표가 된다
    last_seq: int = 0  # 마지막으로 받아들인 명령 번호


@dataclass(frozen=True)
class Reply:
    accepted: bool
    reason: str = ""


def start(
    session: Session | None,
    session_id: str,
    measured: Mapping[str, float],
    measured_age: float,
) -> tuple[Session | None, Reply]:
    """세션 시작. measured_age 는 마지막 측정값을 받은 뒤 지난 시간 [s] (받은 적 없으면 inf).

    같은 세션을 다시 시작하면 아무것도 바꾸지 않고 받아들인다 (QoS 1 중복)."""
    if not session_id:
        return session, Reply(False, EMPTY_SESSION_ID)
    if session is not None:
        if session.session_id == session_id:
            return session, Reply(True)
        return session, Reply(False, NOT_IDLE)
    if not measured_age <= MAX_STATE_AGE:  # NaN 도 거부
        return None, Reply(False, DRIVER_NOT_READY)
    pose = {joint: measured.get(joint) for joint in JOINTS}
    if not all(p is not None and math.isfinite(p) for p in pose.values()):
        return None, Reply(False, DRIVER_NOT_READY)
    start_pose = MappingProxyType({joint: float(p) for joint, p in pose.items()})
    return Session(session_id, start_pose), Reply(True)


def end(session: Session | None, session_id: str) -> tuple[Session | None, Reply]:
    """세션 끝. 다른 세션의 끝 요청은 거부한다."""
    if session is None:
        return None, Reply(False, NOT_TELEOP)
    if session.session_id != session_id:
        return session, Reply(False, SESSION_MISMATCH)
    return None, Reply(True)


def accept(session: Session | None, session_id: str, seq: int) -> tuple[Session | None, Reply]:
    """명령 하나를 받을지 정한다. 받으면 last_seq 를 올린 세션을 돌려준다."""
    if session is None:
        return None, Reply(False, NOT_TELEOP)
    if session.session_id != session_id:
        return session, Reply(False, SESSION_MISMATCH)
    if seq <= session.last_seq:
        return session, Reply(False, OLD_SEQ)
    return dataclasses.replace(session, last_seq=seq), Reply(True)
