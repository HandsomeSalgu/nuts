#!/usr/bin/env python3
"""설비 배치가 바뀌어도 충돌 판정이 맞는지 검증 (FR-24).

demo.launch.py 를 띄운 상태에서 실행한다.

  ros2 run robot_moveit_config layout_check.py onset      # A. 설비를 밀어 접촉 시작 거리 비교
  ros2 run robot_moveit_config layout_check.py neighbor   # B. 이웃 설비를 무작위로 가까이 배치
  ros2 run robot_moveit_config layout_check.py shift      # C. 설비+정차 구역 통째 이동 불변성
  ros2 run robot_moveit_config layout_check.py all --csv /tmp/layout

A. 접촉 시작 거리: 설비를 로봇 쪽으로 밀면서(정면·옆, 설비 회전, 높이) MoveIt 이 처음 충돌을 잡는
   위치와 기준값을 비교한다. 차이 ≤ --tol [mm] 이면 통과.
B. 이웃 설비: 판정 중인 설비 옆에 다른 설비를 무작위로 가까이 두고 reach_check 판정을 돌린다.
   "도달"이라 한 팔 자세가 실제로 어디에도 안 겹치는지,
   "정차 불가"가 실제 차체 겹침인지 기준값으로 확인한다.
   --own-only 는 130 이전 동작(판정 중인 설비만 장애물로 넣음)을 재현한다.
C. 통째 이동: 설비와 정차 구역을 같이 옮기거나 돌려도 정차 격자별 판정이 원래 배치와 같아야 한다.

기준값은 MoveIt(FCL)과 따로 계산한다. 로봇 충돌 형상(URDF 의 box·원기둥·구·볼록 껍질 STL)과
설비 형상을 꼭짓점 집합으로 만들고, 두 볼록 형상의 민코프스키 차의 볼록 껍질에서
겹침 깊이와 "밀었을 때 처음 닿는 거리"를 구한다. 원기둥·구는 꼭짓점 근사라 0.05 mm 안쪽 오차가 있다.
"""

import argparse
import copy
import csv
import math
import sys
import xml.etree.ElementTree as ET

import numpy as np
import rclpy
from ament_index_python.packages import get_package_share_directory
from moveit_msgs.srv import GetPositionFK
from reach_check import (
    CHASSIS,
    FRAME,
    GROUND,
    ArmFK,
    Checker,
    evaluate,
    load_stations,
    load_world,
    parse_pose,
    rot,
    solve,
    tf,
)
from scipy.spatial import ConvexHull
from scipy.spatial.transform import Rotation

EDGE = 0.5e-3  # 기준값 겹침 깊이가 ±0.5 mm 안이면 "경계"로 보고 판정하지 않는다
JUDGE = argparse.Namespace(pos_tol=2.0, ang_tol=10.0, no_plan=True)


# ---------- 형상 -> 꼭짓점 ----------
def shape_points(kind, dims, n=64):
    """형상 기준 좌표의 꼭짓점 (Nx3). 원기둥 축은 z (SDF·URDF·MoveIt 공통)"""
    if kind == "box":
        h = np.array(dims) / 2
        return np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]) * h
    if kind == "cylinder":
        length, r = dims
        a = np.linspace(0, 2 * math.pi, n, endpoint=False)
        ring = np.stack([r * np.cos(a), r * np.sin(a)], axis=1)
        return np.vstack([np.hstack([ring, np.full((n, 1), z)]) for z in (-length / 2, length / 2)])
    if kind == "sphere":
        # 피보나치 구면 점 (안쪽 근사, 반지름 1 cm 기준 오차 0.05 mm 미만)
        k = np.arange(400) + 0.5
        phi = np.arccos(1 - 2 * k / 400)
        th = math.pi * (1 + 5**0.5) * k
        r = dims[0]
        return r * np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)
    raise ValueError(kind)


def read_stl(path):
    data = open(path, "rb").read()
    n = int.from_bytes(data[80:84], "little") if len(data) >= 84 else -1
    if len(data) == 84 + 50 * n:
        rec = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
        v = np.frombuffer(data, dtype=rec, count=n, offset=84)["v"].reshape(-1, 3)
    else:
        v = [
            [float(x) for x in line.split()[1:4]]
            for line in data.decode().splitlines()
            if line.strip().startswith("vertex")
        ]
    return np.unique(np.asarray(v, dtype=float), axis=0)


