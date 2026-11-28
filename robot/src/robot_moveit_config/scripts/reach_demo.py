#!/usr/bin/env python3
"""도달성 판정(reach_check.py) 사례를 팔을 실제로 움직여 Lichtblick에서 보여 준다.

  ros2 launch robot_moveit_config demo.launch.py rviz:=false foxglove:=true
  ros2 run robot_moveit_config reach_demo.py                          # 기본 시연 순서
  ros2 run robot_moveit_config reach_demo.py --case 2,-0.1,0.1,0,재조정 --loop
  ros2 run robot_moveit_config reach_demo.py --touch 3 --loop      # 주행 후 스위치 누르기

Lichtblick: ws://<시뮬 PC>:8765 → 3D 패널, Display frame = world,
토픽 /reach_world(공장 월드), /reach_markers(사례 표시) 켜기.
--case 형식: 설비,dx,dy,정차방향deg,모드(그대로|재조정). 여러 번 줄 수 있다.
"""

import argparse
import math
import threading
import time
import xml.etree.ElementTree as ET

import numpy as np
import rclpy
from ament_index_python.packages import get_package_share_directory
from geometry_msgs.msg import TransformStamped
from rclpy.qos import DurabilityPolicy, QoSProfile
from reach_check import (
    ARM_JOINTS,
    FRAME,
    ArmFK,
    Checker,
    evaluate,
    find_realign,
    load_stations,
    parse_pose,
    rot,
    solve,
    tf,
)
from scipy.spatial.transform import Rotation
from tf2_ros import TransformBroadcaster
from visualization_msgs.msg import Marker, MarkerArray

WORLD = "world"
# (설비, dx, dy, 정차 방향 deg, 모드, 설명)
DEFAULT_CASES = [
    (2, -0.1, 0.0, 0, "그대로", "정면 정차: 도달"),
    (2, -0.1, 0.1, 0, "그대로", "좌우 0.1 m 어긋남: 접근 방향 16° 틀어짐"),
    (2, -0.1, 0.1, 0, "재조정", "같은 자리에서 제자리 회전 후 도달"),
    (3, -0.2, 0.0, 0, "그대로", "스위치: 도달"),
    (1, -0.1, 0.0, 0, "그대로", "볼트: 그리퍼 턱이 설비 앞면에 닿음"),
    (2, 0.1, 0.0, 0, "그대로", "너무 가까움: 수평 접근 불가"),
]
# 월드 파일의 공구는 "로봇이 원점에 있을 때 거치대 위" 좌표라, 로봇을 옮기면 허공에 떠 보여서 뺀다
SKIP_MODELS = {"screwdriver", "torque_wrench"}
COLOR = {
    "default": (0.6, 0.6, 0.6, 1.0),
    "ok": (0.1, 0.8, 0.2, 1.0),
    "fail": (0.9, 0.15, 0.15, 1.0),
    "text": (1.0, 1.0, 1.0, 1.0),
}


def world_markers(sdf_path):
    """factory.sdf 의 시각 형상(상자·원기둥·바닥 평면)을 world 기준 마커로 바꾼다"""
    arr = MarkerArray()
    world = ET.parse(sdf_path).getroot().find("world")
    for model in world.findall("model"):
        if model.get("name") in SKIP_MODELS:
            continue
        m_model = parse_pose(model.findtext("pose"))
        for link in model.findall("link"):
            m_link = m_model @ parse_pose(link.findtext("pose"))
            for vis in link.findall("visual"):
                m = m_link @ parse_pose(vis.findtext("pose"))
                geom = vis.find("geometry")
                if geom.find("box") is not None:
                    kind = Marker.CUBE
                    scale = [float(v) for v in geom.findtext("box/size").split()]
                elif geom.find("cylinder") is not None:
                    kind = Marker.CYLINDER
                    r = float(geom.findtext("cylinder/radius"))
                    scale = [2 * r, 2 * r, float(geom.findtext("cylinder/length"))]
                elif geom.find("plane") is not None:
                    kind, scale = Marker.CUBE, [5.0, 5.0, 0.002]  # 바닥: 작업 구역보다 조금 넓게
                    m = m @ tf((0, 0, -0.002))
                else:
                    continue
                color = vis.findtext("material/diffuse") or vis.findtext("material/ambient")
                rgba = [float(v) for v in color.split()] if color else COLOR["default"]
                if model.get("name").endswith("_stop_zone"):
                    rgba = [*rgba[:3], 0.5]
                arr.markers.append(make_marker(kind, len(arr.markers), "world", m, scale, rgba))
    return arr


