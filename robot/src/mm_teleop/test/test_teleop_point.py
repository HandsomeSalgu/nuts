"""teleop_point 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q robot/src/mm_teleop/test`."""

import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import teleop_ik as ik  # noqa: E402
import teleop_point as tp  # noqa: E402
import touch_locate as tl  # noqa: E402
from arm_urdf import urdf  # noqa: E402

CHAIN, _ = ik.chain_from_urdf(urdf())
# 작업 자세 (test_teleop_ik 와 같음): TCP 약 (0.31, -0.06, 0.16) m, 기울기 약 -0.2 rad
# (공구가 거의 수평)
WORK = {"shoulder_pan": 0.2, "shoulder_lift": -0.8, "elbow_flex": 1.0, "wrist_flex": 0.0}
DT = 0.02
LIMITS = ik.TcpLimits(
    v_linear=0.05, v_pitch=0.3, joint_cap=0.3, max_lead=0.1, min_z=0.02, min_radius=0.1, dt=DT
)
WIDE = {joint: (-1.7, 1.7) for joint in ik.ARM_JOINTS}
STANDOFF = tp.POINT_STANDOFF
DOWN = tp.APPROACH_PITCH
UP = np.array([0.0, 0.0, 1.0])


def below(radius, angle, z):
    """베이스 회전축에서 radius [m], 방위 angle [rad], 높이 z [m] 인 점 (볼트 머리 대신)."""
    ox, oy = CHAIN.pan_origin
    return np.array([ox + radius * math.cos(angle), oy + radius * math.sin(angle), z])


POINT = below(0.18, 0.2, 0.0)  # 목표 TCP 는 3 cm 위 (0.03 m)
GOAL = POINT + STANDOFF * UP
# 이미 공구가 수직으로 목표에 선 자세
VERT, _ok = tl.solve_pose(CHAIN, WORK, GOAL, DOWN, WIDE)
assert _ok


def tcp(q):
    return ik.tcp_pose(CHAIN, q)[:3, 3]


def approach(q):
    return ik.tcp_pose(CHAIN, q)[:3, 2]


def advance(target, point, speed=1.0, measured=None, ranges=WIDE, chain=CHAIN, limits=LIMITS):
    measured = dict(target) if measured is None else measured
    return tp.advance_point(chain, target, point, speed, measured, ranges, limits, STANDOFF)


def run(q, point, speed=1.0, ticks=3000, limits=LIMITS):
    """목표를 바로 따라간다고 보고 닿을 때까지 돈다. (마지막 관절 값, 관절 값 기록, 마지막 결과)."""
    poses = [dict(q)]
    moved = None
    for _ in range(ticks):
        moved = tp.advance_point(CHAIN, q, point, speed, q, WIDE, limits, STANDOFF)
        q = dict(moved.target)
        poses.append(q)
        if moved.reached:
            break
    return q, poses, moved


def line_distance(point, origin, direction):
    v = np.asarray(point) - origin
    return float(np.linalg.norm(v - (v @ direction) * direction))


class TestGoalPosition:  # 질문 25: 점 바로 위 standoff
    def test_straight_above_the_point(self):
        assert tp.goal_position((0.2, -0.05, 0.01), 0.03) == pytest.approx((0.2, -0.05, 0.04))

    def test_needs_no_horizontal_direction(self):  # 베이스 회전축 위의 점도 목표가 있다
        ox, oy = CHAIN.pan_origin
        assert tp.goal_position((ox, oy, 0.0), 0.03) == pytest.approx((ox, oy, 0.03))

    def test_approach_is_straight_down(self):
        assert DOWN == pytest.approx(-math.pi / 2)