def resolve(uri):
    if uri.startswith("package://"):
        pkg, rest = uri[len("package://") :].split("/", 1)
        return f"{get_package_share_directory(pkg)}/{rest}"
    return uri.removeprefix("file://")


def apply(m, pts):
    return pts @ m[:3, :3].T + m[:3, 3]


def robot_shapes(urdf):
    """링크 이름 -> [링크 기준 꼭짓점 Nx3] (URDF <collision> 전부)"""
    shapes = {}
    for link in ET.fromstring(urdf).findall("link"):
        for col in link.findall("collision"):
            o = col.find("origin")
            m = tf(
                [float(x) for x in ((o.get("xyz") if o is not None else None) or "0 0 0").split()],
                [float(x) for x in ((o.get("rpy") if o is not None else None) or "0 0 0").split()],
            )
            g = col.find("geometry")
            if g.find("mesh") is not None:
                mesh = g.find("mesh")
                scale = np.array([float(x) for x in (mesh.get("scale") or "1 1 1").split()])
                pts = read_stl(resolve(mesh.get("filename"))) * scale
            elif g.find("box") is not None:
                pts = shape_points("box", [float(x) for x in g.find("box").get("size").split()])
            elif g.find("cylinder") is not None:
                c = g.find("cylinder")
                pts = shape_points("cylinder", [float(c.get("length")), float(c.get("radius"))])
            elif g.find("sphere") is not None:
                pts = shape_points("sphere", [float(g.find("sphere").get("radius"))])
            else:
                sys.exit(f"{link.get('name')}: 모르는 충돌 형상")
            shapes.setdefault(link.get("name"), []).append(apply(m, pts))
    return shapes


# ---------- 기준값: 민코프스키 차 ----------
def mink(a, b):
    """볼록 형상 a, b 의 민코프스키 차 a-b 의 면 방정식 (n·x + off <= 0 이 안쪽, n 단위벡터).
    b 를 v 만큼 옮겼을 때 겹친다 <=> v 가 a-b 안에 있다"""
    pts = (a[:, None, :] - b[None, :, :]).reshape(-1, 3)
    return ConvexHull(pts, qhull_options="Qt").equations


def depth(a, b):
    """겹침 깊이 [m]: 양수면 그만큼 파고듦(정확), 음수면 떨어져 있음(거리의 하한)"""
    if np.any(a.min(0) - b.max(0) > EDGE) or np.any(b.min(0) - a.max(0) > EDGE):
        return -EDGE * 2  # 경계 상자부터 떨어져 있음
    return -float(mink(a, b)[:, 3].max())


def onset(a, b, d):
    """b 를 d(단위벡터) 방향으로 t 만큼 밀 때 a 와 처음 닿는 t [m] (안 닿으면 None)"""
    # d 에 수직인 평면에 투영한 경계 상자가 안 겹치면 아무리 밀어도 안 닿는다
    u = np.cross(d, [0, 0, 1] if abs(d[2]) < 0.9 else [1, 0, 0])
    u /= np.linalg.norm(u)
    w = np.cross(d, u)
    for e in (u, w):
        if (a @ e).min() > (b @ e).max() or (b @ e).min() > (a @ e).max():
            return None
    eq = mink(a, b)
    nd, off = eq[:, :3] @ d, eq[:, 3]
    if np.any((np.abs(nd) < 1e-12) & (off > 0)):
        return None
    neg, pos = nd < -1e-12, nd > 1e-12
    lo = max(0.0, (-off[neg] / nd[neg]).max(initial=0.0))
    hi = (-off[pos] / nd[pos]).min(initial=math.inf)
    return lo if lo <= hi else None


def obstacle_points(objs):
    """[(id, 4x4, 종류, 치수)] -> [(id, 꼭짓점)]"""
    return [(oid, apply(m, shape_points(kind, dims))) for oid, m, kind, dims in objs]


