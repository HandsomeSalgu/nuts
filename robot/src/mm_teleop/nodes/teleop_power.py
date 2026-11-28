"""첫 조종 세션 시작 때 팔을 켜는 순서 (ROS 없이 테스트한다). teleop_node.py 가 쓴다 (-207).

⚠️ 안전 로직 (사람 검토 대상): 실물 조종(teleop_real.launch.py hardware:=real input:=joint)은
팔 하드웨어(ros2_control 부품 So101Arm)를 토크 없이(inactive) 띄우고, 관절 제어기도 꺼 둔 채로 둔다
(11/17 HW 결정: 부팅·launch 때 끔, 세션 시작 때 켬). 첫 /teleop/start 가
  1) 부품을 켠다 (inactive → active). 드라이버(so101_hardware on_activate)가 지금 자세를 목표로 잡고
     토크를 켠다. 범위를 조금 넘은 관절은 0.2 rad/s 로 끌어온다
  2) 관절 제어기를 켠다. 제어기는 켜질 때 지금 자세를 잡는다
  3) 켠 뒤의 관절 측정값을 받고 나서 세션을 시작한다 (시작 자세가 토크가 켜진 뒤의 자세가 된다)
세션이 끝나도 끄지 않는다 (끄면 팔이 떨어진다). 끄는 것은 launch 를 끝낼 때뿐이다
(ros2_control 이 부품을 끄고 드라이버가 토크를 끈다, 지금과 같음).

⚠️ 오류 난 팔 다시 붙이기 (11/17 임시 조치, rejoin): 서보 USB 가 허브에서 잠깐 빠지면 드라이버가
읽기 오류를 내고 부품이 unconfigured 로 빠진다. controller_manager 가 그 부품을 쓰는 제어기
(joint_state_broadcaster 포함)를 끄고, 드라이버 on_error 는 토크를 그대로 둔다
(서보는 마지막 목표에 선다).
teleop_node 가 팔 관절 측정값이 끊긴 것을 보면
  1) 세션이 있으면 끝낸다 (관절 제어기가 꺼져 조종이 되지 않는다)
  2) 부품을 다시 설정한다 (unconfigured → inactive). 토크는 건드리지 않는다
     (드라이버 on_configure 는 서보 설정이 다를 때만 토크를 끄고 쓴다. 한 번 쓴 뒤로는 같다)
  3) joint_state_broadcaster 를 다시 켠다 (모든 인터페이스를 내는 설정이라 켜질 때 있던 부품만 낸다)
다음 세션 시작이 plan 대로 팔을 다시 켠다. Pi 가 서보 전원보다 먼저 켜진 경우도 같은 길로 붙는다.

함수는 상태를 고치지 않고 할 일만 돌려준다. 서비스 호출은 teleop_node 가 한다.
"""

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

# ros2_control 의 lifecycle 상태 이름
# (ListHardwareComponents 의 state.label, ListControllers 의 state)
ACTIVE = "active"
INACTIVE = "inactive"
UNCONFIGURED = "unconfigured"

# [s] 켜기 전체에 쓰는 시간 상한. 조종 화면·키보드의 서비스 응답 대기
# (5 s, rosbridge.ts CALL_TIMEOUT_MS, teleop_keyboard.py CALL_TIMEOUT)보다 짧아야 거부 사유가 닿는다
POWER_TIMEOUT = 4.0
# [s] 켠 뒤 관절 측정값을 기다리며 다시 보는 간격 (/joint_states 는 50 Hz)
POLL_PERIOD = 0.02
# 실물 관절 제어기 (ros2_controllers_real.yaml). 부품 So101Arm 의 명령 인터페이스를 쓰는 것
CONTROLLERS = ("arm_controller", "wrench_controller")
# 팔을 다시 붙인 뒤 다시 켜는 제어기 (/joint_states)
BROADCASTER = "joint_state_broadcaster"
# [s] 다시 붙이기: 팔 관절 측정값을 보는 주기. 측정값이 STALE_AFTER 넘게 끊기면 부품 상태를 본다
WATCH_PERIOD = 2.0
STALE_AFTER = 1.0


@dataclass(frozen=True)
class PowerPlan:
    activate_hardware: bool  # 부품을 켠다 (inactive → active, 토크 켬)
    controllers: tuple[str, ...]  # 켤 제어기 (이미 켜진 것은 뺀다)
    error: str = ""  # 비어 있지 않으면 아무것도 켜지 않고 세션을 거부한다

    @property
    def nothing_to_do(self) -> bool:
        return not self.error and not self.activate_hardware and not self.controllers