class TestAdvancePoint:
    def test_reaches_straight_above_with_the_tool_pointing_down(self):  # 질문 25
        q, _, last = run(WORK, POINT)
        assert last.reached
        assert last.limited == ()
        assert np.linalg.norm(tcp(q) - GOAL) < 0.002
        assert abs(ik.wrap_angle(ik.pitch(CHAIN, q) - DOWN)) <= tp.PITCH_TOLERANCE + 1e-6
        assert line_distance(POINT, tcp(q), approach(q)) < 0.002  # 공구 축이 볼트를 지난다
        assert (POINT - tcp(q)) @ approach(q) == pytest.approx(STANDOFF, abs=0.002)

    def test_after_reaching_forward_goes_down_the_bolt_axis(self):  # 질문 25: 도착 뒤 TCP 앞(W)
        q, _, last = run(WORK, POINT)
        ref = last.pitch_ref  # teleop_node 가 TCP 조작으로 넘겨 지키는 기울기
        assert ref == DOWN
        start = tcp(q)
        no_floor = ik.TcpLimits(0.05, 0.3, 0.3, 0.1, -1.0, 0.1, DT)  # 목표 0.03 m 아래로 2 cm 가게
        for _ in range(20):  # 비율 1 로 0.4 s = 2 cm
            moved = ik.advance_tcp(CHAIN, q, (1.0, 0.0, 0.0, 0.0), ref, q, WIDE, no_floor)
            q, ref = dict(moved.target), moved.pitch_ref
        travel = tcp(q) - start
        # 아래로 간다 (관절 속도 상한(질문 14)이 빠르기를 줄여 2 cm 보다 덜 갈 수 있다. 방향만 본다)
        assert travel[2] < -0.015
        assert np.linalg.norm(travel[:2]) < 0.0005  # 옆으로는 0.5 mm 안
        assert line_distance(POINT, tcp(q), approach(q)) < 0.002  # 볼트 축 위

    def test_goes_in_a_straight_line_while_tilting(self):  # 질문 26
        _, poses, _ = run(WORK, POINT)
        path = np.array([tcp(q) for q in poses])
        start, end = path[0], path[-1]
        direction = (end - start) / np.linalg.norm(end - start)
        assert max(line_distance(p, start, direction) for p in path) < 0.003

    def test_position_and_tilt_finish_together(self):  # 질문 26
        _, poses, last = run(WORK, POINT)
        assert last.reached
        d0 = np.linalg.norm(tcp(poses[0]) - GOAL)
        a0 = abs(ik.wrap_angle(DOWN - ik.pitch(CHAIN, poses[0])))
        for q in poses:
            left_distance = np.linalg.norm(tcp(q) - GOAL) / d0
            left_angle = abs(ik.wrap_angle(DOWN - ik.pitch(CHAIN, q))) / a0
            assert left_distance == pytest.approx(left_angle, abs=0.05)

    def test_tilts_in_place_when_already_above(self):
        tilted, ok = tl.solve_pose(CHAIN, WORK, GOAL, -1.0, WIDE)  # 목표 위치, 공구는 비스듬히
        assert ok
        q, poses, last = run(tilted, POINT)
        assert last.reached
        # 기울기를 바꾸는 동안 한 걸음의 선형 근사로 TCP 가 조금 밀렸다가 끝에서 맞는다
        # (TCP 기울기 키와 같음. 11/10 실물에서 17° 에 1.1 mm). 시작 자세도 목표에서 0.7 mm 떨어짐
        assert max(np.linalg.norm(tcp(p) - GOAL) for p in poses) < 0.003
        assert abs(ik.wrap_angle(ik.pitch(CHAIN, q) - DOWN)) <= tp.PITCH_TOLERANCE + 1e-6

    def test_speed_ratio_sets_the_step_when_only_moving(self):
        point = below(0.18, 0.5, 0.0)  # 수직인 채 옆으로 5 cm 남짓
        for speed in (1.0, 0.5):
            moved = advance(VERT, point, speed=speed)
            step = np.linalg.norm(tcp(moved.target) - tcp(VERT))
            assert step == pytest.approx(speed * LIMITS.v_linear * DT, rel=0.05)

    def test_speed_ratio_sets_the_tilt_rate_when_tilting_dominates(self):
        # 관절 속도 상한(질문 14)이 걸음을 줄이지 않게 상한은 크게 둔다
        fast = ik.TcpLimits(0.05, 0.3, 1.0, 0.1, 0.02, 0.1, DT)
        for speed in (1.0, 0.5):
            # 기울기 1.4 rad 가 직선 0.17 m 보다 오래 걸린다
            moved = advance(WORK, POINT, speed=speed, limits=fast)
            turned = ik.wrap_angle(ik.pitch(CHAIN, moved.target) - ik.pitch(CHAIN, WORK))
            assert turned == pytest.approx(-speed * LIMITS.v_pitch * DT, rel=0.1)

    # 거리를 한 걸음 폭에 걸쳐 바꾼다. 마지막 걸음 전 남은 거리가 걸음보다 짧은 경우가 들어간다
    @pytest.mark.parametrize("angle", [0.40, 0.4025, 0.405, 0.4075, 0.41])
    def test_does_not_overshoot(self, angle):
        # 허용 최대 속도에서는 한 걸음(2 mm)이 닿음 판정(1 mm)보다 크다. 마지막 걸음을 남은 거리로
        # 줄이지 않으면 목표를 지나쳐 선다 (관절 속도 상한이 걸음을 줄이지 않게 상한은 크게 둔다)
        fast = ik.TcpLimits(ik.V_LINEAR_ALLOWED, 0.3, 1.0, 0.1, 0.02, 0.1, DT)
        point = below(0.18, angle, 0.0)
        goal = point + STANDOFF * UP
        _, poses, last = run(VERT, point, limits=fast)
        assert last.reached
        start = tcp(VERT)
        length = np.linalg.norm(goal - start)
        along = [(tcp(q) - start) @ (goal - start) / length for q in poses]
        assert max(along) <= length + 1e-4

    def test_at_the_goal_does_not_move_and_reports_reached(self):
        moved = advance(VERT, POINT)
        assert moved.reached
        assert dict(moved.target) == dict(VERT)
        assert moved.limited == ()
        assert moved.pitch_ref == DOWN

    def test_reached_waits_for_the_arm_to_follow(self):  # 리뷰 보완
        behind = {**VERT, "elbow_flex": VERT["elbow_flex"] - 0.08}  # 팔이 아직 따라오는 중
        lagging = advance(VERT, POINT, measured=behind)
        assert not lagging.reached
        assert dict(lagging.target) == dict(VERT)  # 더 움직이지는 않는다
        close = {**VERT, "elbow_flex": VERT["elbow_flex"] - 0.03}  # 손을 떼도 당겨지지 않는 차이
        assert advance(VERT, POINT, measured=close).reached

    def test_settled_needs_every_joint(self):
        assert tp.settled(WORK, WORK)
        assert not tp.settled(WORK, {j: v for j, v in WORK.items() if j != "wrist_flex"})
        assert not tp.settled(WORK, {**WORK, "shoulder_pan": WORK["shoulder_pan"] + 0.051})

    def test_zero_speed_is_a_stop(self):
        moved = advance(WORK, POINT, speed=0.0)
        assert dict(moved.target) == WORK
        assert (moved.limited, moved.pitch_ref, moved.reached) == ((), None, False)

    def test_without_chain_does_not_move(self):
        moved = advance(WORK, POINT, chain=None)
        assert dict(moved.target) == WORK
        assert moved.limited == ("tcp_unavailable",)
        assert not moved.reached

    def test_point_near_the_base_axis_stops_at_the_axis_limit(self):  # 작업 공간 (질문 16)
        q, _, last = run(VERT, below(0.05, 0.2, 0.0), ticks=600)
        assert not last.reached
        assert "tcp_min_radius" in last.limited
        assert ik.axis_radius(CHAIN, tcp(q)) >= LIMITS.min_radius - ik.WORKSPACE_SLACK - 1e-6

    def test_lagging_joint_slows_the_motion(self):  # 앞섬 제한 (질문 15, advance_tcp 를 거침)
        free = advance(WORK, POINT)
        steps = {j: free.target[j] - WORK[j] for j in ik.ARM_JOINTS}
        mover = max(steps, key=lambda j: abs(steps[j]))
        lag = {**WORK, mover: WORK[mover] - math.copysign(0.1, steps[mover])}
        slowed = advance(WORK, POINT, measured=lag)
        assert dict(slowed.target) == WORK
        assert mover in slowed.limited
        assert not slowed.reached

    def test_stops_at_the_floor_and_never_reaches_a_goal_below_it(self):  # 작업 공간 (질문 16)
        floor = GOAL[2] + 0.01  # 목표가 하한보다 1 cm 아래
        limits = ik.TcpLimits(0.05, 0.3, 0.3, 0.1, floor, 0.1, DT)
        q, _, last = run(WORK, POINT, ticks=600, limits=limits)
        assert not last.reached
        assert "tcp_min_z" in last.limited
        assert tcp(q)[2] >= floor - ik.WORKSPACE_SLACK - 1e-6

    def test_stops_at_a_keepout_box_on_the_way(self):  # 질문 24
        box = ik.Box(
            (GOAL[0] - 0.1, GOAL[1] - 0.1, GOAL[2] - 0.05),
            (GOAL[0] + 0.1, GOAL[1] + 0.1, GOAL[2] + 0.02),
        )
        limits = ik.TcpLimits(0.05, 0.3, 0.3, 0.1, -1.0, 0.1, DT, keepout=(box,))
        q, _, last = run(WORK, POINT, ticks=600, limits=limits)
        assert not last.reached
        assert "tcp_keepout" in last.limited
        assert tcp(q)[2] >= GOAL[2] + 0.02 - ik.WORKSPACE_SLACK - 1e-6


