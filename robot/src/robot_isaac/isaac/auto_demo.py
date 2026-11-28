#!/usr/bin/env python3
"""자동 시연 플래너: Isaac 팔이 사람 조종 없이 체결 시연을 반복하고 녹화한다.

조종 클라이언트와 같은 입구(/teleop/joint_target)로 관절 목표를 보내므로, 녹화 결과는 사람이
조종한 에피소드와 형식이 같다 (action = 보낸 목표). 변환은 tools/dataset 그대로.

  ros2 launch robot_isaac moveit_isaac.launch.py teleop:=true spawn:=0.425,0,0   # relay·recorder
  ros2 run robot_isaac auto_demo.py --ros-args -p episodes:=5 -p spawn:=0.425,0,0

에피소드 하나:
  [녹화 전] 차체를 정차 위치(스폰 + 오프셋)로 옮김 → 시작 자세(준비 자세 + 흔들기)
  → 볼트를 loose_turns 바퀴 풀린 자리에 둠 (scene:=true)
  → [녹화 시작] → 접근 → 비트를 볼트 홈에 넣음 → 조이기(wrist_roll 감소. 볼트가 따라 돌며
  한 바퀴에 screw_pitch 씩 내려가고 팔도 따라 내려감) → 물러나기 → 준비 자세(손목 회전은 그대로)
  → [녹화 종료: 닿기 오차가 허용 안이고 볼트가 다 조여졌으면 SUCCESS, 아니면 FAILURE]

- 풀린 볼트 조이기: 볼트 움직임은 나사산 물리가 아니라 손목 각도로 계산해
  /set_entity_state 로 옮긴다 (홈 방향은 비트 날개를 따른다). 시뮬 주축 범위가 ±2π 라(-79)
  녹화 전에 주축을 위쪽 끝으로 돌려 두고 아래쪽 끝까지 조인다 → 최대 약 2바퀴.
  scene:=false 면 볼트는 안착한 그대로 두고 그 자리에서 돌리기만 한다.
  loose_turns:=0.0 이면 예전 흉내(touch_standoff 에서 fasten_turn 만큼 돌리기)

- 각 이동은 IK(reach_check.solve) → 충돌 검사 → MoveIt 계획만(plan_only) → 30 Hz 로 나눠 보낸다.
  실행은 joint_target_relay 가 제어기로 넘긴다. 그래서 ee_goal_server·mission 과 같이 켜지 않는다
- 시연 대기: 기본은 정차 위치보다 0.5 m 뒤(스폰 0.425)에서 기다리다가 첫 에피소드
  녹화 전에 정차 위치(0.925)까지 전진한다. Isaac 을 정차 위치에 띄웠으면
  spawn:=0.925,0,0 stop_offset:=[0.0,0.0,0.0]
- 시뮬 차체는 팔이 움직일 때마다 약 1 mm 밀린다. 되돌리지 않으면 몇 번 만에 볼트가 팔 도달 범위
  밖으로 나간다 (11/03 VM). 되돌리기는 /cmd_vel 로 하고, 끝나거나 예외가 나면 0 을 보낸다
- 무작위화 범위(rand_*)는 기본 0 이다. 형상(TCP·설비·볼트)이 정해진 뒤에 값을
  정한다. 지금 rand_target_xyz 는 팔 목표만 옮기고 Isaac 장면의 볼트는 그대로다
- 시뮬 전용이다. 움직이는 중 멈추기는 하지 않는다
  (Ctrl-C 는 녹화를 실패로 닫고 마지막 목표에 멈춘다)
"""

import json
import math
import os
import sys
import threading
import time

import numpy as np
import rclpy
from ament_index_python.packages import get_package_prefix, get_package_share_directory
from geometry_msgs.msg import Twist
from mm_interfaces.srv import StartEpisode, StopEpisode
from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import Constraints, JointConstraint, MotionPlanRequest, RobotState
from nav_msgs.msg import Odometry
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from sensor_msgs.msg import JointState

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(
    0, os.path.join(get_package_prefix("robot_moveit_config"), "lib", "robot_moveit_config")
)
import demo_core as dc  # noqa: E402
from reach_check import ARM_JOINTS, ArmFK, Checker, solve  # noqa: E402
from sdf_world import station_targets  # noqa: E402