def make_marker(kind, mid, ns, m, scale, rgba, text=""):
    mk = Marker(type=kind, action=Marker.ADD, id=mid, ns=ns, text=text)
    mk.header.frame_id = WORLD
    p = mk.pose
    p.position.x, p.position.y, p.position.z = (float(v) for v in m[:3, 3])
    q = Rotation.from_matrix(m[:3, :3]).as_quat()
    p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w = (float(v) for v in q)
    mk.scale.x, mk.scale.y, mk.scale.z = (float(v) for v in scale)
    mk.color.r, mk.color.g, mk.color.b, mk.color.a = (float(v) for v in rgba)
    return mk


class Demo(Checker):
    def __init__(self):
        super().__init__()
        # 차체 위치는 /tf 로 계속 보낸다.
        # /tf_static 으로 덮어쓰면 Lichtblick 이 처음 값에 고정한다 (10/28)
        self.tf_pub = TransformBroadcaster(self)
        self.base = tf()
        qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.markers = self.create_publisher(MarkerArray, "/reach_markers", qos)
        self.world = self.create_publisher(MarkerArray, "/reach_world", qos)

    def place_base(self, m):
        """world → base_footprint 를 정차 자세 m 으로 둔다 (스레드가 20 Hz 로 계속 보냄)"""
        self.base = m.copy()
        self.send_base()

    def send_base(self):
        m = self.base
        t = TransformStamped()
        t.header.stamp = self.get_clock().now().to_msg()
        t.header.frame_id, t.child_frame_id = WORLD, FRAME
        t.transform.translation.x, t.transform.translation.y = float(m[0, 3]), float(m[1, 3])
        q = Rotation.from_matrix(m[:3, :3]).as_quat()
        r = t.transform.rotation
        r.x, r.y, r.z, r.w = (float(v) for v in q)
        self.tf_pub.sendTransform(t)

    def show(self, st, ok, text):
        """사례 표시: 체결 지점(초록 도달 / 빨강 실패), 접근 방향 화살표, 결과 문구"""
        color = COLOR["ok" if ok else "fail"]
        start = st["target"] - 0.08 * st["approach"]
        arrow = tf(start, (0, 0, math.atan2(st["approach"][1], st["approach"][0])))
        label = tf(st["pose"][:3, 3] + [0, 0, 0.45])
        # DELETEALL 은 뷰어에 따라 다른 토픽 마커까지 지워서 쓰지 않는다. id 0~2 를 매번 덮어쓴다
        arr = MarkerArray()
        arr.markers += [
            make_marker(Marker.SPHERE, 0, "reach", tf(st["target"]), (0.025,) * 3, color),
            make_marker(Marker.ARROW, 1, "reach", arrow, (0.07, 0.008, 0.008), color),
            make_marker(
                Marker.TEXT_VIEW_FACING, 2, "reach", label, (0, 0, 0.05), COLOR["text"], text
            ),
        ]
        self.markers.publish(arr)
        rclpy.spin_once(self, timeout_sec=0.0)