class TestCheckParams:
    def test_accepts_default_and_ends(self):
        assert tp.check_params(tp.POINT_STANDOFF) == ""
        assert tp.check_params(tp.MIN_STANDOFF) == ""
        assert tp.check_params(tp.MAX_STANDOFF) == ""

    # 0 은 리뷰 보완: 목표가 표면 위라 깊이 오차만큼 공구가 물체를 민다
    @pytest.mark.parametrize("standoff", [0.0, -0.01, tp.MAX_STANDOFF + 0.01, math.nan, math.inf])
    def test_rejects_bad_values(self, standoff):
        assert tp.check_params(standoff)


# ---- keep 방식 (11/11 9b1a3d9 의 질문 19 방식, -185 에서 point_approach 로 다시 고를 수 있게) ----


def point_near(q, offset):
    """q 에서 공구 축 standoff 앞 점에서 offset [m] 만큼 옮긴 점 (터치한 점 대신)."""
    return tcp(q) + STANDOFF * approach(q) + np.array(offset)


def run_keep(q, point, speed=1.0, ticks=3000, limits=LIMITS):
    ref = None
    moved = None
    path = [tcp(q)]
    for _ in range(ticks):
        moved = tp.advance_point(CHAIN, q, point, speed, q, WIDE, limits, STANDOFF, tp.KEEP, ref)
        q, ref = dict(moved.target), moved.pitch_ref
        path.append(tcp(q))
        if moved.reached:
            break
    return q, np.array(path), moved


