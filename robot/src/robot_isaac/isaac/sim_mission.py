#!/usr/bin/env python3
"""시뮬 로봇(sim-01)의 MQTT 지시 실행 노드 — 이번 주 MVP 용.

서버(또는 robot/tools/mock_server)가 MQTT 로 보낸 지시(order)를 받아 Isaac 의 팔로 실행하고
state·event 를 돌려준다. 메시지 형식은 Docs/spec/robot-server-protocol.md 를 따른다.
시뮬 전용 노드다 (실기에는 설치하지 않는다). 지시 처리(mission_core)와 MQTT 연결(mission_link)은
실물 mqtt_bridge.py 와 공용이라 mm_connectivity 에 있다.

  ros2 run robot_isaac sim_mission.py --ros-args --params-file <robot_isaac>/config/sim_mission.yaml

MVP 범위 (주행·툴체인 없음, 팔로 하는 단순 수리):
- 로봇은 Isaac 에서 설비 정차 구역에 스폰되어 있다 (isaac_up.sh ISAAC_SPAWN). 지시의 설비가
  docked_equipment 가 아니면 NAVIGATE·DOCK 을 실패로 보고한다
- CHANGE_BIT·NAVIGATE·DOCK·UNDOCK 은 움직이지 않고 바로 성공 (규격 5.1: 이미 달려 있거나 도킹해
  있으면 바로 성공). detail 에 생략했다고 남긴다
- FASTEN: 볼트마다 접근 → 닿기 → 체결 흉내(fasten_dwell 동안 대기) → 물러나기, 끝나면 팔 접기.
  주축 회전·토크는 없다 (FASTEN_RESULT revolutions 0, stopReason SIMULATED)
- CHECK_BOLT: 볼트마다 보기 자세로 팔을 옮기고 INSPECTION_RESULT. 마킹 인식이 없어 결과는
  ALIGNED·OK 이고, loose_bolts 에 적은 볼트는 점검 지시에서만 MISALIGNED·LOOSE_SUSPECTED
  (서버 판정 경로 시험용)
- 설비 DISABLED 인터록(NG_EQUIPMENT_RUNNING)은 설비 시뮬이 없어 보지 않는다
- 팔은 /move_end_effector(ee_goal_server.py) 와 MoveIt /move_action 으로 움직인다.
  움직이는 중 멈추기(일시정지·취소)는 하지 않는다. 정지 로직이라 사람이 정한다 (CLAUDE.md)
"""

import math
import os
import sys
import threading
import time

import rclpy
from ament_index_python.packages import get_package_prefix, get_package_share_directory
from mm_interfaces.action import MoveEndEffector
from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import Constraints, JointConstraint, MotionPlanRequest
from nav_msgs.msg import Odometry
from rclpy.action import ActionClient
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from sdf_world import station_targets

# 지시 처리 코어·MQTT 연결은 실물 mqtt_bridge 와 공용이라 mm_connectivity 에 있다
sys.path.insert(0, os.path.join(get_package_prefix("mm_connectivity"), "lib", "mm_connectivity"))
from mission_core import DEFAULT_BITS, MissionCore, StepOutcome  # noqa: E402
from mission_link import Broker, MissionLink  # noqa: E402

FRAME = "base_footprint"
ARM_HOME = {  # robot_moveit_config SRDF 의 home
    "shoulder_pan": 0.0,
    "shoulder_lift": 0.0,
    "elbow_flex": 0.0,
    "wrist_flex": 0.0,
    "wrist_roll": 0.0,
}
ACTION_TIMEOUT = 120.0  # [s] 팔 동작 하나 (시뮬 실시간 배율 약 0.6)


def pairs(items: list) -> dict:
    """["a:b", ...] → {"a": "b"} (ROS 파라미터는 중첩 사전을 못 받는다)"""
    out = {}
    for item in items:
        key, _, value = item.partition(":")
        if key and value:
            out[key.strip()] = value.strip()
    return out


def wait_future(future, timeout: float):
    done = threading.Event()
    future.add_done_callback(lambda _: done.set())
    if not done.wait(timeout):
        return None
    return future.result()


