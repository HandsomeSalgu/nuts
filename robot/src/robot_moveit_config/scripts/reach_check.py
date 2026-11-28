#!/usr/bin/env python3
"""정차 위치별 설비 체결 지점 도달성 검증 (FR-24).

demo.launch.py 를 띄운 상태에서 실행한다.

  ros2 run robot_moveit_config reach_check.py                       # 기본: factory.sdf, 설비 전부
  ros2 run robot_moveit_config reach_check.py --station 2 --step 0.05 --yaw 0 --csv /tmp/reach.csv

판정 순서 (정차 자세 하나마다)
  1. 정차 자세: 정차 구역(world 의 station_<n>_stop_zone) 안을 격자로, 방향은 ±yaw 로 샘플링
  2. 월드의 고정 물체 전부(모든 설비·벽)와 바닥을 planning scene 에 충돌 물체로 넣는다
     (판정 중인 설비의 체결 대상은 닿아야 하므로 제외. 이웃 설비의 체결 대상은 넣는다)
  3. 차체가 설비와 겹치면 "정차 불가"
  4. TCP(gripper_frame_link)를 체결 지점에, TCP z축을 접근 방향(체결 대상 링크의 +x.
     회전이 없으면 설비 쪽 +x_station, station_2 는 위에서 아래)에 맞추는
     관절값을 수치 최적화로 구한다. 팔이 5축이라 접근 방향은 정확히 못 맞출 수 있어
     오차를 따로 본다.
  5. 위치 오차 ≤ --pos-tol, 접근 방향 오차 ≤ --ang-tol, 충돌 없음
     → MoveIt 으로 경로 계획까지 성공하면 "도달"
  6. [재조정] 차체가 제자리(구동축 중심)에서 최대 ±45° 회전해 오차를 줄일 수 있다고 보고
     1~5를 다시 한다.
     팔이 5축이라 좌우로 어긋나면 접근 방향이 틀어지는데, 이를 베이스 회전으로 보정하는 경우다.

판정 기준 (요구사항 미결 2 결정): 작업 공간 안에서 팔 경로 계획이 가능하면 성공.
접근 방향 허용 10° (10/28 결정). 정차 방향 오차 ±10° 는 가정값이다.
"""

import argparse
import csv
import math
import sys
import time
import xml.etree.ElementTree as ET

import numpy as np
import rclpy
from ament_index_python.packages import get_package_share_directory
from geometry_msgs.msg import Pose
from moveit_msgs.action import MoveGroup
from moveit_msgs.msg import (
    CollisionObject,
    Constraints,
    JointConstraint,
    MotionPlanRequest,
    PlanningScene,
    RobotState,
)
from moveit_msgs.srv import ApplyPlanningScene, GetPositionFK, GetStateValidity
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from scipy.optimize import minimize
from scipy.spatial.transform import Rotation
from sensor_msgs.msg import JointState
from shape_msgs.msg import SolidPrimitive
from std_msgs.msg import String

ARM_JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
TCP = "gripper_frame_link"
FRAME = "base_footprint"
N_SEEDS = 8
MAX_REALIGN = math.radians(45)  # 베이스 재조정 회전 한계
# 차체에 붙은 링크: 정차 자세에서 이 링크가 설비와 겹치면 정차 자체가 불가
CHASSIS = {
    "base_link",
    "left_wheel_link",
    "right_wheel_link",
    "caster_front_link",
    "caster_rear_link",
    "ee_rack_body_link",
}


# ---------- 좌표 변환 ----------
def tf(xyz=(0, 0, 0), rpy=(0, 0, 0)):
    m = np.eye(4)
    m[:3, :3] = Rotation.from_euler("xyz", rpy).as_matrix()
    m[:3, 3] = xyz
    return m


PRIMITIVE = {
    "box": SolidPrimitive.BOX,
    "cylinder": SolidPrimitive.CYLINDER,
    "sphere": SolidPrimitive.SPHERE,
}

# 바닥: 윗면을 z=-3 mm 에 둔다 (바퀴·캐스터가 z=0 에 닿아 있어 0 에 두면 항상 충돌로 잡힌다)
GROUND = ("ground", tf((0, 0, -0.008)), "box", [4.0, 4.0, 0.01])


def parse_pose(text):
    v = [float(x) for x in (text or "0 0 0 0 0 0").split()]
    return tf(v[:3], v[3:])