class TestKeepApproach:
    def test_front_goal_level_tool_stands_back_horizontally(self):
        ox, oy = CHAIN.pan_origin
        point = (ox + 0.30, oy, 0.10)
        goal = tp.front_goal(CHAIN, point, 0.0, 0.03)
        assert goal == pytest.approx((ox + 0.27, oy, 0.10), abs=1e-6)

    def test_front_goal_on_the_base_axis_is_none(self):
        ox, oy = CHAIN.pan_origin
        assert tp.front_goal(CHAIN, (ox, oy + 0.005, 0.1), 0.0, 0.03) is None

    def test_reaches_a_point_in_front_keeping_the_pitch(self):  # 질문 19, 13
        point = point_near(WORK, (0.0, 0.04, -0.03))
        q, _, last = run_keep(WORK, point)
        assert last.reached
        assert last.limited == ()
        assert line_distance(point, tcp(q), approach(q)) < 0.002
        assert np.linalg.norm(tcp(q) + STANDOFF * approach(q) - point) < 0.002
        assert ik.pitch(CHAIN, q) == pytest.approx(ik.pitch(CHAIN, WORK), abs=0.01)

    def test_goes_in_a_straight_line(self):
        _, path, _ = run_keep(WORK, point_near(WORK, (0.0, 0.05, 0.0)))
        start, end = path[0], path[-1]
        direction = (end - start) / np.linalg.norm(end - start)
        assert max(line_distance(p, start, direction) for p in path) < 0.003

    def test_point_on_the_base_axis_does_not_move(self):
        ox, oy = CHAIN.pan_origin
        moved = tp.advance_point(
            CHAIN, WORK, (ox, oy, 0.1), 1.0, WORK, WIDE, LIMITS, STANDOFF, tp.KEEP
        )
        assert moved.target == WORK and moved.limited == ("tcp_min_radius",)

    def test_zero_speed_is_a_stop(self):
        point = point_near(WORK, (0.0, 0.04, 0.0))
        moved = tp.advance_point(CHAIN, WORK, point, 0.0, WORK, WIDE, LIMITS, STANDOFF, tp.KEEP)
        assert moved.target == WORK and not moved.reached

    def test_vertical_is_the_default(self):
        point = below(0.18, 0.2, 0.0)
        a = tp.advance_point(CHAIN, WORK, point, 1.0, WORK, WIDE, LIMITS, STANDOFF)
        b = tp.advance_point(CHAIN, WORK, point, 1.0, WORK, WIDE, LIMITS, STANDOFF, tp.VERTICAL)
        assert a == b