def drive(node, start, goal, speed=0.2, turn_deg=45.0, hz=20):
    """차체를 start → goal 로 옮기는 애니메이션 (world→base_footprint TF).
    제자리 회전으로 목표 쪽을 보고 → 직진 → 제자리 회전으로 goal 방향에 맞춘다.
    물리 주행이 아니다 (실제 주행은 Gazebo + Nav2)."""
    turn_rate = math.radians(turn_deg)  # [rad/s]
    p0, p1 = start[:2, 3], goal[:2, 3]
    yaw0 = math.atan2(start[1, 0], start[0, 0])
    yaw1 = math.atan2(goal[1, 0], goal[0, 0])
    dist = float(np.linalg.norm(p1 - p0))
    heading = math.atan2(p1[1] - p0[1], p1[0] - p0[0]) if dist > 1e-3 else yaw0

    def pose(xy, yaw):
        return tf((xy[0], xy[1], 0), (0, 0, yaw))

    def wrap(a):
        return (a + math.pi) % (2 * math.pi) - math.pi

    def turn(xy, a, b):
        steps = max(1, int(abs(wrap(b - a)) / turn_rate * hz))
        for k in range(1, steps + 1):
            node.place_base(pose(xy, a + wrap(b - a) * k / steps))
            time.sleep(1 / hz)

    turn(p0, yaw0, heading)
    steps = max(1, int(dist / speed * hz))
    for k in range(1, steps + 1):
        node.place_base(pose(p0 + (p1 - p0) * k / steps, heading))
        time.sleep(1 / hz)
    turn(p1, heading, yaw1)


def scenario_touch(node, arm, st, n, judge, rng, pause, press=0.005, standoff=0.05):
    """원점에서 설비 n 의 정차 자세(129 에서 도달 확인된 구역 중심 0.1 m 뒤)까지 주행하고,
    체결 대상(스위치 등)에 접근 → 닿기 → press 만큼 더 누르기 → 물러나기 → 원점 복귀"""
    origin = tf()
    stop = st["zone"] @ tf((-0.1, 0, 0))
    stop[2, 3] = 0.0
    home = np.zeros(len(ARM_JOINTS))
    name = f"station_{n}"

    node.set_obstacles([])
    node.execute(home)
    node.place_base(origin)
    node.show(st, True, f"{name}: 주행 중")
    print(f"{name}: 주행", flush=True)
    drive(node, origin, stop)

    out, _ = evaluate(node, arm, st, stop, judge, rng, [])  # 장애물 설정 + 닿는 자세
    if out["result"] != "도달":
        node.show(st, False, f"{name}: {out['result']}")
        print(f"{name}: {out['result']} — 팔 동작 생략", flush=True)
    else:
        inv = np.linalg.inv(stop)
        target = (inv @ np.append(st["target"], 1))[:3]
        approach = inv[:3, :3] @ st["approach"]
        touch = np.array(out["q"])

        def ik(point):
            q, pos, ang = solve(arm, point, approach, rng, judge.pos_tol / 1000, [touch])[0]
            if pos * 1000 > judge.pos_tol or ang > judge.ang_tol:
                print(f"  IK 오차 위치 {pos * 1000:.2f} mm, 방향 {ang:.1f}°", flush=True)
            return q

        # 누르기: press 부터 1 mm 씩 줄여 그리퍼 턱이 설비 앞면에 닿지 않는 가장 깊은 값
        # (10/28: 스위치에서 5 mm 는 턱이 앞면에 닿음)
        pushed = None
        for depth_mm in range(round(press * 1000), 0, -1):
            q = ik(target + depth_mm / 1000 * approach)
            if not node.contacts(q):
                pushed = (f"{depth_mm} mm 누르기", q)
                break
        steps = [("접근", ik(target - standoff * approach)), ("닿기", touch)]
        if pushed:
            steps.append(pushed)
        else:
            print(f"{name}: 1 mm 도 더 누르면 그리퍼가 설비에 닿아 누르기 생략", flush=True)
        steps += [("물러나기", ik(target - standoff * approach)), ("원위치", home)]
        for label, q in steps:
            node.show(st, True, f"{name}: {label}")
            ok = node.execute(q)
            print(f"{name}: {label} {'완료' if ok else '실패'}", flush=True)
            if not ok:
                print(f"  목표 자세 충돌: {node.contacts(q) or '없음'}", flush=True)
            time.sleep(0.5)

    time.sleep(pause)
    node.set_obstacles([])
    node.show(st, True, f"{name}: 복귀")
    drive(node, stop, origin)


