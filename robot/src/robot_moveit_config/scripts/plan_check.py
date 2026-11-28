#!/usr/bin/env python3
"""demo.launch.py 를 띄운 상태에서 MoveIt 동작을 확인한다.

ros2 run robot_moveit_config plan_check.py plan               # 이름 자세·무작위 자세로 계획+실행
ros2 run robot_moveit_config plan_check.py ik [-n 200]         # FK 자세를 IK로 되푸는 비율
ros2 run robot_moveit_config plan_check.py collision-matrix [-n 5000]
    # 무작위 자세 샘플링으로 SRDF 충돌 무시 쌍(Default/Never) 후보 출력
"""

import argparse
import itertools
import math
import random
import sys
import time
import xml.etree.ElementTree as ET

import rclpy
from geometry_msgs.msg import PoseStamped
from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import Constraints, JointConstraint, MotionPlanRequest, RobotState
from moveit_msgs.srv import GetPositionFK, GetPositionIK, GetStateValidity
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from sensor_msgs.msg import JointState
from std_msgs.msg import String

ARM_JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
GRIPPER_JOINT = "gripper"
TCP = "gripper_frame_link"
FRAME = "base_footprint"


class Checker(Node):
    def __init__(self):
        super().__init__("plan_check")
        self.urdf = None
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, "/robot_description", self._on_urdf, qos)
        self.move_group = ActionClient(self, MoveGroup, "/move_action")
        self.fk = self.create_client(GetPositionFK, "/compute_fk")
        self.ik = self.create_client(GetPositionIK, "/compute_ik")
        self.validity = self.create_client(GetStateValidity, "/check_state_validity")
        self.joints = {}
        self.create_subscription(JointState, "/joint_states", self._on_joints, 10)

    def _on_joints(self, msg):
        self.joints.update(zip(msg.name, msg.position, strict=False))

    def final_error(self, goal, settle=0.5):
        """실행이 끝나고 settle 초 뒤 /joint_states 와 목표의 최대 관절 오차 [rad]"""
        end = time.monotonic() + settle
        while time.monotonic() < end:
            rclpy.spin_once(self, timeout_sec=0.05)
        return max(abs(self.joints.get(name, math.nan) - pos) for name, pos in goal.items())

    def _on_urdf(self, msg):
        self.urdf = msg.data

    def wait_ready(self, timeout=30.0):
        end = time.monotonic() + timeout
        while self.urdf is None and time.monotonic() < end:
            rclpy.spin_once(self, timeout_sec=0.1)
        if self.urdf is None:
            sys.exit("/robot_description 을 받지 못함 (demo.launch.py 실행 중인지 확인)")
        if not self.move_group.wait_for_server(timeout_sec=timeout):
            sys.exit("move_group 액션 서버 없음")
        for client in (self.fk, self.ik, self.validity):
            client.wait_for_service(timeout_sec=timeout)

    def limits(self):
        """URDF의 회전 관절 범위 {이름: (하한, 상한)}"""
        result = {}
        for joint in ET.fromstring(self.urdf).iter("joint"):
            limit = joint.find("limit")
            if joint.get("type") == "revolute" and limit is not None:
                result[joint.get("name")] = (float(limit.get("lower")), float(limit.get("upper")))
        return result

    def call(self, client, request):
        future = client.call_async(request)
        rclpy.spin_until_future_complete(self, future)
        return future.result()

    def state(self, positions):
        rs = RobotState()
        rs.joint_state = JointState(name=list(positions), position=list(positions.values()))
        return rs

    def move(self, group, goal):
        """관절 목표로 계획+실행. (성공 여부, 계획+실행 경과 시간[s])"""
        start = time.monotonic()
        req = MotionPlanRequest(
            group_name=group, num_planning_attempts=3, allowed_planning_time=5.0
        )
        req.max_velocity_scaling_factor = 0.3
        req.max_acceleration_scaling_factor = 0.3
        req.goal_constraints.append(
            Constraints(
                joint_constraints=[
                    JointConstraint(
                        joint_name=name,
                        position=pos,
                        tolerance_above=1e-3,
                        tolerance_below=1e-3,
                        weight=1.0,
                    )
                    for name, pos in goal.items()
                ]
            )
        )
        msg = MoveGroup.Goal(request=req)
        msg.planning_options.plan_only = False
        send = self.move_group.send_goal_async(msg)
        rclpy.spin_until_future_complete(self, send)
        handle = send.result()
        if not handle.accepted:
            return False, 0.0
        res_future = handle.get_result_async()
        rclpy.spin_until_future_complete(self, res_future)
        res = res_future.result().result
        return res.error_code.val == 1, time.monotonic() - start

    def tcp_pose(self, positions):
        req = GetPositionFK.Request(fk_link_names=[TCP], robot_state=self.state(positions))
        req.header.frame_id = FRAME
        res = self.call(self.fk, req)
        return res.pose_stamped[0] if res.error_code.val == 1 else None

    def solve_ik(self, pose: PoseStamped, seed):
        req = GetPositionIK.Request()
        req.ik_request.group_name = "arm"
        req.ik_request.ik_link_name = TCP
        req.ik_request.pose_stamped = pose
        req.ik_request.robot_state = self.state(seed)
        req.ik_request.avoid_collisions = True
        req.ik_request.timeout.nanosec = 100_000_000
        res = self.call(self.ik, req)
        if res.error_code.val != 1:
            return None
        js = res.solution.joint_state
        return {n: p for n, p in zip(js.name, js.position, strict=True) if n in ARM_JOINTS}

    def contacts(self, positions):
        req = GetStateValidity.Request(robot_state=self.state(positions))  # 그룹 미지정 = 로봇 전체
        res = self.call(self.validity, req)
        return {tuple(sorted((c.contact_body_1, c.contact_body_2))) for c in res.contacts}