# ---------- MoveIt 쪽 ----------
class LayoutChecker(Checker):
    def __init__(self):
        super().__init__()
        self.shapes = None

    def robot_points(self, q, links=None):
        """관절값 q 에서 base_footprint 기준 로봇 충돌 형상 [(링크, 꼭짓점)].
        팔 이외 관절(그리퍼 등)은 MoveIt 현재 상태를 쓴다 (/check_state_validity 와 같은 조건)"""
        if self.shapes is None:
            self.shapes = robot_shapes(self.urdf)
        names = sorted(n for n in (links or self.shapes) if n in self.shapes)
        req = GetPositionFK.Request(fk_link_names=names, robot_state=self.state(q))
        req.header.frame_id = FRAME
        res = self.call(self.fk, req)
        if res.error_code.val != 1:
            sys.exit(f"/compute_fk 실패 ({res.error_code.val})")
        out = []
        for name, ps in zip(res.fk_link_names, res.pose_stamped, strict=True):
            p, o = ps.pose.position, ps.pose.orientation
            m = np.eye(4)
            m[:3, :3] = Rotation.from_quat([o.x, o.y, o.z, o.w]).as_matrix()
            m[:3, 3] = [p.x, p.y, p.z]
            out += [(name, apply(m, pts)) for pts in self.shapes[name]]
        return out

    def hits(self, q, ids):
        """q 에서 ids 물체가 낀 접촉 쌍"""
        return [c for c in self.contacts(q) if set(c) & ids]


def truth_depth(robot, obstacles):
    """가장 깊이 겹친 (깊이, 링크, 물체)"""
    best = (-math.inf, "", "")
    for link, a in robot:
        for oid, b in obstacles:
            d = depth(a, b)
            if d > best[0]:
                best = (d, link, oid)
    return best


# ---------- A. 접촉 시작 거리 ----------
def station_local(sdf, name):
    """설비 모델의 충돌 형상 전부(체결 대상 포함)를 설비 기준 좌표로"""
    items = [it for it in load_world(sdf) if it[4] == name]
    model = next(m for m in ET.parse(sdf).getroot().iter("model") if m.get("name") == name)
    inv = np.linalg.inv(parse_pose(model.findtext("pose")))
    return [(oid, inv @ m, kind, dims) for oid, m, kind, dims, _, _ in items]


def placements():
    """(이름, 시작 자세 4x4, 미는 방향).
    설비 앞면(-x_station)이 로봇을 보게 두고 1.2 m 밖에서 민다"""
    out = []
    for z in (0.0, 0.12):
        for yaw in (0, 30, 60):
            out.append(
                (
                    f"정면 yaw{yaw:+d} z{z:.2f}",
                    tf((1.2, 0, z), (0, 0, math.radians(yaw))),
                    (-1, 0, 0),
                )
            )
        out.append((f"왼쪽 z{z:.2f}", tf((0.1, 1.2, z), (0, 0, math.pi / 2)), (0, -1, 0)))
        out.append((f"오른쪽 z{z:.2f}", tf((0.1, -1.2, z), (0, 0, -math.pi / 2)), (0, 1, 0)))
    return out


def postures(node, arm, rng, n_random=2):
    """(이름, 관절값): 관절 0, 정면 체결 자세, 자기충돌 없는 무작위 자세"""
    node.set_obstacles([])
    sols = solve(arm, np.array([0.48, 0.0, 0.15]), np.array([1.0, 0, 0]), rng, 0.002)
    out = [("관절0", np.zeros(5)), ("체결", sols[0][0])]
    while len(out) < 2 + n_random:
        q = np.array([rng.uniform(*b) for b in arm.bounds])
        if not node.contacts(q):
            out.append((f"무작위{len(out) - 1}", q))
    return out


def moveit_onset(node, q, objs, d, t_max, step=0.01, res=2e-5):
    """MoveIt 이 처음 충돌을 잡는 미는 거리 (step 으로 훑고 이분 탐색)"""
    ids = {o[0] for o in objs}

    def hit(t):
        move = tf(np.array(d) * t)
        node.set_obstacles([(oid, move @ m, kind, dims) for oid, m, kind, dims in objs])
        return node.hits(q, ids)

    prev = 0.0
    if hit(0.0):
        return 0.0, hit(0.0)
    t = step
    while t <= t_max:
        if hit(t):
            lo, hi = prev, t
            while hi - lo > res:
                mid = (lo + hi) / 2
                lo, hi = (lo, mid) if hit(mid) else (mid, hi)
            return hi, hit(hi)
        prev, t = t, t + step
    return None, []