def run_above(q, point, speed=1.0, ticks=5000, limits=LIMITS):
    """above 로 닿을 때까지. (마지막 관절 값, 주기마다 (TCP, 기울기), 마지막 결과)."""
    ref = None
    moved = None
    trace = [(tcp(q), ik.pitch(CHAIN, q))]
    for _ in range(ticks):
        moved = tp.advance_point(CHAIN, q, point, speed, q, WIDE, limits, STANDOFF, tp.ABOVE, ref)
        q, ref = dict(moved.target), moved.pitch_ref
        trace.append((tcp(q), ik.pitch(CHAIN, q)))
        if moved.reached:
            break
    return q, trace, moved


# 공구를 1 rad 숙인 자세: 기울기를 지킨 채로 POINT 위에 설 수 있다
TILTED = {**WORK, "wrist_flex": 0.8}


class TestAboveApproach:
    """point_approach:=above: 지금 기울기로 점 바로 위까지 간 뒤 그 자리에서 수직으로 숙인다."""

    def test_ends_straight_above_the_point_pointing_down(self):
        for start in (WORK, TILTED):
            q, _, last = run_above(start, POINT)
            assert last.reached and last.limited == ()
            assert np.linalg.norm(tcp(q) - GOAL) < 0.002
            assert ik.pitch(CHAIN, q) == pytest.approx(DOWN, abs=math.radians(1.5))
            assert line_distance(POINT, tcp(q), approach(q)) < 0.002  # 공구 축이 점을 지난다

    def test_moves_first_with_the_pitch_held_then_tilts_in_place(self):
        start = ik.pitch(CHAIN, TILTED)
        _, trace, _ = run_above(TILTED, POINT)
        far = [pitch for p, pitch in trace if np.linalg.norm(p - GOAL) > 0.005]
        assert far and max(abs(pitch - start) for pitch in far) < 0.01
        tilting = [p for p, pitch in trace if abs(pitch - start) > 0.05]
        assert tilting and max(np.linalg.norm(p - GOAL) for p in tilting) < 0.003

    def test_nearly_level_tool_to_a_low_point_tilts_on_the_way(self):
        # WORK 는 공구가 거의 수평(-0.2 rad)이라 기울기를 지킨 채로는 낮은 점 위에 설 수 없다
        _, ok = tl.solve_pose(CHAIN, WORK, GOAL, ik.pitch(CHAIN, WORK), WIDE)
        assert not ok
        _, trace, last = run_above(WORK, POINT)
        assert last.reached
        far = [pitch for p, pitch in trace if np.linalg.norm(p - GOAL) > 0.005]
        assert min(far) < ik.pitch(CHAIN, WORK) - 0.1  # 가는 중에 숙였다

    def test_already_down_above_the_point_is_reached(self):
        moved = tp.advance_point(CHAIN, VERT, POINT, 1.0, VERT, WIDE, LIMITS, STANDOFF, tp.ABOVE)
        assert moved.target == VERT and moved.reached and moved.pitch_ref == DOWN

    def test_zero_speed_is_a_stop(self):
        moved = tp.advance_point(CHAIN, WORK, POINT, 0.0, WORK, WIDE, LIMITS, STANDOFF, tp.ABOVE)
        assert moved.target == WORK and not moved.reached