def random_arm(limits, rng):
    return {j: rng.uniform(*limits[j]) for j in ARM_JOINTS}


def cmd_plan(node, args):
    rng = random.Random(args.seed)
    limits = node.limits()
    goals = [("arm", "home", {j: 0.0 for j in ARM_JOINTS})]
    goals += [("gripper", "open", {GRIPPER_JOINT: 1.0}), ("gripper", "close", {GRIPPER_JOINT: 0.0})]
    added = 0
    while added < args.n:
        goal = random_arm(limits, rng)
        if node.contacts(goal):
            continue  # 자기 충돌 자세는 목표에서 제외
        goals.append(("arm", f"random{added + 1}", goal))
        added += 1
    goals.append(("arm", "home", {j: 0.0 for j in ARM_JOINTS}))

    ok_count = 0
    worst = 0.0
    for group, name, goal in goals:
        ok, t = node.move(group, goal)
        ok_count += ok
        err = node.final_error(goal)
        if ok:
            worst = max(worst, err)
        print(
            f"{'OK  ' if ok else 'FAIL'} {group:7s} {name:8s} {t:.2f}s"
            f"  끝 오차 {err * 1000:.1f} mrad"
        )
    print(
        f"\n계획+실행 성공 {ok_count}/{len(goals)}, 끝 오차 최대 {worst * 1000:.1f} mrad (0.5 s 뒤)"
    )
    return ok_count == len(goals)


def cmd_ik(node, args):
    rng = random.Random(args.seed)
    limits = node.limits()
    seed = {j: 0.0 for j in ARM_JOINTS}
    tried = solved = 0
    pos_err = []
    while tried < args.n:
        target = random_arm(limits, rng)
        if node.contacts(target):
            continue
        pose = node.tcp_pose(target)
        if pose is None:
            continue
        tried += 1
        sol = node.solve_ik(pose, seed)
        if sol is None:
            continue
        solved += 1
        got = node.tcp_pose(sol).pose.position
        want = pose.pose.position
        pos_err.append(math.dist((got.x, got.y, got.z), (want.x, want.y, want.z)))
    print(f"IK 성공 {solved}/{tried} ({100 * solved / max(tried, 1):.1f}%)")
    if pos_err:
        pos_err.sort()
        print(
            f"위치 오차 [mm] 중앙값 {1000 * pos_err[len(pos_err) // 2]:.2f}, "
            f"최대 {1000 * pos_err[-1]:.2f}"
        )
    return solved == tried


def cmd_collision_matrix(node, args):
    """Setup Assistant 방식: 기본 자세에서 닿으면 Default, 샘플 내내 안 닿으면 Never."""
    rng = random.Random(args.seed)
    limits = node.limits()
    srdf_disabled = set()
    for line in open(args.srdf, encoding="utf-8"):
        if "disable_collisions" in line:
            el = ET.fromstring(line.strip())
            srdf_disabled.add(tuple(sorted((el.get("link1"), el.get("link2")))))

    links = sorted(
        link.get("name")
        for link in ET.fromstring(node.urdf).iter("link")
        if link.find("collision") is not None
    )
    candidates = {p for p in itertools.combinations(links, 2)} - srdf_disabled

    default = node.contacts({j: 0.0 for j in ARM_JOINTS + [GRIPPER_JOINT]}) & candidates
    seen = set(default)
    for _ in range(args.n):
        positions = random_arm(limits, rng)
        positions[GRIPPER_JOINT] = rng.uniform(*limits[GRIPPER_JOINT])
        seen |= node.contacts(positions)
    never = candidates - seen

    print(f"<!-- 샘플 {args.n}개, 충돌 형상 링크 {len(links)}개 -->")
    for a, b in sorted(default):
        print(f'  <disable_collisions link1="{a}" link2="{b}" reason="Default" />')
    for a, b in sorted(never):
        print(f'  <disable_collisions link1="{a}" link2="{b}" reason="Never" />')
    print(f"<!-- 검사 유지 쌍: {sorted(seen - default)} -->")
    return True


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("-n", type=int, default=5, help="무작위 목표 개수")
    p = sub.add_parser("ik")
    p.add_argument("-n", type=int, default=200)
    p = sub.add_parser("collision-matrix")
    p.add_argument("-n", type=int, default=5000)
    p.add_argument("--srdf", required=True, help="현재 SRDF 경로 (이미 무시 중인 쌍 제외용)")
    for p in sub.choices.values():
        p.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()

    rclpy.init()
    node = Checker()
    node.wait_ready()
    commands = {"plan": cmd_plan, "ik": cmd_ik, "collision-matrix": cmd_collision_matrix}
    ok = commands[args.cmd](node, args)
    node.destroy_node()
    rclpy.shutdown()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