def run_onset(node, arm, stations, args, rng):
    rows = []
    poses = postures(node, arm, rng)
    for n in args.station or sorted(stations):
        local = station_local(args.world, stations[n]["name"])
        for p_name, start, d in placements():
            d = np.array(d, dtype=float)
            objs = [(oid, start @ m, kind, dims) for oid, m, kind, dims in local]
            obs = obstacle_points(objs)
            for q_name, q in poses:
                robot = node.robot_points(q)
                best = (math.inf, "", "")
                for link, a in robot:
                    for oid, b in obs:
                        t = onset(a, b, d)
                        if t is not None and t < best[0]:
                            best = (t, link, oid)
                t_true = None if best[0] == math.inf else best[0]
                # 기준값보다 5 cm 넘게 늦게 잡으면 놓친 것으로 본다 (훑는 시간 절약)
                t_max = 2.4 if t_true is None else t_true + 0.05
                t_mv, hit = moveit_onset(node, q, objs, d, t_max)
                if t_true is None and t_mv is None:
                    diff, ok = "", True
                elif t_true is None or t_mv is None:
                    diff, ok = "", False
                else:
                    diff = round((t_mv - t_true) * 1000, 2)
                    ok = abs(diff) <= args.tol
                rows.append(
                    {
                        "station": n,
                        "placement": p_name,
                        "posture": q_name,
                        "truth_mm": "" if t_true is None else round(t_true * 1000, 2),
                        "moveit_mm": "" if t_mv is None else round(t_mv * 1000, 2),
                        "diff_mm": diff,
                        "truth_pair": f"{best[1]}~{best[2]}" if t_true is not None else "",
                        "moveit_pairs": ";".join("~".join(c) for c in hit),
                        "ok": ok,
                    }
                )
                r = rows[-1]
                print(
                    f"  station_{n} {p_name:14s} {q_name:6s} 기준 {r['truth_mm']!s:>8} "
                    f"MoveIt {r['moveit_mm']!s:>8} 차 {diff!s:>6} mm  "
                    f"{'OK' if ok else 'FAIL'}  {r['truth_pair']}",
                    flush=True,
                )
    node.set_obstacles([])
    bad = [r for r in rows if not r["ok"]]
    diffs = [abs(r["diff_mm"]) for r in rows if r["diff_mm"] != ""]
    print(
        f"\n== A. 접촉 시작 거리: {len(rows) - len(bad)}/{len(rows)} 통과, "
        f"|차| 최대 {max(diffs, default=0)} mm (허용 {args.tol} mm)"
    )
    return rows, not bad


# ---------- 배치 바꾸기 ----------
def set_pose(model, m):
    rpy = Rotation.from_matrix(m[:3, :3]).as_euler("xyz")
    model.find("pose").text = " ".join(f"{v:.6f}" for v in (*m[:3, 3], *rpy))


def find_model(root, name):
    return next(m for m in root.find("world").findall("model") if m.get("name") == name)