class TestForward:
    """point_forward: vertical/above 목표를 회전축에서 점을 향하는 수평 방향으로 민다."""

    def test_shift_is_horizontal_away_from_the_axis(self):
        ox, oy = CHAIN.pan_origin
        moved = tp.shift_forward(CHAIN, (ox + 0.2, oy, 0.05), 0.005)
        assert moved == pytest.approx((ox + 0.205, oy, 0.05), abs=1e-9)

    def test_zero_or_on_the_axis_keeps_the_point(self):
        ox, oy = CHAIN.pan_origin
        assert tp.shift_forward(CHAIN, POINT, 0.0) == pytest.approx(POINT)
        on_axis = (ox, oy + 0.005, 0.1)
        assert tp.shift_forward(CHAIN, on_axis, 0.01) == pytest.approx(on_axis)

    def test_above_ends_forward_of_the_point(self):
        forward = 0.005
        q = dict(WORK)
        moved = None
        ref = None
        for _ in range(5000):
            moved = tp.advance_point(
                CHAIN, q, POINT, 1.0, q, WIDE, LIMITS, STANDOFF, tp.ABOVE, ref, forward
            )
            q, ref = dict(moved.target), moved.pitch_ref
            if moved.reached:
                break
        assert moved.reached
        want = tp.shift_forward(CHAIN, POINT, forward) + STANDOFF * UP
        assert np.linalg.norm(tcp(q) - want) < 0.002

    def test_keep_ignores_forward(self):
        point = point_near(WORK, (0.0, 0.04, 0.0))
        a = tp.advance_point(CHAIN, WORK, point, 1.0, WORK, WIDE, LIMITS, STANDOFF, tp.KEEP)
        b = tp.advance_point(
            CHAIN, WORK, point, 1.0, WORK, WIDE, LIMITS, STANDOFF, tp.KEEP, None, 0.01
        )
        assert a == b

    def test_range_is_checked(self):
        assert tp.check_params(0.03, tp.ABOVE, 0.005) == ""
        assert "point_forward" in tp.check_params(0.03, tp.ABOVE, 0.05)
        assert "point_forward" in tp.check_params(0.03, tp.ABOVE, float("nan"))


class TestApproachParam:
    def test_accepts_all(self):
        assert tp.check_params(0.03, tp.VERTICAL) == ""
        assert tp.check_params(0.03, tp.KEEP) == ""
        assert tp.check_params(0.01, tp.ABOVE) == ""

    def test_rejects_unknown(self):
        assert "point_approach" in tp.check_params(0.03, "sideways")
