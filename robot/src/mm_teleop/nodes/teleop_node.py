#!/usr/bin/env python3
"""관절·끝단(TCP)·터치 이동 원격 조작 노드 (-68). 안전 코드 (MR 에 리뷰어 2명).

  /teleop/start (mm_interfaces/TeleopStart), /teleop/end (TeleopEnd): 세션 시작·끝
  /teleop/command (mm_interfaces/TeleopCommand): 속도 비율 명령 (관절 1~4 또는 TCP x·y·z·기울기).
      세션 밖·다른 세션·지난 번호는 버린다. 형식이 틀리면 정지로 처리한다.
      TCP 는 공구 접근 방향 기준이고 IK 로 관절 속도를 구한다 (teleop_ik.py, README 질문 11~17).
      터치 이동(SPACE_POINT)은 터치한 점 바로 위로 공구를 수직으로 세워 TCP 조작과 같은 길로
      다가간다 (teleop_point.py, README 질문 18~26. 점은 touch_target.py 의 /teleop/locate 가 준다)
  /teleop/joint_target (sensor_msgs/JointState): 관절 1~4 목표 [rad]. 세션 동안 50 Hz 로 낸다.
      joint_target_relay 가 범위를 자르고 제어기로 넘긴다
  /teleop/state (mm_interfaces/TeleopState): 세션, holding, armed, limited, reached.
      세션이 없으면 스스로 끝낸 사유(ended_reason). 바뀔 때 바로, 그 밖에는 1 Hz
  /joint_states: 첫 목표(세션 시작 자세)와 앞섬 제한에 쓰는 측정값
  /robot_description: 관절 범위와 TCP 까지의 관절 사슬 (URDF). 읽기 전에는 세션을 시작하지 않는다

50 Hz 로 끊김을 보고(teleop_deadman.py, README 질문 3) 목표를 옮긴다(teleop_motion.py,
질문 4·5·10·15, TCP 는 teleop_ik.py 를 거쳐).
매개변수: max_velocity [rad/s] (비율 1 일 때 관절 속도, TCP 조작의 관절 속도 상한도 같음, 기본 0.3),
max_lead [rad] (기본 0.1), joint_min, joint_max [rad] (관절 1~4 순서 4개. URDF 범위를 더 좁힐 때만.
기본 ±inf = URDF 범위), max_linear_velocity [m/s] (TCP 비율 1, 기본 0.05),
max_pitch_velocity [rad/s] (기본 0.3), tcp_min_z [m] (기본 0.02), tcp_min_radius [m] (기본 0.10),
tcp_keepout [m] (TCP 금지 상자, 상자마다 x_min x_max y_min y_max z_min z_max,
기본 0 6개 = 없음, 질문 24),
point_standoff [m] (터치한 점 위 목표 거리, 기본 0.03),
point_forward [m] (vertical/above 목표를 앞으로 미는 보정, 기본 0),
hardware_component (기본 "" = 켜지 않음),
activate_controllers (기본 arm_controller, wrench_controller),
controller_manager (기본 /controller_manager): 아래 '첫 세션에 팔 켜기'.
auto_rejoin (기본 true, hardware_component 가 있을 때만): 아래 '오류 난 팔 다시 붙이기'.

⚠️ 안전 로직 (사람 검토 대상) 첫 세션에 팔 켜기 (teleop_power.py):
hardware_component 를 주면(실물 teleop_real.launch.py hardware:=real input:=joint) 그 ros2_control
부품은 토크 없이 떠 있다. 새 세션의 /teleop/start 가 부품 → 제어기 순서로 켜고, 켠 뒤의
관절 측정값을 받은 다음 세션을 시작한다. 못 켜면 ARM_POWER_FAILED 로 거부한다.
세션이 끝나도 끄지 않는다 (끄면 팔이 떨어진다).

⚠️ 안전 로직 (사람 검토 대상) 오류 난 팔 다시 붙이기 (11/17 임시 조치, teleop_power.rejoin):
팔 관절 측정값이 끊기면 부품 상태를 보고, 오류로 unconfigured 가 됐으면 세션을 끝내고 부품을 토크
없이 다시 설정한 뒤 joint_state_broadcaster 를 다시 켠다. 다음 세션 시작이 팔을 다시 켠다.

  ros2 launch robot_moveit_config teleop_real.launch.py   # mock 하드웨어. 이 노드도 함께 뜬다
  ros2 service call /teleop/start mm_interfaces/srv/TeleopStart "{session_id: tp-1}"
  ros2 service call /teleop/end mm_interfaces/srv/TeleopEnd "{session_id: tp-1}"
"""