READY_POSE = [0.0, -0.4, 0.4, 0.0, 0.0]  # joint_target_relay.py 와 같은 준비 자세 [rad]
PLAN_TRIES = 3
IK_TRIES = 3
ROLL_MARGIN = 0.05  # [rad] 주축 범위 끝에서 띄우는 여유 (dc.clamp_pose 와 같게)
SEAT_TOL = 0.0001  # [m] 볼트가 다 조여졌다고 보는 남은 높이
ENGAGE_TOL = 0.0003  # [m] 비트를 볼트 홈에 넣는 IK 의 위치 허용 (기본 pos_tol/2 는 2.5 mm)
IK_LIMIT_MARGIN = 0.01  # [rad] IK 는 관절 한계에서 이만큼 띄운 안에서만 푼다
STALL = 0.3  # [s] 시뮬 시간. 이만큼 관절이 거의 안 움직이면 다 왔다고 본다


class Abort(Exception):
    """에피소드를 실패로 닫는다 (사유)."""


def wait_future(future, timeout):
    done = threading.Event()
    future.add_done_callback(lambda _: done.set())
    if not done.wait(timeout):
        return None
    return future.result()


class AutoDemo(Node):
    def __init__(self):
        super().__init__("auto_demo", parameter_overrides=[Parameter("use_sim_time", value=True)])
        p = lambda name, default: self.declare_parameter(name, default).value  # noqa: E731
        self.episodes = p("episodes", 5)
        self.seed = p("seed", 0)
        self.task = p("task", "fasten_bolt")
        self.split = p("split", "train")
        self.record = p("record", True)
        self.rate = p("rate", 30.0)  # [Hz] 관절 목표 주기 (영상 30 fps 와 같게)
        self.speed = p("speed_scale", 0.3)  # MoveIt 속도·가속 배율
        # [m] sim_mission.yaml 과 같게 볼트 위 2 cm (110 mm 비트 때 정한 값, -199. 지금 58 mm 비트는
        # 5 cm 까지 10° 안이다, -206)
        self.approach_standoff = p("approach_standoff", 0.02)
        self.touch_standoff = p("touch_standoff", 0.006)  # 비트 끝이 볼트 머리 윗면 4.5 mm 위
        self.dwell = p("dwell", 2.0)  # [s] 체결 흉내
        # 조이기 = wrist_roll 감소 (11/03 실물 확인, -80 댓글). 시뮬 관절 범위 안에서 자른다
        self.fasten_turn = p("fasten_turn", -3.0)  # [rad] loose_turns 0 일 때만
        # 풀린 볼트 조이기. 0 이면 예전 흉내 (touch_standoff, fasten_turn)
        self.loose_turns = p("loose_turns", 2.0)  # 녹화 전에 풀어 두는 바퀴 수 (실물 시연과 같게)
        self.screw_pitch = p("screw_pitch", 0.0007)  # [m/바퀴] M4 보통 나사
        self.engage_depth = p("engage_depth", 0.002)  # [m] 비트 끝이 볼트 머리 윗면 아래로 (PH2 홈)
        # [rad/s] 조이는 주축 평균 속도 (코사인 가감속이라 최고는 1.57 배). 시뮬은 주축이 빨리 돌면
        # 어깨·팔꿈치가 처진다: 1.5 에서 shoulder_lift 32 mrad, 비트 끝 7 mm 아래 (허공, 11/16 VM).
        # 0.75 에서는 정지할 때와 같은 2 mrad·0.4 mm. 실물 서보 값이 아니다 (팔 게인 임시값, -146)
        self.spin_speed = p("spin_speed", 0.75)
        self.pos_tol = p("pos_tol", 0.005)  # [m] 닿기 성공 판정
        self.ang_tol = math.radians(p("ang_tol_deg", 10.0))
        self.settle_timeout = p("settle_timeout", 5.0)  # [s] 시뮬 시간
        self.settle_tol = p("settle_tol", 0.003)  # [rad] 마지막 목표에 왔다고 보는 관절 오차
        self.ready_pose = list(p("ready_pose", READY_POSE))
        self.ranges = dc.Ranges(
            start_joint=p("rand_start_joint", 0.0),
            target_xyz=tuple(p("rand_target_xyz", [0.0, 0.0, 0.0])),
            approach_yaw=p("rand_approach_yaw", 0.0),
            approach_pitch=p("rand_approach_pitch", 0.0),
            speed=p("rand_speed", 0.0),
            dwell=p("rand_dwell", 0.0),
            stop_xy=tuple(p("rand_stop_xy", [0.0, 0.0])),
            stop_yaw=p("rand_stop_yaw", 0.0),
            light_yaw=p("rand_light_yaw", 0.0),
            light_pitch=p("rand_light_pitch", 0.0),
        )
        x, y, yaw = (float(v) for v in p("spawn", "0.425,0,0").split(","))
        self.spawn = (x, y, yaw)
        # 정차 위치 고정 오프셋 (x, y, yaw) [m, rad], 스폰 자세 기준. rand_stop_* 는 여기에 더한다.
        # 기본은 시연 대기: 스폰 0.425 에서 0.5 m 전진해 sim_mission
        # station_2 정차 위치 0.925 (실물 차체 -193, 시연 모형 설비 -199)에 선다.
        # 녹화는 전진한 뒤에 시작한다
        self.stop_base = tuple(float(v) for v in p("stop_offset", [0.5, 0.0, 0.0]))
        station = p("station", "station_2")
        sdf = p("sdf", "") or os.path.join(
            get_package_share_directory("robot_description"), "worlds", "factory.sdf"
        )
        stations = station_targets(sdf)
        if station not in stations:
            raise ValueError(f"SDF 에 {station} 체결 지점이 없음: {sorted(stations)}")
        self.bolt = stations[station]
        # 장면 무작위화: Isaac sim_control 의 /set_entity_state 로 녹화 전에 볼트와
        # 태양광을 옮긴다. scene:=false 면 rand_target_xyz 는 팔 목표만 옮긴다 (영상과 안 맞음)
        self.scene = p("scene", False)
        self.bolt_entity = p("bolt_entity", "") or f"/World/factory/{station}/{station}_target_link"
        self.light_entity = p("light_entity", "/World/Sun")
        self.scene_base = {}  # 엔티티 → 원래 Pose (끝나면 되돌린다)
        if self.scene:
            # simulation_interfaces 는 장면을 바꿀 때만 쓴다 (Isaac 쪽 확장이 같은 메시지를 쓴다)
            from simulation_interfaces.srv import GetEntityState, SetEntityState

            self.get_state_cli = self.create_client(GetEntityState, "get_entity_state")
            self.set_state_cli = self.create_client(SetEntityState, "set_entity_state")

        self.measured = {}
        self.truth = None
        self.last_target = None
        self.pub = self.create_publisher(JointState, "teleop/joint_target", 10)
        self.cmd_vel = self.create_publisher(Twist, "cmd_vel", 10)
        self.drive_timeout = p("drive_timeout", 60.0)  # [s] 시뮬 시간
        self.create_subscription(JointState, "joint_states", self._on_joints, 10)
        self.create_subscription(Odometry, "sim/ground_truth", self._on_truth, 10)
        self.start_cli = self.create_client(StartEpisode, "recorder/start_episode")
        self.stop_cli = self.create_client(StopEpisode, "recorder/stop_episode")

    # ---- 장면 ----
    def scene_load(self):
        """볼트·태양광의 원래 자세를 읽어 둔다."""
        from simulation_interfaces.msg import Result
        from simulation_interfaces.srv import GetEntityState

        for entity in (self.bolt_entity, self.light_entity):
            res = self.call(self.get_state_cli, GetEntityState.Request(entity=entity))
            if res.result.result != Result.RESULT_OK:
                raise RuntimeError(
                    f"장면 엔티티 {entity} 를 못 읽음 ({res.result.error_message}). "
                    "Isaac 을 sim_control 확장과 함께 띄웠는지 확인"
                )
            self.scene_base[entity] = res.state.pose

    def scene_set(self, entity, position, orientation):
        from geometry_msgs.msg import Point, Quaternion
        from simulation_interfaces.msg import Result
        from simulation_interfaces.srv import SetEntityState

        req = SetEntityState.Request(entity=entity)
        req.state.header.frame_id = "world"
        req.state.pose.position = Point(x=position[0], y=position[1], z=position[2])
        req.state.pose.orientation = Quaternion(
            x=orientation[0], y=orientation[1], z=orientation[2], w=orientation[3]
        )
        res = self.call(self.set_state_cli, req)
        if res.result.result != Result.RESULT_OK:
            raise Abort(f"장면 바꾸기 실패 {entity}: {res.result.error_message}")

    def scene_apply(self, s):
        """녹화 전: 볼트를 target_offset 만큼 옮기고 태양광을 돌린다.

        이번 체결 지점(월드)을 돌려준다. scene:=false 면 장면은 그대로 두고 지점만 옮긴다."""
        bolt_world = dc.offset_position(self.bolt["target"], s.target_offset)
        if not self.scene:
            return bolt_world
        for entity, offset, rot in (
            (self.bolt_entity, s.target_offset, (0.0, 0.0)),
            (self.light_entity, (0.0, 0.0, 0.0), s.light),
        ):
            pose = self.scene_base[entity]
            p0 = (pose.position.x, pose.position.y, pose.position.z)
            q0 = (pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w)
            self.scene_set(entity, dc.offset_position(p0, offset), dc.light_orientation(q0, *rot))
        end = self.now() + 0.3  # 카메라가 바뀐 장면을 한 번 이상 그리게 (시뮬 시간)
        while self.now() < end:
            time.sleep(0.01)
        return bolt_world

    def screw_set(self, arm, s, lift, q):
        """볼트를 안착 자리에서 lift [m] 풀린 자리에 두고,
        홈을 자세 q 의 비트 날개(TCP x)에 맞춘다."""
        pose = self.scene_base[self.bolt_entity]
        seated = dc.offset_position(
            (pose.position.x, pose.position.y, pose.position.z), s.target_offset
        )
        approach = self.bolt["approach"]
        wing = dc.base_to_world(self.base_in_world(), tuple(arm.tcp(np.array(q))[:3, 0]))
        self.scene_set(
            self.bolt_entity,
            dc.standoff_point(seated, approach, lift),
            dc.screw_orientation(approach, wing),
        )

    def scene_restore(self):
        for entity, pose in self.scene_base.items():
            p, q = pose.position, pose.orientation
            try:
                self.scene_set(entity, (p.x, p.y, p.z), (q.x, q.y, q.z, q.w))
            except Exception as exc:  # 끝내는 중이라 남기기만 한다
                self.get_logger().warn(f"장면 되돌리기 실패 {entity}: {exc}")

    # ---- 입력 ----
    def _on_joints(self, msg):
        self.measured.update(zip(msg.name, msg.position, strict=False))

    def _on_truth(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        self.truth = (p.x, p.y, p.z, yaw)

    def q_now(self):
        return [self.measured[j] for j in ARM_JOINTS]

    def now(self) -> float:
        return self.get_clock().now().nanoseconds * 1e-9

    def base_in_world(self):
        """(x, y, z, yaw). /sim/ground_truth 는 시작 자세 기준이라 스폰 자세에 이어 붙인다."""
        sx, sy, syaw = self.spawn
        tx, ty, tz, tyaw = self.truth
        c, s = math.cos(syaw), math.sin(syaw)
        return (sx + c * tx - s * ty, sy + s * tx + c * ty, tz, syaw + tyaw)

    def wait_inputs(self, timeout=30.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if all(j in self.measured for j in ARM_JOINTS) and self.truth is not None:
                return
            time.sleep(0.1)
        raise RuntimeError("/joint_states 또는 /sim/ground_truth 를 받지 못함")

    # ---- 차체 ----
    def drive_base(self, offset):
        """정차 위치(스폰 자세 + offset)로 차체를 되돌린다 (녹화 전). 끝나면 꼭 0 을 보낸다.

        시뮬 차체는 /cmd_vel 이 끊겨도 마지막 명령을 유지하므로 (README 차체 주행)
        예외가 나도 0 을 보낸다.
        /sim/ground_truth 는 스폰 자세 기준이라 offset 이 곧 목표다."""
        end = self.now() + self.drive_timeout
        try:
            while self.now() < end:
                x, y, _, yaw = self.truth
                v, w, done = dc.drive_cmd((x, y, yaw), offset)
                if done:
                    return
                msg = Twist()
                msg.linear.x, msg.angular.z = v, w
                self.cmd_vel.publish(msg)
                t = self.now()
                while self.now() - t < 0.05:  # 시뮬 20 Hz
                    time.sleep(0.005)
            raise Abort("정차 위치로 못 돌아감 (drive_timeout)")
        finally:
            self.cmd_vel.publish(Twist())

    # ---- 보내기 ----
    def stream(self, points, on_step=None):
        """[(t, q)] 를 시뮬 시계에 맞춰 /teleop/joint_target 으로 보낸 뒤
        팔이 따라올 때까지 기다린다. on_step 은 하나 보낼 때마다 부른다 (볼트 따라 돌리기)."""
        t0 = self.now()
        for t, q in points:
            while self.now() - t0 < t:
                time.sleep(0.002)
            msg = JointState(name=list(ARM_JOINTS), position=[float(v) for v in q])
            msg.header.stamp = self.get_clock().now().to_msg()
            self.pub.publish(msg)
            self.last_target = list(q)
            if on_step:
                on_step()
        # 목표 근처(settle_tol)에 오거나, 더 움직이지 않으면(STALL) 끝. 시뮬 팔 게인이 임시값이라
        # 중력 방향 관절이 목표 몇 mrad 앞에서 멈추는 일이 있다 (11/03 VM)
        end = self.now() + self.settle_timeout
        ref, ref_t = self.q_now(), self.now()
        step_t = self.now()
        while self.now() < end:
            q = self.q_now()
            if on_step and self.now() - step_t >= 1.0 / self.rate:  # 따라오는 동안에도
                on_step()
                step_t = self.now()
            if max(abs(a - b) for a, b in zip(q, self.last_target, strict=True)) < self.settle_tol:
                return
            if max(abs(a - b) for a, b in zip(q, ref, strict=True)) > 1e-4:
                ref, ref_t = q, self.now()
            elif self.now() - ref_t > STALL:
                return
            time.sleep(0.01)
        self.get_logger().warn("팔이 마지막 목표에 다 오지 못함 (settle_timeout)")

    def plan(self, checker, q_goal, scale):
        """현재 자세 → q_goal MoveIt 계획만. [(t, q)] (ARM_JOINTS 순서)."""
        req = MotionPlanRequest(
            group_name="arm", num_planning_attempts=2, allowed_planning_time=5.0
        )
        req.max_velocity_scaling_factor = scale
        req.max_acceleration_scaling_factor = scale
        req.start_state = RobotState(
            joint_state=JointState(name=list(ARM_JOINTS), position=self.q_now()), is_diff=True
        )
        req.goal_constraints.append(
            Constraints(
                joint_constraints=[
                    JointConstraint(
                        joint_name=n,
                        position=float(v),
                        tolerance_above=1e-3,
                        tolerance_below=1e-3,
                        weight=1.0,
                    )
                    for n, v in zip(ARM_JOINTS, q_goal, strict=True)
                ]
            )
        )
        goal = MoveGroup.Goal(request=req)
        goal.planning_options.plan_only = True
        for _ in range(PLAN_TRIES):  # OMPL 은 무작위라 가끔 실패한다
            send = checker.move_group.send_goal_async(goal)
            rclpy.spin_until_future_complete(checker, send, timeout_sec=10.0)
            handle = send.result()
            if handle is None or not handle.accepted:
                continue
            res = handle.get_result_async()
            rclpy.spin_until_future_complete(checker, res, timeout_sec=30.0)
            if res.result() is None or res.result().result.error_code.val != 1:
                continue
            traj = res.result().result.planned_trajectory.joint_trajectory
            idx = [list(traj.joint_names).index(j) for j in ARM_JOINTS]
            return [
                (
                    pt.time_from_start.sec + pt.time_from_start.nanosec * 1e-9,
                    [pt.positions[i] for i in idx],
                )
                for pt in traj.points
            ]
        raise Abort("MoveIt 계획 실패")

    def move_joints(self, checker, q_goal, scale):
        self.stream(dc.resample(self.plan(checker, q_goal, scale), self.rate))

    def ik(self, checker, arm, rng, point, approach, roll=None, tol=None):
        """충돌 없는 IK 해 (위치·방향 허용 오차 안). 지금 자세를 초기값으로 같이 쓴다.
        tol: 위치 허용 [m] (기본 pos_tol 의 절반). 허용 안의 해는 방향 오차가 작은 순으로 고르므로
        관절 한계 가까이에서는 위치를 tol 까지 포기한다. 비트를 홈에 넣을 때는 ENGAGE_TOL 로 좁힌다.

        solve 는 무작위 초기값이라 가끔 못 푼다 (11/03 VM: 3번 중 1번 3.0 mm).
        IK_TRIES 번 다시 풀고,
        손목 회전(roll)을 고정했으면 마지막에 풀어서 한 번 더 푼다."""
        tol = tol or self.pos_tol / 2
        closest, collided = None, False
        for r in [roll] * IK_TRIES + ([None] if roll is not None else []):
            sols = solve(
                arm,
                np.array(point),
                np.array(approach),
                rng,
                tol,
                warm=[np.array(self.q_now())],
                roll=r,
            )
            within = [s for s in sols if s[1] <= tol and math.radians(s[2]) <= self.ang_tol]
            if r is None and roll is not None:
                # 손목 회전을 풀어 다시 푼 해도 주축은 요청한 값으로 되돌린다. TCP 가 주축 위에 있어
                # 주축 각도는 TCP 자세를 바꾸지 않고, 그대로 쓰면 녹화 중에 주축이 크게 풀린다
                # (11/04 VM: 체결 뒤 물러나기에서 -3.1 → +5.9 rad). 바꾼 해의 오차·충돌은 다시 본다
                within = [
                    s
                    for s in (
                        self.keep_roll(arm, q, roll, point, approach, tol) for q, _, _ in within
                    )
                    if s
                ]
            for q, _, _ in within:
                if not checker.contacts(q):
                    return q
            collided = collided or bool(within)
            if closest is None or sols[0][1] < closest[1]:
                closest = sols[0]
        if collided:
            raise Abort("IK 해가 모두 충돌")
        _, pos, ang = closest
        raise Abort(f"IK 해 없음 (가장 가까운 해 {pos * 1000:.1f} mm, {ang:.1f}°)")

    def keep_roll(self, arm, q, roll, point, approach, tol):
        """q 의 주축(wrist_roll)만 roll 로 바꾼 해. 허용 오차를 넘으면 None."""
        q = np.array(q, dtype=float)
        q[4] = roll
        m = arm.tcp(q)
        pos = float(np.linalg.norm(m[:3, 3] - np.array(point)))
        ang = math.degrees(math.acos(float(np.clip(m[:3, 2] @ np.array(approach), -1, 1))))
        if pos > tol or math.radians(ang) > self.ang_tol:
            return None
        return q, pos, ang

    def fasten_screw(self, checker, arm, rng, s, q, turn, seated, approach, lift):
        """비트를 홈에 넣은 자세 q 에서 turn [rad] 만큼 조인다.

        팔은 주축이 돈 비율만큼 안착 자리(seated)까지 내려가고, 볼트(scene:=true)는 잰 주축 각도를
        따라 돌며 lift 에서 0 까지 내려간다. (실제 회전량, 볼트 남은 높이 [m])를 돌려준다."""
        turn = dc.clamp_turn(q[4], turn, arm.joint_bounds[4], ROLL_MARGIN)
        # 주축 각도는 TCP 자세를 바꾸지 않아 같은 주축 값으로 안착 자리 IK 를 푼다
        q_end = q
        if lift > 0:
            q_end = self.ik(checker, arm, rng, seated, approach, roll=q[4], tol=ENGAGE_TOL)
        left = [lift]

        def follow():
            left[0] = lift * (1 - dc.screw_progress(self.q_now()[4] - q[4], turn))
            self.screw_set(arm, s, left[0], self.q_now())

        duration = max(s.dwell, abs(turn) / self.spin_speed)
        on_step = follow if self.scene and lift > 0 else None
        self.stream(dc.screw_path(q, list(q_end), turn, duration, self.rate), on_step=on_step)
        if on_step:
            follow()
        return turn, left[0]

    def move_ee(self, checker, arm, rng, point, approach, scale, roll=None, tol=None):
        self.move_joints(checker, self.ik(checker, arm, rng, point, approach, roll, tol), scale)

    # ---- 녹화 ----
    def call(self, client, req, timeout=10.0):
        if not client.wait_for_service(timeout_sec=5.0):
            raise RuntimeError(f"{client.srv_name} 없음 (teleop:=true 로 띄웠는지 확인)")
        res = wait_future(client.call_async(req), timeout)
        if res is None:
            raise RuntimeError(f"{client.srv_name} 응답 없음")
        return res

    # ---- 에피소드 ----
    def episode(self, checker, arm, i):
        s = dc.sample(self.seed + i, self.ranges, len(ARM_JOINTS), self.speed, self.dwell)
        t_start = self.now()
        rng = np.random.default_rng(s.seed)
        log = self.get_logger()

        screw = self.loose_turns > 0
        start = dc.clamp_pose(
            [a + b for a, b in zip(self.ready_pose, s.start_offsets, strict=True)], arm.joint_bounds
        )
        if screw:
            # 조이기 = wrist_roll 감소. 시뮬 주축 범위(±2π)를 다 쓰도록 위쪽 끝으로 돌려 둔다.
            # 주축은 TCP 자세를 바꾸지 않고, 손목 카메라는 주축 앞(wrist_link)에 있어
            # 화면도 그대로다
            start[4] = arm.joint_bounds[4][1] - ROLL_MARGIN
        try:  # 녹화 전: 차체를 정차 위치로, 팔을 시작 자세로
            self.drive_base(
                tuple(a + b for a, b in zip(self.stop_base, s.stop_offset, strict=True))
            )
            # 조이기 뒤에는 주축을 최대 2바퀴 되감아야 해서 녹화 밖 이동은 빠르게
            self.move_joints(checker, start, 1.0 if screw else s.speed_scale)
        except Abort as exc:
            log.warn(f"[{i}] 시작 자세로 못 감, 건너뜀: {exc}")
            return False

        try:  # 녹화 전: 장면(볼트·조명). 체결 지점 오프셋은 월드 기준
            bolt_world = self.scene_apply(s)
        except Abort as exc:
            log.warn(f"[{i}] 장면을 못 바꿈, 건너뜀: {exc}")
            return False
        base = self.base_in_world()
        a_world = self.bolt["approach"]
        target, approach = dc.world_to_base(base, bolt_world, a_world)
        approach = dc.tilt(dc.unit(approach), s.approach_yaw, s.approach_pitch)
        if screw:
            turn = dc.clamp_turn(
                self.q_now()[4], -2 * math.pi * self.loose_turns, arm.joint_bounds[4], ROLL_MARGIN
            )
            # 볼트를 돌 수 있는 만큼만 풀어 둔다 (끝에서 딱 안착). scene:=false 면 볼트를 못 옮겨 0
            lift = abs(turn) / (2 * math.pi) * self.screw_pitch if self.scene else 0.0
            # 비트 끝이 홈에 든 점: 머리 윗면(체결 지점에서 top)에서 engage_depth 아래
            seated_world = dc.standoff_point(
                bolt_world, a_world, self.bolt["top"] - self.engage_depth
            )
            seated = dc.world_to_base(base, seated_world, a_world)[0]
            loose = dc.world_to_base(base, dc.standoff_point(seated_world, a_world, lift), a_world)[
                0
            ]
            if self.scene:
                try:  # 녹화 전: 볼트를 풀린 자리에. 홈은 닿을 때의 비트 날개 방향에 맞춘다
                    q_touch = self.ik(
                        checker, arm, rng, loose, approach, roll=self.q_now()[4], tol=ENGAGE_TOL
                    )
                    self.screw_set(arm, s, lift, q_touch)
                    end = self.now() + 0.3  # 카메라가 한 번 이상 그리게 (시뮬 시간)
                    while self.now() < end:
                        time.sleep(0.01)
                except Abort as exc:
                    log.warn(f"[{i}] 볼트를 풀린 자리에 못 둠, 건너뜀: {exc}")
                    return False

        episode_id = ""
        if self.record:
            res = self.call(
                self.start_cli,
                StartEpisode.Request(
                    task=self.task,
                    split=self.split,
                    operator_name="auto_demo",
                    notes=json.dumps({"auto_demo": s.to_dict()}),
                ),
            )
            if not res.success:
                raise RuntimeError(f"녹화 시작 실패: {res.message}")
            episode_id = res.episode_id
        # 끝까지 가야 SUCCESS. Ctrl-C 등 예외로 빠져도 실패로 닫힌다
        outcome, why = StopEpisode.Request.FAILURE, "중단됨"
        try:
            self.move_ee(
                checker,
                arm,
                rng,
                dc.standoff_point(target, approach, self.approach_standoff),
                approach,
                s.speed_scale,
                # 주축은 TCP 자세를 바꾸지 않으므로 접근 중에도 돌리지 않는다. 풀어 두면 IK 가 고른
                # 값으로 미리 돌아가 체결 회전 양이 에피소드마다 달라졌다 (11/04 VM: -170~-286°)
                roll=self.q_now()[4],
            )
            roll = self.q_now()[4]  # 닿기·물러나기도 손목 회전을 그대로 둔다
            touch = loose if screw else dc.standoff_point(target, approach, self.touch_standoff)
            self.move_ee(
                checker,
                arm,
                rng,
                touch,
                approach,
                s.speed_scale,
                roll=roll,
                tol=ENGAGE_TOL if screw else None,
            )
            err = float(np.linalg.norm(arm.tcp(np.array(self.q_now()))[:3, 3] - touch))
            if err > self.pos_tol:
                raise Abort(f"닿기 오차 {err * 1000:.1f} mm")
            q = self.q_now()
            left = 0.0
            if screw:
                turn, left = self.fasten_screw(
                    checker, arm, rng, s, q, turn, seated, approach, lift
                )
                if left > SEAT_TOL:
                    raise Abort(f"볼트가 다 안 조여짐 (남은 높이 {left * 1000:.2f} mm)")
            else:
                turn = dc.clamp_turn(q[4], self.fasten_turn, arm.joint_bounds[4])
                spin = [(t, q[:4] + [v]) for t, v in dc.ramp(q[4], turn, s.dwell, self.rate)]
                self.stream(spin)
            self.move_ee(
                checker,
                arm,
                rng,
                dc.standoff_point(target, approach, self.approach_standoff),
                approach,
                s.speed_scale,
                roll=self.q_now()[4],
            )
            # 실물 5번 관절은 끝없이 도는 주축이라 조인 뒤 되감지 않는다. 손목 회전은 그대로 두고
            # 나머지만 준비 자세로 (되감기는 다음 에피소드 시작 자세로 갈 때, 녹화 밖에서)
            back = self.ready_pose[:4] + [self.q_now()[4]]
            self.move_joints(checker, dc.clamp_pose(back, arm.joint_bounds), s.speed_scale)
            outcome, why = StopEpisode.Request.SUCCESS, ""
            done = f", 볼트 {abs(turn) / (2 * math.pi):.2f}바퀴 조임" if screw else ""
            if screw and self.scene:
                done += f" (남은 높이 {left * 1000:.2f} mm)"
            log.info(
                f"[{i}] 성공: 닿기 오차 {err * 1000:.1f} mm, 회전 {turn:.2f} rad{done},"
                f" 시뮬 {self.now() - t_start:.1f} s"
            )
        except Abort as exc:
            why = str(exc)
            log.warn(f"[{i}] 실패: {why}")
        finally:
            if self.record and rclpy.ok():
                res = self.call(self.stop_cli, StopEpisode.Request(outcome=outcome, notes=why))
                log.info(f"[{i}] 녹화 종료 {episode_id}: {res.message or res.path}")
        if outcome != StopEpisode.Request.SUCCESS:
            # 다음 에피소드를 위해 준비 자세로 돌아간다 (녹화 밖)
            try:
                self.move_joints(
                    checker, dc.clamp_pose(self.ready_pose, arm.joint_bounds), self.speed
                )
            except Abort as exc:
                log.warn(f"준비 자세 복귀 실패: {exc}")
        return outcome == StopEpisode.Request.SUCCESS


def main():
    rclpy.init()
    node = AutoDemo()
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    threading.Thread(target=executor.spin, daemon=True).start()
    checker = Checker()  # IK 충돌 검사·FK·MoveIt 계획용 (메인 스레드에서만 돌린다)
    try:
        checker.wait_ready()
        arm = ArmFK(checker.urdf)
        checker.check_fk(arm, np.random.default_rng(0))
        # 관절 범위(회전량·자세 자르기)와 IK 탐색 범위를 나눈다. 시뮬 주축은 ±2π 지만(-79)
        # 주축 각도는 TCP 자세를 바꾸지 않으므로, IK 는 한 바퀴 안(±π)에서만 고른다. 넓게 두면
        # 접근 단계에서 -5.4 rad 같은 값을 골라 체결 회전 여유가 없어졌다 (11/04 VM)
        arm.joint_bounds = list(arm.bounds)
        # IK 해가 관절 한계에 딱 붙으면 시뮬 관절이 한계를 조금 넘어 MoveIt 이 다음 계획을
        # "Start state out of bounds" 로 거부한다 (11/16 VM, 110 mm 비트를 볼트 홈에 넣을 때
        # wrist_flex)
        arm.bounds = [(lo + IK_LIMIT_MARGIN, hi - IK_LIMIT_MARGIN) for lo, hi in arm.bounds]
        lo, hi = arm.bounds[4]
        arm.bounds[4] = (max(lo, -math.pi), min(hi, math.pi))
        node.wait_inputs()
        if node.scene:
            node.scene_load()
        ok = 0
        for i in range(node.episodes):
            ok += node.episode(checker, arm, i)
        node.get_logger().info(f"끝: {node.episodes}개 중 성공 {ok}개")
    except KeyboardInterrupt:
        pass
    finally:
        if node.scene_base and rclpy.ok():
            node.scene_restore()
        checker.destroy_node()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