def to_pose(m):
    p = Pose()
    p.position.x, p.position.y, p.position.z = m[:3, 3]
    q = Rotation.from_matrix(m[:3, :3]).as_quat()
    p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w = q
    return p


# ---------- 팔 FK (URDF 직접 계산, 시작할 때 /compute_fk 와 대조) ----------
class ArmFK:
    def __init__(self, urdf):
        root = ET.fromstring(urdf)
        self.by_child = {j.find("child").get("link"): j for j in root.findall("joint")}
        self.limits = {}
        for j in root.findall("joint"):
            lim = j.find("limit")
            if j.get("type") == "revolute" and lim is not None:
                self.limits[j.get("name")] = (float(lim.get("lower")), float(lim.get("upper")))
        # TCP 에서 루트까지 거슬러 올라가며 (고정 변환, 관절 이름, 축) 목록을 만든다
        chain, link = [], TCP
        while link in self.by_child:
            j = self.by_child[link]
            o = j.find("origin")
            fixed = (
                parse_pose(None)
                if o is None
                else tf(
                    [float(x) for x in (o.get("xyz") or "0 0 0").split()],
                    [float(x) for x in (o.get("rpy") or "0 0 0").split()],
                )
            )
            axis = None
            if j.get("type") in ("revolute", "continuous"):
                axis = np.array([float(x) for x in j.find("axis").get("xyz").split()])
            chain.append((fixed, j.get("name"), axis))
            link = j.find("parent").get("link")
        self.chain = chain[::-1]
        self.bounds = [self.limits[j] for j in ARM_JOINTS]

    def tcp(self, q):
        """q: ARM_JOINTS 순서 배열 -> base_footprint 기준 TCP 4x4.
        최적화에서 수만 번 불리므로 scipy Rotation 대신 numpy 만 쓴다."""
        qd = dict(zip(ARM_JOINTS, q, strict=True))
        m = np.eye(4)
        for fixed, name, axis in self.chain:
            m = m @ fixed
            if axis is not None:
                m = m @ rot(axis, qd.get(name, 0.0))
        return m


def rot(axis, angle):
    """축-각 회전 4x4 (로드리게스)"""
    x, y, z = axis
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    m = np.eye(4)
    m[:3, :3] = np.eye(3) + math.sin(angle) * k + (1 - math.cos(angle)) * (k @ k)
    return m


# ---------- 월드(SDF)에서 설비·정차 구역 읽기 ----------
def parse_geometry(geom):
    """SDF <geometry> -> (종류, 치수). 치수 순서는 MoveIt SolidPrimitive 와 같다
    (box [x y z], cylinder [높이 반지름], sphere [반지름]). 그 밖의 형상은 None"""
    box = geom.find("box/size")
    if box is not None:
        return "box", [float(x) for x in box.text.split()]
    cyl = geom.find("cylinder")
    if cyl is not None:
        return "cylinder", [float(cyl.findtext("length")), float(cyl.findtext("radius"))]
    sph = geom.find("sphere")
    if sph is not None:
        return "sphere", [float(sph.findtext("radius"))]
    return None


def load_world(sdf):
    """월드의 고정(static) 모델 충돌 형상 전부.
    [(id, world 4x4, 종류, 치수, 모델 이름, 체결 대상 여부)]
    바닥(ground_plane)은 GROUND 로 따로 넣는다.
    움직이는 모델(거치대 위 공구)은 로봇과 같이 다니므로 뺀다.
    sdf: 파일 경로 또는 이미 읽은 <sdf> 요소 (layout_check.py 가 배치를 바꾼 월드를 넘긴다)"""
    root = sdf if isinstance(sdf, ET.Element) else ET.parse(sdf).getroot()
    items = []
    for model in root.find("world").findall("model"):
        name = model.get("name")
        if name == "ground_plane" or model.findtext("static", "false").strip() != "true":
            continue
        m_world = parse_pose(model.findtext("pose"))
        for link in model.findall("link"):
            m_link = m_world @ parse_pose(link.findtext("pose"))
            for col in link.findall("collision"):
                shape = parse_geometry(col.find("geometry"))
                if shape is None:
                    # 빠진 형상은 충돌을 못 잡으므로 반드시 알린다
                    print(
                        f"경고: {name}/{col.get('name')} 충돌 형상은 지원하지 않아 검사에서 빠짐"
                        " (box·cylinder·sphere 만 지원)",
                        file=sys.stderr,
                    )
                    continue
                m_col = m_link @ parse_pose(col.findtext("pose"))
                is_target = link.get("name").endswith("_target_link")
                items.append((f"{name}_{col.get('name')}", m_col, *shape, name, is_target))
    return items