class SimMission(Node):
    def __init__(self):
        super().__init__("sim_mission")
        p = self.declare_parameter
        self.robot_id = p("robot_id", "sim-01").value
        self.docked = p("docked_equipment", "eq-lin-01").value
        # 월드 기준 x, y [m], yaw [rad]. Isaac 의 --spawn(ISAAC_SPAWN)과 같은 값
        x, y, yaw = (float(v) for v in p("spawn", "0.925,0,0").value.split(","))
        self.spawn = (x, y, yaw)
        self.approach_standoff = p("approach_standoff", 0.02).value  # sim_mission.yaml 주석
        self.touch_standoff = p("touch_standoff", 0.006).value
        self.view_standoff = p("view_standoff", 0.02).value
        self.fasten_dwell = p("fasten_dwell", 2.0).value
        self.max_retries = p("max_retries", 1).value
        p("loose_bolts", [""])  # 실행 중 ros2 param set 으로 바꿀 수 있게 매번 읽는다
        sdf = p("sdf", "").value or os.path.join(
            get_package_share_directory("robot_description"), "worlds", "factory.sdf"
        )
        stations = station_targets(sdf)
        equipment = pairs(p("equipment_station", ["eq-lin-01:station_2"]).value)
        bolts = pairs(p("bolt_station", ["eq-lin-01-b01:station_2"]).value)
        self.bolt_targets = {b: stations[s] for b, s in bolts.items() if s in stations}
        self.bolt_equipment = {b: e for b in bolts for e, s in equipment.items() if s == bolts[b]}
        missing = set(bolts) - set(self.bolt_targets)
        if missing:
            raise ValueError(f"SDF 에 없는 설비: {sorted(missing)}")

        group = ReentrantCallbackGroup()
        self.ee = ActionClient(self, MoveEndEffector, "move_end_effector", callback_group=group)
        self.move_group = ActionClient(self, MoveGroup, "move_action", callback_group=group)
        self.truth = None  # 스폰 자세 기준 실제 차체 위치 (x, y, z, yaw)
        self.create_subscription(
            Odometry, "sim/ground_truth", self._on_truth, 10, callback_group=group
        )

        handlers = {
            "CHANGE_BIT": self.change_bit,
            "NAVIGATE": self.navigate,
            "DOCK": self.dock,
            "UNDOCK": self.skip("주행 없음: 언도킹 생략"),
            "FASTEN": self.fasten,
            "CHECK_BOLT": self.check_bolt,
        }
        self.link = MissionLink(self.robot_id, self.get_logger())
        self.core = MissionCore(
            self.robot_id,
            self.link.publish,
            handlers,
            known_bits=p("known_bits", list(DEFAULT_BITS)).value,
            initial_bit=p("initial_bit", "HEX3").value or None,
            pose=self.world_pose,
        )
        self.link.core = self.core
        self.broker = Broker(
            host=p("broker_host", "localhost").value,
            port=p("broker_port", 1883).value,
            transport=p("transport", "tcp").value,
            ws_path=p("ws_path", "/mqtt").value,
            tls=p("tls", False).value,
            username=p("username", "").value,
        )

    # ---- 위치 ----
    def _on_truth(self, msg):
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        self.truth = (p.x, p.y, p.z, yaw)

    def _base_in_world(self):
        """(x, y, z, yaw). IsaacComputeOdometry 는 시작 자세 기준이라 스폰 자세에 이어 붙인다."""
        if self.truth is None:
            return None
        sx, sy, syaw = self.spawn
        tx, ty, tz, tyaw = self.truth
        c, s = math.cos(syaw), math.sin(syaw)
        return (sx + c * tx - s * ty, sy + s * tx + c * ty, tz, syaw + tyaw)

    def world_pose(self):
        b = self._base_in_world()
        if b is None:
            return None
        return {"x": round(b[0], 4), "y": round(b[1], 4), "theta": round(b[3], 4)}

    def to_base(self, point, vector):
        """월드 기준 점·방향을 base_footprint 기준으로"""
        x, y, z, yaw = self._base_in_world()
        c, s = math.cos(yaw), math.sin(yaw)
        dx, dy = point[0] - x, point[1] - y
        local = (c * dx + s * dy, -s * dx + c * dy, point[2] - z)
        vec = (c * vector[0] + s * vector[1], -s * vector[0] + c * vector[1], vector[2])
        return local, vec

    # ---- 팔 ----
    def move_ee(self, point, approach):
        """(성공, 사유). point·approach 는 base_footprint 기준"""
        if not self.ee.wait_for_server(timeout_sec=5.0):
            return False, "move_end_effector 서버 없음 (ee_goal_server.py)"
        goal = MoveEndEffector.Goal()
        goal.target.header.frame_id = FRAME
        goal.target.point.x, goal.target.point.y, goal.target.point.z = point
        goal.approach.x, goal.approach.y, goal.approach.z = approach
        handle = wait_future(self.ee.send_goal_async(goal), 10.0)
        if handle is None or not handle.accepted:
            return False, "목표 거절"
        res = wait_future(handle.get_result_async(), ACTION_TIMEOUT)
        if res is None:
            return False, f"{ACTION_TIMEOUT:.0f} s 안에 끝나지 않음"
        r = res.result
        if r.code != MoveEndEffector.Result.SUCCESS:
            return False, f"code {r.code} {r.reason}"
        return True, f"오차 {r.position_error * 1000:.1f} mm"

    def go_home(self):
        if not self.move_group.wait_for_server(timeout_sec=5.0):
            return False, "move_action 서버 없음"
        req = MotionPlanRequest(
            group_name="arm", num_planning_attempts=2, allowed_planning_time=5.0
        )
        req.max_velocity_scaling_factor = 0.3
        req.goal_constraints.append(
            Constraints(
                joint_constraints=[
                    JointConstraint(
                        joint_name=n,
                        position=v,
                        tolerance_above=1e-3,
                        tolerance_below=1e-3,
                        weight=1.0,
                    )
                    for n, v in ARM_HOME.items()
                ]
            )
        )
        for _ in range(3):  # OMPL 은 무작위라 가끔 실패한다
            handle = wait_future(self.move_group.send_goal_async(MoveGroup.Goal(request=req)), 10.0)
            if handle is None or not handle.accepted:
                continue
            res = wait_future(handle.get_result_async(), ACTION_TIMEOUT)
            if res is not None and res.result.error_code.val == 1:
                return True, ""
        return False, "팔 접기 실패"

    def arm_sequence(self, bolt, standoffs):
        """볼트 앞 standoffs[i] [m] 지점들을 차례로 간다. (성공, 재시도 횟수, 사유)"""
        t = self.bolt_targets[bolt]
        target, approach = self.to_base(t["target"], t["approach"])
        norm = math.sqrt(sum(a * a for a in approach))
        approach = tuple(a / norm for a in approach)
        retries = 0
        for label, d in standoffs:
            point = tuple(target[i] - d * approach[i] for i in range(3))
            for attempt in range(self.max_retries + 1):
                ok, why = self.move_ee(point, approach)
                self.get_logger().info(f"{bolt} {label}: {'완료' if ok else '실패'} {why}")
                if ok:
                    break
                retries = attempt + 1
            else:
                return False, retries, f"{bolt} {label} 실패: {why}"
            if label == "체결":
                time.sleep(self.fasten_dwell)
        return True, retries, ""

    # ---- 단계 ----
    def skip(self, detail):
        return lambda step, order, emit: StepOutcome(True, detail=detail)

    def change_bit(self, step, order, emit):
        bit = step.get("params", {}).get("bitId") or order.get("bitId")
        emit("BIT_CHANGE_RESULT", {"bitId": bit, "result": "OK"})
        return StepOutcome(True, detail="툴체인 없음: 비트 교체 생략")

    def _at_equipment(self, equipment):
        return equipment == self.docked

    def navigate(self, step, order, emit):
        target = step.get("params", {}).get("target", "")
        if target == "home" or self._at_equipment(target.removesuffix(".dock")):
            return StepOutcome(True, detail="주행 없음: 이동 생략")
        return StepOutcome(False, "NAV_FAILED", f"주행 없음: 로봇은 {self.docked} 앞에 있다")

    def dock(self, step, order, emit):
        equipment = step.get("params", {}).get("equipmentId") or order.get("equipmentId")
        if self._at_equipment(equipment):
            return StepOutcome(True, detail="주행 없음: 도킹 생략 (스폰 위치)")
        return StepOutcome(False, "DOCK_FAILED", f"로봇은 {self.docked} 앞에 있다")

    def _bolts(self, step):
        bolts = step.get("params", {}).get("boltIds") or []
        unknown = [b for b in bolts if b not in self.bolt_targets]
        return bolts, unknown

    def fasten(self, step, order, emit):
        bolts, unknown = self._bolts(step)
        if unknown:
            return StepOutcome(False, "FASTEN_FAILED", f"위치를 모르는 볼트: {unknown}")
        if self.truth is None:
            return StepOutcome(False, "INTERNAL_ERROR", "/sim/ground_truth 없음")
        bit = step.get("params", {}).get("bitId") or order.get("bitId")
        total_retries = 0
        for bolt in bolts:
            t0 = time.monotonic()
            ok, retries, why = self.arm_sequence(
                bolt,
                [
                    ("접근", self.approach_standoff),
                    ("체결", self.touch_standoff),
                    ("물러나기", self.approach_standoff),
                ],
            )
            total_retries += retries
            emit(
                "FASTEN_RESULT",
                {
                    "equipmentId": self.bolt_equipment.get(bolt, order.get("equipmentId")),
                    "boltId": bolt,
                    "bitId": bit,
                    "revolutions": 0.0,
                    "stopReason": "SIMULATED",
                    "torqueLimit": None,
                    "bitTableVersion": None,
                    "durationMs": int((time.monotonic() - t0) * 1000),
                    "result": "OK" if ok else "NG",
                },
            )
            if not ok:
                self.go_home()
                return StepOutcome(False, "FASTEN_FAILED", why, total_retries)
        ok, why = self.go_home()
        if not ok:
            return StepOutcome(False, "FASTEN_FAILED", why, total_retries)
        return StepOutcome(
            True, detail="시뮬: 접근·닿기·물러나기 (주축 회전 없음)", retries=total_retries
        )

    def check_bolt(self, step, order, emit):
        bolts, unknown = self._bolts(step)
        if unknown:
            return StepOutcome(False, "INSPECT_FAILED", f"위치를 모르는 볼트: {unknown}")
        if self.truth is None:
            return StepOutcome(False, "INTERNAL_ERROR", "/sim/ground_truth 없음")
        total_retries = 0
        for bolt in bolts:
            ok, retries, why = self.arm_sequence(bolt, [("보기", self.view_standoff)])
            total_retries += retries
            if not ok:
                self.go_home()
                return StepOutcome(False, "INSPECT_FAILED", why, total_retries)
            loose_bolts = set(self.get_parameter("loose_bolts").value) - {""}
            loose = order.get("orderType") == "INSPECTION" and bolt in loose_bolts
            emit(
                "INSPECTION_RESULT",
                {
                    "equipmentId": self.bolt_equipment.get(bolt, order.get("equipmentId")),
                    "boltId": bolt,
                    "torqueMark": "MISALIGNED" if loose else "ALIGNED",
                    "robotVerdict": "LOOSE_SUSPECTED" if loose else "OK",
                    "evidence": [],
                },
            )
        ok, why = self.go_home()
        if not ok:
            return StepOutcome(False, "INSPECT_FAILED", why, total_retries)
        return StepOutcome(
            True, detail="시뮬: 마킹 인식 없음 (설정값으로 보고)", retries=total_retries
        )


def main():
    rclpy.init()
    node = SimMission()
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    threading.Thread(target=executor.spin, daemon=True).start()
    threading.Thread(target=node.link.state_loop, args=(rclpy.ok,), daemon=True).start()
    node.link.connect(node.broker)
    try:
        node.link.run_orders(rclpy.ok)
    except KeyboardInterrupt:
        pass
    finally:
        node.link.close()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