def parse_case(text):
    n, dx, dy, yaw, mode = text.split(",")
    return int(n), float(dx), float(dy), float(yaw), mode, ""


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    default_world = get_package_share_directory("robot_description") + "/worlds/factory.sdf"
    parser.add_argument("--world", default=default_world)
    parser.add_argument("--case", type=parse_case, action="append", help="설비,dx,dy,deg,모드")
    parser.add_argument("--pause", type=float, default=3.0, help="사례 사이 멈춤 [s]")
    parser.add_argument("--loop", action="store_true", help="끝나면 처음부터 반복 (Ctrl+C 로 종료)")
    parser.add_argument(
        "--touch", type=int, metavar="설비", help="원점에서 주행해 설비 체결 대상을 누르는 시연"
    )
    args = parser.parse_args()
    judge = argparse.Namespace(pos_tol=2.0, ang_tol=10.0, no_plan=True)

    rclpy.init()
    node = Demo()
    node.wait_ready()
    rng = np.random.default_rng(0)
    arm = ArmFK(node.urdf)
    stations = load_stations(args.world)
    home = np.zeros(len(ARM_JOINTS))
    # 차체 TF 는 20 Hz, 월드 마커는 1초마다 다시 보낸다 (늦게 붙은 뷰어·브리지도 받도록)
    world = world_markers(args.world)

    def keep_world():
        k = 0
        while rclpy.ok():
            node.send_base()
            if k % 20 == 0:
                node.world.publish(world)
            k += 1
            time.sleep(0.05)

    threading.Thread(target=keep_world, daemon=True).start()

    while True:
        if args.touch:
            scenario_touch(node, arm, stations[args.touch], args.touch, judge, rng, args.pause)
            if not args.loop:
                break
            continue
        for n, dx, dy, yaw, mode, note in args.case or DEFAULT_CASES:
            st = stations[n]
            stop = st["zone"] @ tf((dx, dy, 0), (0, 0, math.radians(yaw)))
            stop[2, 3] = 0.0
            node.execute(home)  # 이전 사례 장애물이 남은 상태에서 관절 0 자세로 돌아간다
            node.set_obstacles([])
            node.place_base(stop)
            label = f"station_{n} [{mode}] dx {dx:+.1f} dy {dy:+.1f}"
            node.show(st, True, f"{label}\n판정 중...")
            psi = 0.0
            if mode == "재조정":
                psi = find_realign(arm, st, stop)
                for k in range(1, 31):  # 제자리 회전 애니메이션 1.5 s
                    node.place_base(stop @ rot((0, 0, 1), psi * k / 30))
                    time.sleep(0.05)
            final = stop @ rot((0, 0, 1), psi)
            out, _ = evaluate(node, arm, st, final, judge, rng, [])
            ok = out["result"] == "도달"
            detail = (
                "" if out["pos_mm"] == "" else f" (위치 {out['pos_mm']} mm, 방향 {out['ang_deg']}°)"
            )
            turn = f", 회전 {math.degrees(psi):+.0f}°" if mode == "재조정" else ""
            node.show(st, ok, f"{label}{turn}\n{out['result']}{detail}\n{note}")
            print(f"{label}{turn}: {out['result']}{detail}  {note}", flush=True)
            # 충돌 없는 자세면 실패 사례도 가장 가까운 자세까지 움직여 보여 준다
            if out.get("q") and not out.get("contacts"):
                node.execute(np.array(out["q"]))
            time.sleep(args.pause)
        if not args.loop:
            break
    node.execute(home)
    node.set_obstacles([])
    node.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