@dataclass(frozen=True)
class RejoinPlan:
    end_session: bool = False  # 세션을 끝낸다 (부품이 켜져 있지 않다)
    configure: bool = False  # 부품을 다시 설정한다 (unconfigured → inactive, 토크는 그대로)
    restart: tuple[str, ...] = ()  # 켜기 전에 끌 제어기 (켜져 있는 broadcaster 를 다시 켤 때)
    activate: tuple[str, ...] = ()  # 켤 제어기
    error: str = ""  # 비어 있지 않으면 부품·제어기는 건드리지 않는다 (end_session 은 따른다)


def check_params(component: str, controllers: Iterable[str]) -> str:
    """teleop_node 매개변수 hardware_component·activate_controllers 검사. 문제가 없으면 ""."""
    names = tuple(controllers)
    if component and not names:
        return "hardware_component 를 켜려면 activate_controllers 가 하나 이상 있어야 한다"
    if any(not name for name in names):
        return f"activate_controllers 에 빈 이름이 있다: {list(names)}"
    return ""


def plan(
    component: str,
    hardware_states: Mapping[str, str],
    controllers: Iterable[str],
    controller_states: Mapping[str, str],
) -> PowerPlan:
    """지금 상태(부품 이름 → 상태, 제어기 이름 → 상태)에서 무엇을 켤지 정한다.

    부품이 이미 켜져 있으면(두 번째 세션부터) 부품은 건드리지 않는다. 꺼져 있던 제어기만 켠다.
    부품이 없거나 unconfigured·finalized(드라이버 오류 뒤 등)면 켜지 않는다: 다시 띄워야 한다."""
    state = hardware_states.get(component)
    if state is None:
        return PowerPlan(False, (), f"하드웨어 부품 {component} 이 없음")
    if state not in (ACTIVE, INACTIVE):
        return PowerPlan(
            False, (), f"하드웨어 부품 {component} 이 {state} 상태 (launch 를 다시 띄워야 함)"
        )
    to_activate = []
    for name in controllers:
        controller = controller_states.get(name)
        if controller is None:
            return PowerPlan(False, (), f"제어기 {name} 이 없음")
        if controller not in (ACTIVE, INACTIVE):
            return PowerPlan(False, (), f"제어기 {name} 이 {controller} 상태")
        if controller == INACTIVE:
            to_activate.append(name)
    return PowerPlan(state == INACTIVE, tuple(to_activate))


def fresh_since(
    samples: Mapping[str, tuple[float, float]], joints: Iterable[str], since: float
) -> bool:
    """관절 → (위치, 받은 시각) 에서 joints 모두가 since 뒤에 받은 유한한 값인가."""
    for joint in joints:
        sample = samples.get(joint)
        if sample is None:
            return False
        position, received = sample
        if not (received > since and math.isfinite(position)):
            return False
    return True


def rejoin(
    component: str,
    hardware_states: Mapping[str, str],
    controller_states: Mapping[str, str],
    session_active: bool,
) -> RejoinPlan:
    """팔 관절 측정값이 끊겼을 때 할 일.

    부품이 unconfigured 면 다시 설정한다. 그리고 broadcaster 를 켠다 (켜져 있으면 껐다 켠다:
    부품 없이 켜진 broadcaster 는 팔 관절을 내지 않는다). 부팅 중 spawner 와 겹치지 않게 하는 것은
    teleop_node 가 한다 (/joint_states 를 받은 뒤에만 부른다).
    finalized 등은 launch 를 다시 띄워야 한다."""
    state = hardware_states.get(component)
    end_session = session_active and state != ACTIVE
    if state is None:
        return RejoinPlan(end_session, error=f"하드웨어 부품 {component} 이 없음")
    if state not in (ACTIVE, INACTIVE, UNCONFIGURED):
        error = f"하드웨어 부품 {component} 이 {state} 상태 (launch 를 다시 띄워야 함)"
        return RejoinPlan(end_session, error=error)
    broadcaster = controller_states.get(BROADCASTER)
    if broadcaster not in (ACTIVE, INACTIVE):
        return RejoinPlan(end_session, error=f"제어기 {BROADCASTER} 이 {broadcaster} 상태")
    restart = (BROADCASTER,) if broadcaster == ACTIVE else ()
    return RejoinPlan(end_session, state == UNCONFIGURED, restart, (BROADCASTER,))