def load_stations(sdf):
    root = sdf if isinstance(sdf, ET.Element) else ET.parse(sdf).getroot()
    models = {m.get("name"): m for m in root.find("world").findall("model")}
    world = load_world(root)
    stations = {}
    for name, model in models.items():
        if not name.startswith("station_") or name.endswith("_stop_zone"):
            continue
        n = int(name.split("_")[1])
        m_world = parse_pose(model.findtext("pose"))
        target_parts = [m[:3, 3] for _, m, _, _, owner, tgt in world if owner == name and tgt]
        # 접근 방향: 체결 대상 링크의 +x (sdf_world.station_targets 와 같은 규칙).
        # 링크에 회전이 없으면 설비 +x
        # (설비 앞면이 -x_station 이라 공구는 +x_station 쪽으로 들어간다)
        approaches = [
            (m_world @ parse_pose(link.findtext("pose")))[:3, 0]
            for link in model.findall("link")
            if link.get("name").endswith("_target_link") and link.find("collision") is not None
        ]
        if any(not np.allclose(a, approaches[0], atol=1e-6) for a in approaches):
            raise ValueError(f"{name}: 체결 대상 링크마다 접근 방향(+x)이 다르다")
        zone = models[f"{name}_stop_zone"]
        zone_size = [float(x) for x in zone.find(".//box/size").text.split()]
        stations[n] = {
            "name": name,
            "pose": m_world,
            # 체결 지점: 체결 대상 충돌 형상(볼트 머리, 너트+스터드, 스위치) 중심들의 평균
            "target": np.mean(target_parts, axis=0),
            "approach": approaches[0],
            # 장애물: 월드 전체에서 이 설비의 체결 대상만 뺀다
            # (이웃 설비·벽도 팔·차체에 닿을 수 있다)
            "obstacles": [
                (oid, m, kind, dims)
                for oid, m, kind, dims, owner, tgt in world
                if not (owner == name and tgt)
            ],
            "zone": parse_pose(zone.findtext("pose")),
            "zone_size": zone_size[:2],
        }
    return stations


