"""명령 끊김 처리(데드맨)와 명령 검사 (ROS 없이 테스트한다). teleop_node.py 가 쓴다 (-167).

안전 코드다 (통신 끊김 시 정지). 고치면 MR 에 리뷰어 2명을 지정한다.
README 설계 기록 질문 3 (2026-11-09 HW 결정):
- 마지막 명령을 받은 뒤 T_HOLD 가 지나면 멈춘다 (holding). 세션은 그대로다.
- 멈춘 뒤에는 모든 값이 0 인 명령을 한 번 받아야 다시 움직인다 (재무장). 세션을 시작한 직후도 같다.
- T_SESSION 이 지나면 세션을 끝낸다 (명세 SESSION_TIMEOUT).
- 형식이 틀린 명령(명세 T-10)은 정지로 처리하고 무장도 푼다.

시각은 노드의 단조 시계 [s] 다. 함수는 상태를 고치지 않고 새 값을 돌려준다.
비율을 관절 목표로 바꾸는 부분은 여기에 없다 (질문 4 이후).
터치 이동(SPACE_POINT, -68 README 질문 18~23)도 같은 끊김 처리를 받는다. 빠르기가 0 이면 0 명령이다.
"""

import dataclasses
import math
from dataclasses import dataclass

T_HOLD = 0.25  # [s] 이보다 오래 명령이 없으면 멈춘다 (질문 3-1)
T_SESSION = 5.0  # [s] 이보다 오래 명령이 없으면 세션을 끝낸다 (질문 3-3)

SPACE_JOINT = 0  # mm_interfaces/TeleopCommand.SPACE_JOINT
SPACE_TCP = 1  # mm_interfaces/TeleopCommand.SPACE_TCP (README 질문 11~17)
SPACE_POINT = 2  # mm_interfaces/TeleopCommand.SPACE_POINT (터치 이동, README 질문 18~23)
SPINDLE_VALUES = (-1, 0, 1)
ZERO4 = (0.0, 0.0, 0.0, 0.0)
ZERO3 = (0.0, 0.0, 0.0)
# [m] 터치한 점 좌표 절댓값 상한. 팔이 닿는 거리(약 0.4 m)보다 넉넉하다. 엉뚱한 값만 거른다
POINT_LIMIT = 1.0


@dataclass(frozen=True)
class Motion:
    """적용할 명령: 관절 1~4 속도 비율 [-1, 1], TCP 비율 (x, y, z, pitch), 또는 터치한 점과
    다가가는 빠르기 비율 [0, 1] 중 하나와 주축 방향."""

    joint: tuple[float, float, float, float] = ZERO4
    spindle: int = 0
    space: int = SPACE_JOINT
    tcp: tuple[float, float, float, float] = ZERO4
    point: tuple[float, float, float] = ZERO3  # [m] 팔 받침 기준 (SPACE_POINT 만)
    speed: float = 0.0  # SPACE_POINT 만

    @property
    def is_zero(self) -> bool:
        moving = (*self.joint, *self.tcp, self.speed)
        return self.spindle == 0 and all(r == 0.0 for r in moving)

    @property
    def drive(self) -> tuple[float, float, float, float]:
        """관절 1~4 마다 움직이라는 명령이 있는지 (0 이 아니면 있음). 손을 뗀 관절을 찾는 데 쓴다.

        TCP·터치 이동 명령은 관절 4개를 함께 움직이므로, 움직이라는 값이 하나라도 있으면 4개 모두
        움직인다고 본다."""
        if self.space == SPACE_TCP:
            return (1.0,) * 4 if any(v != 0.0 for v in self.tcp) else ZERO4
        if self.space == SPACE_POINT:
            return (1.0,) * 4 if self.speed != 0.0 else ZERO4
        return self.joint


STOP = Motion()


def parse(space: int, joint, tcp, spindle: int, point=ZERO3, speed: float = 0.0) -> Motion | None:
    """TeleopCommand 필드를 검사한다. 형식이 틀리면 None (명세 4.2, T-10).

    틀린 경우: 관절·TCP·점 공간이 아님, 값 개수가 틀림 (joint·tcp 4개, point 3개),
    관절·TCP 공간에서 쓰는 값이 유한하지 않거나 [-1, 1] 밖, 점 공간에서 점이 유한하지 않거나
    POINT_LIMIT 밖, 빠르기가 [0, 1] 밖, 그 공간에서 쓰지 않는 값이 0 이 아님,
    주축이 -1·0·1 이 아님."""
    joint = tuple(float(r) for r in joint)
    tcp = tuple(float(v) for v in tcp)
    point = tuple(float(p) for p in point)
    speed = float(speed)
    if space not in (SPACE_JOINT, SPACE_TCP, SPACE_POINT):
        return None
    if len(joint) != 4 or len(tcp) != 4 or len(point) != 3:
        return None
    if space == SPACE_POINT:
        if not math.isfinite(speed) or not 0.0 <= speed <= 1.0:
            return None
        if not all(math.isfinite(p) and abs(p) <= POINT_LIMIT for p in point):
            return None
        unused = (*joint, *tcp)
    else:
        used, unused = (joint, tcp) if space == SPACE_JOINT else (tcp, joint)
        if not all(math.isfinite(r) and -1.0 <= r <= 1.0 for r in used):
            return None
        unused = (*unused, *point, speed)
    if any(v != 0.0 for v in unused):  # NaN 도 여기서 걸린다
        return None
    if spindle not in SPINDLE_VALUES:
        return None
    return Motion(joint, int(spindle), int(space), tcp, point, speed)


@dataclass(frozen=True)
class Deadman:
    last_rx: float  # 마지막으로 명령을 받은 시각. 처음엔 세션 시작 시각 [s]
    armed: bool = False  # 0 명령을 받으면 True. 끊기거나 형식이 틀린 명령이 오면 False
    holding: bool = False  # T_HOLD 넘게 끊겨 멈춘 상태 (명세 state.teleop.holding)
    command: Motion = STOP  # 마지막으로 받은 올바른 명령


def begin(now: float) -> Deadman:
    """세션 시작. 0 명령을 받기 전까지는 움직이지 않는다."""
    return Deadman(last_rx=now)


def receive(state: Deadman, motion: Motion | None, now: float) -> Deadman:
    """받아들인 명령 하나 (세션·번호 검사는 teleop_session.accept 가 먼저 한다).

    motion 이 None 이면 형식이 틀린 명령이다: 정지하고 무장을 푼다.
    명령이 오면 holding 은 풀리지만, 무장이 풀려 있으면 0 명령이 올 때까지 움직이지 않는다."""
    if motion is None:
        return Deadman(last_rx=now)
    return Deadman(last_rx=now, armed=state.armed or motion.is_zero, command=motion)


def step(state: Deadman, now: float, tick_gap: float = 0.0) -> tuple[Deadman, Motion, bool]:
    """제어 주기마다 부른다. (새 상태, 지금 적용할 명령, 세션을 끝낼지).

    tick_gap 은 지난 주기와의 간격 [s]. 주기 자체가 T_HOLD 넘게 밀렸으면(실행기 멈춤) 그동안
    받은 명령의 '받은 시각'을 믿을 수 없으므로 끊긴 것과 똑같이 멈춘다 (리뷰 보완, 2026-11-09)."""
    age = now - state.last_rx
    if age > T_HOLD or tick_gap > T_HOLD:
        held = dataclasses.replace(state, armed=False, holding=True, command=STOP)
        return held, STOP, age > T_SESSION
    return state, (state.command if state.armed else STOP), False