# ---------- B. 이웃 설비 ----------
def run_neighbor(node, arm, args, rng):
    base = ET.parse(args.world).getroot()
    stations0 = load_stations(base)
    ids = args.station or [n for n in sorted(stations0) if n != 1]  # station_1 은 원래 도달 0
    rows = []
    for trial in range(args.trials):
        n = ids[trial % len(ids)]
        others = [k for k in sorted(stations0) if k != n]
        k = others[int(rng.integers(len(others)))]
        root = copy.deepcopy(base)
        st0 = stations0[n]
        # 129 에서 도달이 나온 정차 자세(구역 중심 0.1 m 뒤) 주변 옆쪽에 이웃 설비를 둔다
        stop = st0["zone"] @ tf((-0.1, 0, 0))
        stop[2, 3] = 0.0
        while True:
            side = rng.choice([-1, 1])
            local = tf(
                (rng.uniform(-0.25, 0.45), side * rng.uniform(0.15, 0.45), 0),
                (0, 0, rng.uniform(-math.pi, math.pi)),
            )
            set_pose(find_model(root, f"station_{k}"), stop @ local)
            stations = load_stations(root)
            st = stations[n]
            # 설비끼리 겹치는 배치는 현실에 없으므로 버린다
            mine = obstacle_points([o for o in st["obstacles"] if o[0].startswith(f"station_{n}_")])
            theirs = obstacle_points(
                [o for o in st["obstacles"] if o[0].startswith(f"station_{k}_")]
            )
            if all(depth(a, b) < 0 for _, a in mine for _, b in theirs):
                break
        if args.own_only:
            st = dict(
                st, obstacles=[o for o in st["obstacles"] if o[0].startswith(st["name"] + "_")]
            )
        out, _ = evaluate(node, arm, st, stop, JUDGE, rng, [])
        # 기준값: 월드 전체 장애물(체결 대상 제외)과 바닥
        inv = np.linalg.inv(stop)
        full = [(oid, inv @ m, kind, dims) for oid, m, kind, dims in stations[n]["obstacles"]]
        full.append((GROUND[0], inv @ GROUND[1], *GROUND[2:]))
        obs = obstacle_points(full)
        chassis = node.robot_points(np.zeros(5), CHASSIS)
        d_base, l_base, o_base = truth_depth(chassis, obs)
        verdict, d_arm, pair = "정상", "", f"{l_base}~{o_base}"
        if out["result"].startswith("정차 불가"):
            if d_base < EDGE:
                verdict = "거짓 충돌(차체)" if d_base < -EDGE else "경계"
        elif d_base > EDGE:
            verdict = "놓침(차체)"
        elif out["result"] == "도달":
            d_arm, l_arm, o_arm = truth_depth(node.robot_points(np.array(out["q"])), obs)
            pair = f"{l_arm}~{o_arm}"
            if d_arm > EDGE:
                verdict = "놓침(팔)"
            elif d_arm > -EDGE:
                verdict = "경계"
            d_arm = round(d_arm * 1000, 2)
        nb = stop @ local
        rows.append(
            {
                "trial": trial,
                "station": n,
                "neighbor": k,
                "neighbor_x": round(nb[0, 3], 3),
                "neighbor_y": round(nb[1, 3], 3),
                "neighbor_yaw": round(math.degrees(math.atan2(nb[1, 0], nb[0, 0])), 1),
                "result": out["result"],
                "chassis_depth_mm": round(d_base * 1000, 2),
                "arm_depth_mm": d_arm,
                "deepest_pair": pair,
                "verdict": verdict,
            }
        )
        r = rows[-1]
        print(
            f"  {trial:3d} station_{n} 옆 station_{k} ({r['neighbor_x']:+.2f}, "
            f"{r['neighbor_y']:+.2f}, {r['neighbor_yaw']:+.0f}°)  {r['result']:16s} "
            f"차체 {r['chassis_depth_mm']:+8.2f} 팔 {d_arm!s:>8} mm  {verdict}",
            flush=True,
        )
    node.set_obstacles([])
    tag = " (--own-only: 130 이전 동작)" if args.own_only else ""
    count = {
        v: sum(r["verdict"] == v for r in rows) for v in dict.fromkeys(r["verdict"] for r in rows)
    }
    print(f"\n== B. 이웃 설비{tag}: {count}")
    print(
        "   결과별: "
        + str(
            {
                v: sum(r["result"] == v for r in rows)
                for v in dict.fromkeys(r["result"] for r in rows)
            }
        )
    )
    return rows, not any(r["verdict"].startswith(("놓침", "거짓")) for r in rows)


# ---------- C. 통째 이동 ----------
def grid(node, arm, st, step):
    """yaw 0, 그대로 모드로 정차 격자 판정 (reach_check main 과 같은 순서·초기값)"""
    rng = np.random.default_rng(0)
    hx, hy = st["zone_size"][0] / 2, st["zone_size"][1] / 2
    out, warm = {}, []
    for dx in np.arange(-hx, hx + 1e-9, step):
        for dy in np.arange(-hy, hy + 1e-9, step):
            stop = st["zone"] @ tf((dx, dy, 0))
            stop[2, 3] = 0.0
            r, warm = evaluate(node, arm, st, stop, JUDGE, rng, warm)
            out[(round(dx, 3), round(dy, 3))] = r
    return out