class Checker(Node):
    def __init__(self):
        super().__init__("reach_check")
        self.urdf = None
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.create_subscription(String, "/robot_description", self._on_urdf, qos)
        self.scene = self.create_client(ApplyPlanningScene, "/apply_planning_scene")
        self.validity = self.create_client(GetStateValidity, "/check_state_validity")
        self.fk = self.create_client(GetPositionFK, "/compute_fk")
        self.move_group = ActionClient(self, MoveGroup, "/move_action")

    def _on_urdf(self, msg):
        self.urdf = msg.data

    def wait_ready(self, timeout=30.0):
        end = time.monotonic() + timeout
        while self.urdf is None and time.monotonic() < end:
            rclpy.spin_once(self, timeout_sec=0.1)
        if self.urdf is None:
            sys.exit("/robot_description 을 받지 못함 (demo.launch.py 실행 중인지 확인)")
        for c in (self.scene, self.validity, self.fk):
            if not c.wait_for_service(timeout_sec=timeout):
                sys.exit(f"{c.srv_name} 서비스 없음")
        self.move_group.wait_for_server(timeout_sec=timeout)

    def call(self, client, req):
        fut = client.call_async(req)
        rclpy.spin_until_future_complete(self, fut)
        return fut.result()

    def state(self, q):
        rs = RobotState()
        rs.joint_state = JointState(name=list(ARM_JOINTS), position=[float(x) for x in q])
        return rs

    def set_obstacles(self, objects):
        """objects: [(id, base_footprint 기준 4x4, 종류, 치수)] 로 장애물을 통째로 바꾼다."""
        ps = PlanningScene(is_diff=True)
        ps.world.collision_objects.append(CollisionObject(id="", operation=CollisionObject.REMOVE))
        for oid, m, kind, dims in objects:
            co = CollisionObject(id=oid, operation=CollisionObject.ADD)
            co.header.frame_id = FRAME
            co.primitives.append(SolidPrimitive(type=PRIMITIVE[kind], dimensions=dims))
            co.primitive_poses.append(to_pose(m))
            ps.world.collision_objects.append(co)
        self.call(self.scene, ApplyPlanningScene.Request(scene=ps))

    def contacts(self, q):
        res = self.call(self.validity, GetStateValidity.Request(robot_state=self.state(q)))
        return sorted({tuple(sorted((c.contact_body_1, c.contact_body_2))) for c in res.contacts})

    def plan(self, q, tries=3):
        """현재 자세에서 관절 목표 q 까지 경로 계획만 한다. OMPL 은 무작위라 우연히 실패할 수 있어
        tries 번까지 다시 시도한다 (10/28 첫 실행에서 같은 관절값이 칸에 따라 성공·실패)."""
        return any(self._plan_once(q) for _ in range(tries))

    def execute(self, q, tries=3):
        """경로 계획 후 실제로 실행한다 (모의 하드웨어 → /joint_states, reach_demo.py 용)"""
        return any(self._plan_once(q, plan_only=False) for _ in range(tries))

    def _plan_once(self, q, plan_only=True):
        req = MotionPlanRequest(
            group_name="arm", num_planning_attempts=2, allowed_planning_time=5.0
        )
        req.goal_constraints.append(
            Constraints(
                joint_constraints=[
                    JointConstraint(
                        joint_name=n,
                        position=float(p),
                        tolerance_above=1e-3,
                        tolerance_below=1e-3,
                        weight=1.0,
                    )
                    for n, p in zip(ARM_JOINTS, q, strict=True)
                ]
            )
        )
        goal = MoveGroup.Goal(request=req)
        goal.planning_options.plan_only = plan_only
        send = self.move_group.send_goal_async(goal)
        rclpy.spin_until_future_complete(self, send)
        res_fut = send.result().get_result_async()
        rclpy.spin_until_future_complete(self, res_fut)
        return res_fut.result().result.error_code.val == 1

    def check_fk(self, arm, rng):
        """URDF 직접 FK 와 MoveIt /compute_fk 가 같은지 확인 (0.1 mm)"""
        for _ in range(5):
            q = [rng.uniform(*b) for b in arm.bounds]
            req = GetPositionFK.Request(fk_link_names=[TCP], robot_state=self.state(q))
            req.header.frame_id = FRAME
            p = self.call(self.fk, req).pose_stamped[0].pose.position
            err = np.linalg.norm(arm.tcp(q)[:3, 3] - [p.x, p.y, p.z])
            if err > 1e-4:
                sys.exit(f"FK 불일치 {err * 1000:.2f} mm — URDF 파싱 확인 필요")


def solve(arm, target, approach, rng, pos_tol, warm=(), roll=None):
    """TCP 위치를 target 에, TCP z축을 approach 에 맞추는 해 후보 (오차 작은 순).
    warm: 이웃 정차 자세에서 찾은 해 (초기값으로 같이 써서 시간을 줄인다)
    roll: wrist_roll 을 이 값으로 고정 (그리퍼 턱이 설비에 닿을 때 다른 방향을 찾는 용도)"""
    bounds = list(arm.bounds)
    n_random = N_SEEDS
    if roll is not None:
        bounds[4] = (roll, roll)
        n_random = 2

    def errors(q):
        m = arm.tcp(q)
        pos = np.linalg.norm(m[:3, 3] - target)
        ang = math.degrees(math.acos(np.clip(m[:3, 2] @ approach, -1, 1)))
        return pos, ang

    def cost(q):
        pos, ang = errors(q)
        return (pos * 1000) ** 2 + (ang / 5) ** 2  # 1 mm ≈ 5°

    seeds = (
        [np.zeros(5)]
        + list(warm)
        + [np.array([rng.uniform(*b) for b in arm.bounds]) for _ in range(n_random)]
    )
    sols = []
    for s in seeds:
        s = np.clip(s, [b[0] for b in bounds], [b[1] for b in bounds])
        r = minimize(cost, s, method="L-BFGS-B", bounds=bounds)
        pos, ang = errors(r.x)
        if not any(np.allclose(r.x, q, atol=1e-2) for q, _, _ in sols):
            sols.append((r.x, pos, ang))
    # 위치가 허용 오차 안인 해를 먼저, 그 안에서 접근 방향 오차가 작은 순
    return sorted(sols, key=lambda s: (s[1] > pos_tol, s[2], s[1]))