import math
import os
import sys
import time
from types import MappingProxyType
from xml.etree.ElementTree import ParseError

import rclpy
from builtin_interfaces.msg import Duration
from controller_manager_msgs.srv import (
    ListControllers,
    ListHardwareComponents,
    SetHardwareComponentState,
    SwitchController,
)
from lifecycle_msgs.msg import State
from mm_interfaces.msg import TeleopCommand, TeleopState
from mm_interfaces.srv import TeleopEnd, TeleopStart
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.task import Future
from sensor_msgs.msg import JointState
from std_msgs.msg import String

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import teleop_deadman as dmn  # noqa: E402
import teleop_ik as ik  # noqa: E402
import teleop_motion as tm  # noqa: E402
import teleop_point as tp  # noqa: E402
import teleop_power as tpw  # noqa: E402
import teleop_session as ts  # noqa: E402

CONTROL_PERIOD = 0.02  # [s] 50 Hz (README 설계 기록 질문 1)
STATE_PERIOD = 1.0  # [s] 바뀌지 않아도 상태를 내는 주기 (명세 4.3)


class TeleopNode(Node):
    def __init__(self):
        super().__init__("teleop")
        self.v_max = float(self.declare_parameter("max_velocity", tm.V_MAX).value)
        self.max_lead = float(self.declare_parameter("max_lead", tm.MAX_LEAD).value)
        error = tm.check_params(self.v_max, self.max_lead)
        if error:
            raise ValueError(error)
        n = len(tm.ARM_JOINTS)
        self.joint_min = list(self.declare_parameter("joint_min", [-math.inf] * n).value)
        self.joint_max = list(self.declare_parameter("joint_max", [math.inf] * n).value)
        unbounded = {joint: (-math.inf, math.inf) for joint in tm.ARM_JOINTS}
        _, error = tm.effective_ranges(unbounded, self.joint_min, self.joint_max)
        if error:
            raise ValueError(error)
        self.v_linear = float(self.declare_parameter("max_linear_velocity", ik.V_LINEAR).value)
        self.v_pitch = float(self.declare_parameter("max_pitch_velocity", ik.V_PITCH).value)
        self.tcp_min_z = float(self.declare_parameter("tcp_min_z", ik.MIN_Z).value)
        self.tcp_min_radius = float(self.declare_parameter("tcp_min_radius", ik.MIN_RADIUS).value)
        error = ik.check_params(self.v_linear, self.v_pitch, self.tcp_min_z, self.tcp_min_radius)
        if error:
            raise ValueError(error)
        keepout_values = self.declare_parameter("tcp_keepout", ik.KEEPOUT_NONE).value
        self.tcp_keepout, error = ik.keepout_from_params(keepout_values)
        if error:
            raise ValueError(error)
        self.point_standoff = float(
            self.declare_parameter("point_standoff", tp.POINT_STANDOFF).value
        )
        # 터치 이동 방식: vertical (기본, 공구 수직으로 점 위) / keep (지금 기울기로 점 앞, 11/11)
        # / above (지금 기울기로 점 바로 위까지 간 뒤 수직으로 숙임)
        self.point_approach = str(self.declare_parameter("point_approach", tp.VERTICAL).value)
        self.point_forward = float(self.declare_parameter("point_forward", 0.0).value)
        error = tp.check_params(self.point_standoff, self.point_approach, self.point_forward)
        if error:
            raise ValueError(error)
        # ⚠️ 안전 로직 (사람 검토 대상): 첫 세션에 켤 팔 부품과 제어기 (teleop_power.py)
        self.hardware_component = str(self.declare_parameter("hardware_component", "").value)
        self.activate_controllers = tuple(
            self.declare_parameter("activate_controllers", list(tpw.CONTROLLERS)).value
        )
        error = tpw.check_params(self.hardware_component, self.activate_controllers)
        if error:
            raise ValueError(error)
        cm = str(self.declare_parameter("controller_manager", "/controller_manager").value)
        # ⚠️ 안전 로직 (사람 검토 대상): 오류 난 팔 다시 붙이기 (11/17 임시 조치)
        auto_rejoin = bool(self.declare_parameter("auto_rejoin", True).value)
        # 켜는 동안 /teleop/start 콜백(코루틴)이 기다리는 서비스 응답과 시간 재기는 따로 묶는다.
        # 같은 묶음(노드 기본, 한 번에 하나)에 두면 기다리는 동안 응답이 처리되지 않아 멈춘다
        self.power_group = ReentrantCallbackGroup()
        group = {"callback_group": self.power_group}
        self.list_hardware = self.create_client(
            ListHardwareComponents, f"{cm}/list_hardware_components", **group
        )
        self.list_controllers = self.create_client(
            ListControllers, f"{cm}/list_controllers", **group
        )
        self.set_hardware = self.create_client(
            SetHardwareComponentState, f"{cm}/set_hardware_component_state", **group
        )
        self.switch_controllers = self.create_client(
            SwitchController, f"{cm}/switch_controller", **group
        )
        self.tcp_limits = ik.TcpLimits(
            self.v_linear,
            self.v_pitch,
            self.v_max,
            self.max_lead,
            self.tcp_min_z,
            self.tcp_min_radius,
            CONTROL_PERIOD,
            self.tcp_keepout,
        )
        self.ranges = None  # 관절 → (하한, 상한) [rad]. /robot_description 을 읽기 전에는 None
        self.chain = None  # ik.Chain. 읽지 못하면 None 이고 TCP 명령으로는 움직이지 않는다
        self.pitch_ref = None  # TCP 조작에서 지키는 접근 기울기 [rad] (teleop_ik.joint_velocities)
        self.session = None  # ts.Session. 세션이 없으면 None
        self.deadman = None  # dmn.Deadman. 세션과 함께 생기고 사라진다
        self.target = None  # 관절 1~4 목표 [rad]. 세션과 함께 생기고 사라진다
        self.limited = ()  # 앞섬 제한 등으로 멈춘 관절
        self.reached = False  # 터치 이동이 목표에 닿음
        self.ended_reason = ""  # 마지막 세션을 스스로 끝낸 사유 (TeleopState.ended_reason)
        self.last_drive = dmn.STOP.drive  # 지난 주기에 움직이라고 한 관절 (손을 뗀 관절 찾기용)
        self.samples = {}  # 관절 → (측정 위치 [rad], 받은 시각 [s] 단조 시계)
        self.last_tick = time.monotonic()
        self.create_subscription(JointState, "joint_states", self._on_state, 10)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, "robot_description", self._on_urdf, latched)
        # 명령은 최신 하나만 쓴다. 밀린 옛 명령이 쌓이지 않게 depth 1,
        # 어떤 발행자와도 붙게 best effort (빠지거나 순서가 바뀌는 것은 seq 로 거른다)
        latest = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(TeleopCommand, "teleop/command", self._on_command, latest)
        # 시작과 다시 붙이기는 따로 한 번에 하나: 팔을 켜는 동안(기다리는 동안) 다른 콜백
        # (관절 측정값, 50 Hz 주기, 명령)은 계속 돌고, 겹친 시작 요청·다시 붙이기는 앞의 것이
        # 끝난 뒤에 처리된다
        self.arm_group = MutuallyExclusiveCallbackGroup()
        self.create_service(
            TeleopStart, "teleop/start", self._on_start, callback_group=self.arm_group
        )
        self.create_service(TeleopEnd, "teleop/end", self._on_end)
        self.target_pub = self.create_publisher(JointState, "teleop/joint_target", 10)
        self.state_pub = self.create_publisher(TeleopState, "teleop/state", latched)
        self.create_timer(CONTROL_PERIOD, self._on_tick)
        self.create_timer(STATE_PERIOD, self._publish_state)
        if self.hardware_component and auto_rejoin:
            self.create_timer(tpw.WATCH_PERIOD, self._on_watch, callback_group=self.arm_group)
        self._publish_state()
        self.get_logger().info(f"max_velocity {self.v_max} rad/s, max_lead {self.max_lead} rad")
        if self.hardware_component:
            self.get_logger().info(
                f"팔 {self.hardware_component} 은 토크 없이 떠 있고 첫 세션 시작 때 켠다 "
                f"(제어기 {', '.join(self.activate_controllers)})"
            )
        self.get_logger().info(
            ik.describe_workspace(self.tcp_min_z, self.tcp_min_radius, self.tcp_keepout)
        )

    def _on_state(self, msg: JointState):
        # 관절마다 받은 시각을 따로 둔다. 어떤 관절이 메시지에서 빠지면 그 관절만 오래된 값이 된다
        now = time.monotonic()
        received = {name: (pos, now) for name, pos in zip(msg.name, msg.position, strict=False)}
        self.samples = {**self.samples, **received}

    def _on_urdf(self, msg: String):
        try:
            urdf = tm.urdf_limits(msg.data)
        except (ParseError, ValueError) as e:
            self.get_logger().error(f"/robot_description 을 읽지 못함: {e}")
            return
        # TCP 사슬을 못 읽어도 관절 조작은 된다 (리뷰 보완: 이상한 URDF 가 범위 읽기까지 막지 않게)
        try:
            self.chain, chain_error = ik.chain_from_urdf(msg.data)
        except (ParseError, ValueError, AttributeError, TypeError) as e:
            self.chain, chain_error = None, f"{type(e).__name__}: {e}"
        if chain_error:
            self.get_logger().error(f"TCP 조작을 쓸 수 없음 (관절 조작은 됨): {chain_error}")
        ranges, error = tm.effective_ranges(urdf, self.joint_min, self.joint_max)
        if error:
            self.get_logger().error(f"관절 범위를 정하지 못해 세션을 시작하지 않음: {error}")
            return
        self.ranges = ranges
        text = ", ".join(f"{joint} [{lo:.3f}, {hi:.3f}]" for joint, (lo, hi) in ranges.items())
        self.get_logger().info(f"관절 범위 (rad): {text}")

    async def _on_start(self, req, res):
        # 새 세션이면 먼저 팔을 켠다. 켜는 동안 다른 콜백이 돌지만 세션이 아직 없어 명령은 버려진다
        reply = None
        if self.session is None and self.hardware_component:
            if not req.session_id:
                reply = ts.Reply(False, ts.EMPTY_SESSION_ID)
            elif self.ranges is None:
                reply = ts.Reply(False, ts.DRIVER_NOT_READY)  # 아직 관절 범위(URDF)를 모른다
            else:
                error = await self._power_on()
                if error:
                    self.get_logger().error(f"팔을 켜지 못해 세션을 시작하지 않음: {error}")
                    reply = ts.Reply(False, ts.ARM_POWER_FAILED)
        if reply is None:
            reply = self._start(req.session_id)
        res.accepted, res.reason = reply.accepted, reply.reason
        self.get_logger().info(f"start {req.session_id!r}: {reply.reason or '받음'}")
        return res

    def _start(self, session_id: str) -> ts.Reply:
        was_idle = self.session is None
        now = time.monotonic()
        positions = {joint: pos for joint, (pos, _) in self.samples.items()}
        if was_idle and self.ranges is None:
            reply = ts.Reply(False, ts.DRIVER_NOT_READY)  # 아직 관절 범위(URDF)를 모른다
        else:
            self.session, reply = ts.start(
                self.session, session_id, positions, ts.oldest_age(self.samples, now)
            )
        if reply.accepted and was_idle:
            self.ended_reason = ""
            self.deadman = dmn.begin(time.monotonic())
            pose = self.session.start_pose
            self.target = MappingProxyType({joint: pose[joint] for joint in tm.ARM_JOINTS})
            self.limited = ()
            self.reached = False
            self.last_drive = dmn.STOP.drive
            self.pitch_ref = None
            self._publish_state()
        return reply

    # ⚠️ 안전 로직 (사람 검토 대상): 팔 켜기 (teleop_power.py). 끄는 함수는 두지 않는다
    async def _power_on(self) -> str:
        """팔 부품과 제어기를 켠다. 켜졌거나 이미 켜져 있으면 "", 아니면 까닭.

        전체를 tpw.POWER_TIMEOUT 안에 한다. 늦은 응답은 버리고 실패로 본다
        (그 사이 켜졌다면 다음 시작 요청이 상태를 다시 보고 이어서 켠다)."""
        deadline = time.monotonic() + tpw.POWER_TIMEOUT
        hardware = await self._call(self.list_hardware, ListHardwareComponents.Request(), deadline)
        controllers = await self._call(self.list_controllers, ListControllers.Request(), deadline)
        if hardware is None or controllers is None:
            return "controller_manager 가 응답하지 않음 (list_hardware_components·list_controllers)"
        step = tpw.plan(
            self.hardware_component,
            {c.name: c.state.label for c in hardware.component},
            self.activate_controllers,
            {c.name: c.state for c in controllers.controller},
        )
        if step.error or step.nothing_to_do:
            return step.error
        if step.activate_hardware:
            self.get_logger().warn(f"⚠️ 팔 토크를 켬 ({self.hardware_component}, 지금 자세를 잡음)")
            target = State(id=State.PRIMARY_STATE_ACTIVE, label=tpw.ACTIVE)
            request = SetHardwareComponentState.Request(
                name=self.hardware_component, target_state=target
            )
            result = await self._call(self.set_hardware, request, deadline)
            if result is None or not result.ok:
                return f"{self.hardware_component} 을 켜지 못함"
        if step.controllers:
            request = SwitchController.Request(
                activate_controllers=list(step.controllers),
                strictness=SwitchController.Request.STRICT,
                activate_asap=True,
                timeout=Duration(sec=1),
            )
            result = await self._call(self.switch_controllers, request, deadline)
            if result is None or not result.ok:
                return f"제어기 {', '.join(step.controllers)} 를 켜지 못함 (팔 토크는 켜져 있음)"
        # 시작 자세가 토크가 켜진 뒤의 측정값이 되게 한다
        # (범위 밖 관절은 드라이버가 끌어오는 중일 수 있다)
        powered_at = time.monotonic()
        while not tpw.fresh_since(self.samples, ts.JOINTS, powered_at):
            if time.monotonic() >= deadline:
                return "켠 뒤 관절 측정값이 오지 않음"
            await self._wait(Future(), tpw.POLL_PERIOD)
        self.get_logger().info("팔을 켬: 지금 자세를 잡고 있다. 세션이 끝나도 끄지 않는다")
        return ""

    # ⚠️ 안전 로직 (사람 검토 대상): 오류 난 팔 다시 붙이기 (11/17 임시 조치, teleop_power.rejoin)
    async def _on_watch(self):
        """팔 관절 측정값이 끊겼으면 부품 상태를 보고 다시 붙인다. /joint_states 를 한 번도 받기 전
        (부팅 중)에는 보지 않는다: controller_manager·spawner 가 켜는 중과 겹치지 않게."""
        if not self.samples:
            return
        if ts.oldest_age(self.samples, time.monotonic()) <= tpw.STALE_AFTER:
            return
        deadline = time.monotonic() + tpw.POWER_TIMEOUT
        hardware = await self._call(self.list_hardware, ListHardwareComponents.Request(), deadline)
        controllers = await self._call(self.list_controllers, ListControllers.Request(), deadline)
        if hardware is None or controllers is None:
            self._warn_rejoin("controller_manager 가 응답하지 않음")
            return
        step = tpw.rejoin(
            self.hardware_component,
            {c.name: c.state.label for c in hardware.component},
            {c.name: c.state for c in controllers.controller},
            self.session is not None,
        )
        if step.end_session:
            self.get_logger().error(
                f"⚠️ 팔 {self.hardware_component} 이 켜져 있지 않아 세션을 끝냄 "
                "(다시 시작하면 팔을 다시 켠다)"
            )
            self.session = None
            self._clear_session(ts.ARM_LOST)
        if step.error:
            self._warn_rejoin(step.error)
            return
        await self._rejoin(step, deadline)

    async def _rejoin(self, step: tpw.RejoinPlan, deadline: float):
        if step.configure:
            # 서보가 답하지 않는 동안은 2 s 마다 다시 해 본다 (알림은 _warn_rejoin 이 묶는다)
            target = State(id=State.PRIMARY_STATE_INACTIVE, label=tpw.INACTIVE)
            request = SetHardwareComponentState.Request(
                name=self.hardware_component, target_state=target
            )
            result = await self._call(self.set_hardware, request, deadline)
            if result is None or not result.ok:
                self._warn_rejoin("다시 설정하지 못함 (서보 USB·전원 확인)")
                return
            self.get_logger().warn(
                f"⚠️ 팔 {self.hardware_component} 이 오류로 빠져 있어 다시 설정함 "
                "(토크는 건드리지 않음)"
            )
        # 다시 켜기는 끄고 나서 켠다 (한 번에 끄고 켜기는 Humble 이 받지 않는다)
        if step.restart and not await self._switch(step.restart, deadline, activate=False):
            self._warn_rejoin(f"{', '.join(step.restart)} 를 다시 켜려고 끄지 못함")
            return
        if step.activate:
            if not await self._switch(step.activate, deadline, activate=True):
                self._warn_rejoin(f"{', '.join(step.activate)} 를 켜지 못함")
                return
            # 다시 켜도 끊긴 채면 2 s 마다 되풀이하므로 알림도 묶는다
            self.get_logger().warn(
                f"팔 {self.hardware_component} 관절 값을 다시 받게 함 "
                f"({', '.join(step.activate)} 켬). 토크는 다음 세션 시작 때 켠다",
                throttle_duration_sec=10.0,
            )

    async def _switch(self, controllers: tuple[str, ...], deadline: float, activate: bool) -> bool:
        names = list(controllers)
        request = SwitchController.Request(
            activate_controllers=names if activate else [],
            deactivate_controllers=[] if activate else names,
            strictness=SwitchController.Request.STRICT,
            activate_asap=True,
            timeout=Duration(sec=1),
        )
        result = await self._call(self.switch_controllers, request, deadline)
        return result is not None and result.ok

    def _warn_rejoin(self, why: str):
        self.get_logger().warn(
            f"팔 관절 측정값이 끊김, 다시 붙이지 못함: {why}", throttle_duration_sec=10.0
        )

    async def _call(self, client, request, deadline: float):
        """서비스를 부르고 deadline 까지 기다린다. 서비스가 없거나 늦으면 None."""
        if not client.service_is_ready():
            return None
        future = client.call_async(request)
        await self._wait(future, deadline - time.monotonic())
        if not future.done():
            client.remove_pending_request(future)
            return None
        return future.result()

    async def _wait(self, future: Future, timeout: float):
        """future 가 끝나거나 timeout [s] 이 지날 때까지 실행기를 막지 않고 기다린다."""
        if future.done() or timeout <= 0.0:
            return
        waiter = Future()

        def wake(*_):
            if not waiter.done():
                waiter.set_result(None)

        future.add_done_callback(wake)
        timer = self.create_timer(timeout, wake, callback_group=self.power_group)
        try:
            await waiter
        finally:
            self.destroy_timer(timer)

    def _on_end(self, req, res):
        self.session, reply = ts.end(self.session, req.session_id)
        if reply.accepted:
            self._clear_session()
        res.accepted, res.reason = reply.accepted, reply.reason
        self.get_logger().info(f"end {req.session_id!r}: {reply.reason or '받음'}")
        return res

    def _on_command(self, msg: TeleopCommand):
        self.session, reply = ts.accept(self.session, msg.session_id, msg.seq)
        if not reply.accepted:
            self.get_logger().warn(
                f"명령 버림 ({reply.reason}): session {msg.session_id!r}, seq {msg.seq}",
                throttle_duration_sec=1.0,
            )
            return
        motion = dmn.parse(msg.space, msg.joint, msg.tcp, msg.spindle, msg.point, msg.speed)
        if motion is None:
            self.get_logger().warn(
                f"형식이 틀린 명령이라 멈춤 (0 명령을 받아야 다시 움직임): seq {msg.seq}",
                throttle_duration_sec=1.0,
            )
        before = self._status()
        # 받은 시각 = 이 콜백이 돈 시각이다. 실행기가 멈췄다 풀리면 밀린 명령도 새것으로 보이므로
        # _on_tick 이 주기 간격(tick_gap)으로 막는다
        self.deadman = dmn.receive(self.deadman, motion, time.monotonic())
        if self._status() != before:
            self._publish_state()

    def _on_tick(self):
        now = time.monotonic()
        tick_gap, self.last_tick = now - self.last_tick, now
        if self.deadman is None:
            return
        before = self._status()
        self.deadman, motion, expired = dmn.step(self.deadman, now, tick_gap)
        if expired:
            self.get_logger().warn("명령이 T_session 넘게 없어 세션을 끝냄 (SESSION_TIMEOUT)")
            self.session = None
            self._clear_session(ts.SESSION_TIMEOUT)
            return
        if self.deadman.holding and not before[0]:
            self.get_logger().warn(
                f"명령이 끊기거나 제어 주기가 밀려 멈춤 (주기 간격 {tick_gap:.3f} s). "
                "0 명령을 받아야 다시 움직임"
            )
        # 측정값이 MAX_STATE_AGE 넘게 오래된 관절은 advance 가 옮기지 않고 limited 로 알린다
        measured = ts.fresh_positions(self.samples, now)
        # 손을 뗀 관절(끊김으로 멈춘 것 포함)은 앞선 목표를 측정 위치로 당긴다 (질문 10).
        # TCP 조작은 관절 4개를 함께 움직이므로 손을 떼면 4개 모두 본다
        released = tm.released_joints(self.last_drive, motion.drive)
        if released:
            self.target = tm.release(self.target, measured, released)
        self.last_drive = motion.drive
        # 주축(motion.spindle)은 질문 6 을 정할 때까지 쓰지 않는다 (명세 4.2: -165 전에는 0 만 처리)
        self.reached = False
        if motion.space == dmn.SPACE_POINT:
            moved = tp.advance_point(
                self.chain,
                self.target,
                motion.point,
                motion.speed,
                measured,
                self.ranges,
                self.tcp_limits,
                self.point_standoff,
                self.point_approach,
                self.pitch_ref,
                self.point_forward,
            )
            self.target, self.limited, self.pitch_ref = moved.target, moved.limited, moved.pitch_ref
            self.reached = moved.reached
        elif motion.space == dmn.SPACE_TCP:
            moved = ik.advance_tcp(
                self.chain,
                self.target,
                motion.tcp,
                self.pitch_ref,
                measured,
                self.ranges,
                self.tcp_limits,
            )
            self.target, self.limited, self.pitch_ref = moved.target, moved.limited, moved.pitch_ref
        else:
            self.pitch_ref = None
            self.target, self.limited = tm.advance(
                self.target,
                motion.joint,
                measured,
                self.ranges,
                CONTROL_PERIOD,
                self.v_max,
                self.max_lead,
            )
        self._publish_target()
        if self._status() != before:
            self._publish_state()

    def _clear_session(self, reason: str = ""):
        """세션이 끝났다 (끝 요청 "", 스스로 끝내면 그 사유). 목표 내기를 멈추고 상태를 알린다.

        손을 뗀 것과 같이 앞선 목표를 측정 위치로 당겨 한 번 더 낸다 (질문 10). 누르던 중에 끝
        요청이 와도 막힌 팔이 세션 뒤까지 계속 밀지 않게 한다. 팔은 이 마지막 목표에 선다."""
        if self.target is not None:
            measured = ts.fresh_positions(self.samples, time.monotonic())
            self.target = tm.release(self.target, measured, tm.ARM_JOINTS)
            self._publish_target()
        self.deadman = None
        self.target = None
        self.limited = ()
        self.reached = False
        self.last_drive = dmn.STOP.drive
        self.pitch_ref = None
        self.ended_reason = reason
        self._publish_state()

    def _status(self) -> tuple[bool, bool, tuple[str, ...], bool]:
        """(holding, armed, limited, reached). 세션이 없으면 (False, False, (), False)."""
        if self.deadman is None:
            return False, False, (), False
        return self.deadman.holding, self.deadman.armed, self.limited, self.reached

    def _publish_target(self):
        msg = JointState(name=list(tm.ARM_JOINTS))
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.position = [self.target[joint] for joint in tm.ARM_JOINTS]
        self.target_pub.publish(msg)

    def _publish_state(self):
        msg = TeleopState()
        if self.session is not None:
            msg.session_id = self.session.session_id
            msg.last_seq = self.session.last_seq
            msg.holding, msg.armed, limited, msg.reached = self._status()
            msg.limited = list(limited)
        else:
            msg.ended_reason = self.ended_reason
        self.state_pub.publish(msg)


def main():
    rclpy.init()
    node = TeleopNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