def run_shift(node, arm, args, rng):
    base = ET.parse(args.world).getroot()
    stations0 = load_stations(base)
    rows, ok = [], True
    for n in args.station or sorted(stations0):
        ref = grid(node, arm, stations0[n], args.step)
        print(f"  station_{n} 원래 배치: 도달 {sum(r['result'] == '도달' for r in ref.values())}")
        for s in range(args.shifts):
            dx, dy = rng.uniform(-0.3, 0.3, 2)
            dyaw = rng.uniform(-30, 30)
            root = copy.deepcopy(base)
            st_pose = stations0[n]["pose"]
            # 설비 원점을 중심으로 돌리고 옮기는 강체 변환을 설비·정차 구역에 똑같이 준다
            w = (
                tf((dx, dy, 0))
                @ st_pose
                @ rot((0, 0, 1), math.radians(dyaw))
                @ np.linalg.inv(st_pose)
            )
            for name in (f"station_{n}", f"station_{n}_stop_zone"):
                model = find_model(root, name)
                set_pose(model, w @ parse_pose(model.findtext("pose")))
            got = grid(node, arm, load_stations(root)[n], args.step)
            diff = []
            for cell, r0 in ref.items():
                r1 = got[cell]
                if r0["result"] != r1["result"]:
                    # 허용 오차 경계(±0.5° / ±0.1 mm)에 걸친 칸은 부동소수 차이로 갈릴 수 있다
                    edge = any(
                        isinstance(r.get("ang_deg"), float)
                        and abs(r["ang_deg"] - JUDGE.ang_tol) < 0.5
                        or isinstance(r.get("pos_mm"), float)
                        and abs(r["pos_mm"] - JUDGE.pos_tol) < 0.1
                        for r in (r0, r1)
                    )
                    diff.append((cell, r0["result"], r1["result"], edge))
            hard = [x for x in diff if not x[3]]
            ok &= not hard
            rows.append(
                {
                    "station": n,
                    "shift": s,
                    "dx": round(dx, 3),
                    "dy": round(dy, 3),
                    "dyaw": round(dyaw, 1),
                    "cells": len(ref),
                    "mismatch": len(hard),
                    "edge_mismatch": len(diff) - len(hard),
                    "detail": ";".join(f"{c}:{a}->{b}" for c, a, b, _ in diff),
                }
            )
            print(
                f"  station_{n} 이동 ({dx:+.2f}, {dy:+.2f}, {dyaw:+.0f}°): "
                f"{len(ref)}칸 중 불일치 {len(hard)} (경계 {len(diff) - len(hard)})  "
                f"{'OK' if not hard else 'FAIL ' + rows[-1]['detail']}",
                flush=True,
            )
    node.set_obstacles([])
    print(f"\n== C. 통째 이동: {'통과' if ok else '실패'} ({len(rows)}회)")
    return rows, ok


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"CSV: {path}")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("test", choices=["onset", "neighbor", "shift", "all"])
    default_world = get_package_share_directory("robot_description") + "/worlds/factory.sdf"
    parser.add_argument("--world", default=default_world)
    parser.add_argument("--station", type=int, action="append", help="설비 번호 (여러 번 가능)")
    parser.add_argument("--tol", type=float, default=1.0, help="A: 접촉 거리 허용 차 [mm]")
    parser.add_argument("--trials", type=int, default=40, help="B: 무작위 배치 수")
    parser.add_argument("--own-only", action="store_true", help="B: 130 이전 동작 재현")
    parser.add_argument("--shifts", type=int, default=3, help="C: 설비별 이동 횟수")
    parser.add_argument("--step", type=float, default=0.1, help="C: 정차 격자 간격 [m]")
    parser.add_argument("--csv", help="결과 CSV 접두사 (<접두사>_onset.csv 등)")
    args = parser.parse_args()

    rclpy.init()
    node = LayoutChecker()
    node.wait_ready()
    rng = np.random.default_rng(0)
    arm = ArmFK(node.urdf)
    node.check_fk(arm, rng)
    stations = load_stations(args.world)

    passed = True
    tests = ["onset", "neighbor", "shift"] if args.test == "all" else [args.test]
    for test in tests:
        print(f"\n# {test}", flush=True)
        if test == "onset":
            rows, ok = run_onset(node, arm, stations, args, rng)
        elif test == "neighbor":
            rows, ok = run_neighbor(node, arm, args, rng)
        else:
            rows, ok = run_shift(node, arm, args, rng)
        passed &= ok
        if args.csv:
            write_csv(f"{args.csv}_{test}.csv", rows)
    node.destroy_node()
    rclpy.shutdown()
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