def find_realign(arm, st, stop, warm=()):
    """차체 제자리 회전각 psi 와 팔 관절을 같이 최적화해, 회전 후 오차가 가장 작은 psi [rad]"""
    wt = np.append(st["target"], 1)

    def errors(x):
        inv = np.linalg.inv(stop @ rot((0, 0, 1), x[5]))
        m = arm.tcp(x[:5])
        pos = np.linalg.norm(m[:3, 3] - (inv @ wt)[:3])
        ang = math.degrees(math.acos(np.clip(m[:3, 2] @ (inv[:3, :3] @ st["approach"]), -1, 1)))
        return pos, ang

    def cost(x):
        pos, ang = errors(x)
        # 같은 오차면 덜 도는 쪽 (1° 회전 ≈ 0.02 mm)
        return (pos * 1000) ** 2 + (ang / 5) ** 2 + (math.degrees(x[5]) / 50) ** 2

    t = (np.linalg.inv(stop) @ wt)[:3]
    guess = math.atan2(t[1], t[0])
    bounds = arm.bounds + [(-MAX_REALIGN, MAX_REALIGN)]
    best = None
    for q0 in [np.zeros(5), *warm]:
        for psi0 in (0.0, guess):
            r = minimize(cost, np.append(q0, psi0), method="L-BFGS-B", bounds=bounds)
            if best is None or r.fun < best.fun:
                best = r
    return float(best.x[5])


def try_solutions(node, sols, args, out):
    """해 후보를 오차 작은 순으로 충돌 검사·경로 계획한다. (결과, 고른 해)"""
    result, chosen = "도달 불가(위치)", sols[0]
    for q, pos, ang in sols:
        if pos * 1000 > args.pos_tol:
            break
        if ang > args.ang_tol:
            # 방향이 맞는 해가 모두 충돌했으면 원인은 충돌로 남긴다
            if result != "도달 불가(충돌)":
                result, chosen = "도달 불가(접근 방향)", (q, pos, ang)
            break
        chosen = (q, pos, ang)
        hits = node.contacts(q)
        if hits:
            result = "도달 불가(충돌)"
            out["contacts"] = hits
            continue
        result = "도달" if args.no_plan or node.plan(q) else "도달 불가(경로 계획 실패)"
        break
    return result, chosen


def evaluate(node, arm, st, stop, args, rng, warm):
    """정차 자세 stop(world 4x4) 하나를 판정한다. (결과 dict, 다음 초기값용 해 목록)"""
    inv = np.linalg.inv(stop)
    objs = [(oid, inv @ m, kind, dims) for oid, m, kind, dims in st["obstacles"]]
    objs.append((GROUND[0], inv @ GROUND[1], *GROUND[2:]))
    node.set_obstacles(objs)
    target = (inv @ np.append(st["target"], 1))[:3]
    approach = inv[:3, :3] @ st["approach"]
    out = {"target": [round(float(v), 3) for v in target]}
    base_hits = [c for c in node.contacts(np.zeros(5)) if CHASSIS & set(c)]
    if base_hits:
        out.update(result="정차 불가(차체 충돌)", pos_mm="", ang_deg="", contacts=base_hits)
        return out, warm
    sols = solve(arm, target, approach, rng, args.pos_tol / 1000, warm)
    warm = [q for q, pos, _ in sols[:2] if pos * 1000 <= args.pos_tol]
    result, chosen = try_solutions(node, sols, args, out)
    if result == "도달 불가(충돌)":
        # 그리퍼 턱이 설비에 닿은 경우: 손목 roll 을 바꾼 해로 다시 본다
        lo, hi = arm.bounds[4]
        for roll in np.linspace(lo, hi, 12):
            alt = solve(arm, target, approach, rng, args.pos_tol / 1000, warm, roll=roll)
            r2, c2 = try_solutions(node, alt, args, {})
            if r2 in ("도달", "도달 불가(경로 계획 실패)"):
                result, chosen = r2, c2
                out.pop("contacts", None)
                break
    q, pos, ang = chosen
    out.update(
        result=result,
        pos_mm=round(pos * 1000, 2),
        ang_deg=round(ang, 1),
        q=[round(float(x), 3) for x in q],
    )
    return out, warm


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    default_world = get_package_share_directory("robot_description") + "/worlds/factory.sdf"
    parser.add_argument("--world", default=default_world)
    parser.add_argument(
        "--station", type=int, action="append", help="설비 번호 (여러 번 가능, 기본 전부)"
    )
    parser.add_argument("--step", type=float, default=0.1, help="정차 위치 격자 간격 [m]")
    parser.add_argument(
        "--yaw", type=float, default=10.0, help="정차 방향 오차 ±[deg], 0 이면 정면만"
    )
    parser.add_argument("--pos-tol", type=float, default=2.0, help="위치 오차 허용 [mm]")
    parser.add_argument("--ang-tol", type=float, default=10.0, help="접근 방향 오차 허용 [deg]")
    parser.add_argument("--no-realign", action="store_true", help="베이스 재조정 판정 생략")
    parser.add_argument("--no-plan", action="store_true", help="경로 계획 생략 (IK·충돌만)")
    parser.add_argument("--csv", help="결과 CSV 경로")
    args = parser.parse_args()

    rclpy.init()
    node = Checker()
    node.wait_ready()
    rng = np.random.default_rng(0)
    arm = ArmFK(node.urdf)
    node.check_fk(arm, rng)
    stations = load_stations(args.world)
    ids = args.station or sorted(stations)
    yaws = [0.0] if args.yaw == 0 else [-args.yaw, 0.0, args.yaw]
    modes = ["그대로"] + ([] if args.no_realign else ["재조정"])

    rows = []
    for n in ids:
        st = stations[n]
        hx, hy = st["zone_size"][0] / 2, st["zone_size"][1] / 2
        offs_x = np.arange(-hx, hx + 1e-9, args.step)
        offs_y = np.arange(-hy, hy + 1e-9, args.step)
        warm = {m: [] for m in modes}
        for dyaw in yaws:
            for dx in offs_x:
                for dy in offs_y:
                    stop = st["zone"] @ tf((dx, dy, 0), (0, 0, math.radians(dyaw)))
                    stop[2, 3] = 0.0
                    for mode in modes:
                        psi = 0.0
                        if mode == "재조정":
                            psi = find_realign(arm, st, stop, warm[mode])
                        out, warm[mode] = evaluate(
                            node, arm, st, stop @ rot((0, 0, 1), psi), args, rng, warm[mode]
                        )
                        out.update(
                            station=n,
                            mode=mode,
                            dx=round(dx, 3),
                            dy=round(dy, 3),
                            dyaw=dyaw,
                            realign_deg=round(math.degrees(psi), 1),
                        )
                        rows.append(out)
        for mode in modes:
            print_station(n, mode, rows, offs_x, offs_y, yaws)

    node.set_obstacles([])
    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            keys = [
                "station",
                "mode",
                "dx",
                "dy",
                "dyaw",
                "realign_deg",
                "result",
                "pos_mm",
                "ang_deg",
                "target",
                "q",
                "contacts",
            ]
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)
        print(f"\nCSV: {args.csv}")
    node.destroy_node()
    rclpy.shutdown()


SYMBOL = {
    "도달": "O",
    "도달 불가(위치)": "x",
    "도달 불가(접근 방향)": "a",
    "도달 불가(충돌)": "c",
    "도달 불가(경로 계획 실패)": "p",
    "정차 불가(차체 충돌)": "#",
}


def print_station(n, mode, rows, offs_x, offs_y, yaws):
    mine = [r for r in rows if r["station"] == n and r["mode"] == mode]
    ok = [r for r in mine if r["result"] == "도달"]
    print(f"\n== station_{n} [{mode}]: 도달 {len(ok)}/{len(mine)}")
    for dyaw in yaws:
        print(f"  정차 방향 {dyaw:+.0f}°   (행 dx: 설비에서 먼 쪽 → 가까운 쪽, 열 dy: - → +)")
        for dx in offs_x:
            line = ""
            for dy in offs_y:
                r = next(
                    r
                    for r in mine
                    if r["dyaw"] == dyaw and r["dx"] == round(dx, 3) and r["dy"] == round(dy, 3)
                )
                line += SYMBOL[r["result"]] + " "
            print(f"    dx {dx:+.2f}  {line}")
    print("  O 도달  x 위치  a 접근 방향  c 충돌  p 경로 계획 실패  # 차체가 설비와 겹침")
    for kind in SYMBOL:
        sel = [r for r in mine if r["result"] == kind and r["pos_mm"] != ""]
        if sel:
            print(
                f"  {kind}: {len(sel)}개, 위치 오차 최대 {max(r['pos_mm'] for r in sel)} mm, "
                f"접근 방향 오차 최대 {max(r['ang_deg'] for r in sel)}°"
            )
    if mode == "재조정" and ok:
        print(f"  도달한 자세의 제자리 회전 최대 {max(abs(r['realign_deg']) for r in ok)}°")


if __name__ == "__main__":
    main()
