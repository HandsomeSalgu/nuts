"""teleop_ik 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q robot/src/mm_teleop/test`."""

import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import teleop_ik as ik  # noqa: E402
from arm_urdf import ARM, urdf  # noqa: E402

CHAIN, ERROR = ik.chain_from_urdf(urdf())
REST = {"shoulder_pan": 0.0, "shoulder_lift": -1.66, "elbow_flex": 1.54, "wrist_flex": 0.13}
# 작업 자세: 공구가 앞을 향하고(기울기 약 -11°) 특이점에서 먼 자세
WORK = {"shoulder_pan": 0.2, "shoulder_lift": -0.8, "elbow_flex": 1.0, "wrist_flex": 0.0}
DT = 0.02


def run(q, ratios, seconds, v_linear=ik.V_LINEAR, v_pitch=ik.V_PITCH, cap=0.3):
    """비율을 seconds 동안 적용한 관절 값 (목표를 바로 따라간다고 본다)."""
    ref = None
    for _ in range(round(seconds / DT)):
        step = ik.joint_velocities(CHAIN, q, ratios, ref, v_linear, v_pitch, cap)
        ref = step.pitch_ref
        q = {**q, **{j: q[j] + v * DT for j, v in zip(ik.ARM_JOINTS, step.velocities, strict=True)}}
    return q


def position(q):
    return ik.tcp_pose(CHAIN, q)[:3, 3]


class TestChain:
    def test_builds_from_real_urdf(self):
        assert ERROR == ""
        assert CHAIN.pan_origin == pytest.approx((0.0388353, 0.0), abs=1e-6)
        assert CHAIN.forward == pytest.approx((1.0, 0.0, 0.0), abs=1e-3)  # 옆 어긋남 0.2 mm

    def test_missing_chain(self):
        chain, error = ik.chain_from_urdf(urdf(ARM[:-1]))  # gripper_frame_link 없음
        assert chain is None
        assert "gripper_frame_link" in error

    def test_missing_arm_joint(self):
        arm = [("elbow_flex", "fixed", *row[2:]) if row[0] == "elbow_flex" else row for row in ARM]
        chain, error = ik.chain_from_urdf(urdf(arm))
        assert chain is None
        assert "elbow_flex" in error

    def test_rejects_prismatic_joint(self):
        arm = [(row[0], "prismatic", *row[2:]) if row[0] == "wrist_flex" else row for row in ARM]
        assert ik.chain_from_urdf(urdf(arm))[0] is None

    def test_parent_loop_does_not_hang(self):  # 리뷰 보완
        loop = [("loop", "fixed", "gripper_link", "shoulder_link", "0 0 0", "0 0 0")]
        arm = [row for row in ARM if row[0] != "shoulder_pan"] + loop
        chain, error = ik.chain_from_urdf(urdf(arm))
        assert chain is None
        assert error

    def test_joint_without_parent(self):
        xml = urdf().replace('<parent link="wrist_link"/>', "")
        chain, error = ik.chain_from_urdf(xml)
        assert chain is None
        assert error

    def test_zero_axis(self):
        xml = urdf().replace(
            '<axis xyz="0 0 1"/></joint><joint name="shoulder_lift"',
            '<axis xyz="0 0 0"/></joint><joint name="shoulder_lift"',
        )
        chain, error = ik.chain_from_urdf(xml)
        assert chain is None
        assert "shoulder_pan" in error


class TestPose:
    def test_stretched_pose(self):  # 관절이 모두 0 이면 팔이 수평으로 다 뻗는다
        pose = ik.tcp_pose(CHAIN, {})
        assert pose[:3, 3] == pytest.approx([0.4108, -0.0002, 0.2344], abs=1e-4)
        assert pose[:3, 2] == pytest.approx([1.0, 0.0, 0.0], abs=1e-4)

    def test_rest_pose(self):  # 11/10 작업대 시험의 접은 자세
        assert position(REST) == pytest.approx([0.2666, -0.0002, 0.1540], abs=1e-4)
        assert ik.pitch(CHAIN, REST) == pytest.approx(math.radians(-0.57), abs=1e-3)

    def test_spindle_does_not_move_tcp_or_approach(self):
        turned = ik.tcp_pose(CHAIN, {**REST, "wrist_roll": 1.0})
        assert turned[:3, 3] == pytest.approx(position(REST), abs=1e-9)
        assert turned[:3, 2] == pytest.approx(ik.tcp_pose(CHAIN, REST)[:3, 2], abs=1e-9)

    def test_pitch_up_when_elbow_unfolds(self):
        assert ik.pitch(CHAIN, {**REST, "elbow_flex": 1.2}) == pytest.approx(
            math.radians(18.9), abs=2e-3
        )


class TestApproachFrame:
    def test_rest_frame_is_forward_left_up(self):
        frame = ik.approach_frame(CHAIN, REST)
        assert frame[:, 0] == pytest.approx([1.0, 0.0, -0.01], abs=1e-3)
        assert frame[:, 1] == pytest.approx([0.0, 1.0, 0.0], abs=1e-3)
        assert frame[:, 2] == pytest.approx([0.01, 0.0, 1.0], abs=1e-3)

    def test_left_turns_with_the_base(self):
        frame = ik.approach_frame(CHAIN, {**REST, "shoulder_pan": 0.5})
        heading = ik.heading(CHAIN, {"shoulder_pan": 0.5})
        assert frame[:, 1] @ heading == pytest.approx(0.0, abs=1e-9)
        assert frame[2, 1] == pytest.approx(0.0, abs=1e-9)  # 왼쪽은 늘 수평

    @pytest.mark.parametrize("seed", range(20))
    def test_orthonormal_right_handed_everywhere(self, seed):
        rng = np.random.default_rng(seed)
        q = dict(zip(ik.ARM_JOINTS, rng.uniform(-1.6, 1.6, 4), strict=True))
        frame = ik.approach_frame(CHAIN, q)
        assert frame.T @ frame == pytest.approx(np.eye(3), abs=1e-9)
        assert np.linalg.det(frame) == pytest.approx(1.0, abs=1e-9)

    def test_pointing_straight_down_up_axis_points_outward(self):
        # 기울기 -90°: 위(z)는 바깥(앞)을 향한다. 기울기 0 에서 이어지는 방향
        down = {**REST, "wrist_flex": 1.691}
        assert ik.pitch(CHAIN, down) == pytest.approx(-math.pi / 2, abs=1e-3)
        frame = ik.approach_frame(CHAIN, down)
        assert frame[:, 2] @ ik.heading(CHAIN, down) > 0.99
        assert frame[:, 0] @ ik.UP < -0.99


class TestJointVelocities:
    def test_zero_ratios_do_not_move(self):
        step = ik.joint_velocities(CHAIN, REST, ik.TCP_ZERO, 0.3, 0.05, 0.3, 0.3)
        assert step.velocities == ik.TCP_ZERO
        assert step.pitch_ref is None  # 다음에 움직일 때 그때 기울기를 잡는다

    @pytest.mark.parametrize("axis", [0, 1, 2])
    def test_moves_along_the_approach_frame_axis(self, axis):
        ratios = tuple(0.2 if i == axis else 0.0 for i in range(4))
        q = run(WORK, ratios, 0.4)
        moved = position(q) - position(WORK)
        wanted = ik.approach_frame(CHAIN, WORK)[:, axis] * 0.2 * ik.V_LINEAR * 0.4
        assert np.linalg.norm(moved - wanted) < 0.1 * np.linalg.norm(wanted)
        assert ik.pitch(CHAIN, q) == pytest.approx(ik.pitch(CHAIN, WORK), abs=math.radians(0.1))

    def test_folded_pose_moves_forward_slower_but_straight(self):
        # 접은 자세는 특이점 가까이라 감쇠로 느려진다. 방향은 그대로이고 빨라지지는 않는다
        q = run(REST, (0.2, 0.0, 0.0, 0.0), 0.4)
        moved = position(q) - position(REST)
        forward = ik.approach_frame(CHAIN, REST)[:, 0]
        assert moved @ forward / np.linalg.norm(moved) > 0.99
        assert 0.0 < np.linalg.norm(moved) <= 0.2 * ik.V_LINEAR * 0.4

    def test_pitch_turns_about_the_tcp(self):
        q = run(WORK, (0.0, 0.0, 0.0, 0.2), 0.4)
        assert ik.pitch(CHAIN, q) - ik.pitch(CHAIN, WORK) == pytest.approx(0.2 * 0.3 * 0.4, rel=0.1)
        assert np.linalg.norm(position(q) - position(WORK)) < 0.001

    def test_joint_speed_cap_scales_all_joints(self):
        # 다 뻗은 자세(특이점) 근처에서 앞으로 밀면 관절 속도가 커진다
        near = {"shoulder_pan": 0.0, "shoulder_lift": 0.0, "elbow_flex": 0.02, "wrist_flex": 0.0}
        step = ik.joint_velocities(CHAIN, near, (1.0, 0.0, 0.0, 0.0), None, 0.1, 0.3, 0.3)
        assert max(abs(v) for v in step.velocities) <= 0.3 + 1e-12

    def test_holds_pitch_reference(self):
        off = ik.pitch(CHAIN, REST) + 0.1  # 지킬 기울기가 지금보다 0.1 rad 위
        step = ik.joint_velocities(CHAIN, REST, (0.0, 0.1, 0.0, 0.0), off, 0.05, 0.3, 0.3)
        assert step.pitch_ref == off
        q = {j: REST[j] + v * DT for j, v in zip(ik.ARM_JOINTS, step.velocities, strict=True)}
        rate = (ik.pitch(CHAIN, q) - ik.pitch(CHAIN, REST)) / DT
        assert 0.0 < rate <= ik.PITCH_HOLD_MAX * 1.05  # 천천히 되돌린다

    def test_pitch_keys_release_the_reference(self):
        step = ik.joint_velocities(CHAIN, REST, (0.0, 0.0, 0.0, 0.5), 0.0, 0.05, 0.3, 0.3)
        assert step.pitch_ref is None

    def test_non_finite_pose_does_not_move(self):
        bad = {**REST, "elbow_flex": math.nan}
        step = ik.joint_velocities(CHAIN, bad, (1.0, 0.0, 0.0, 0.0), None, 0.05, 0.3, 0.3)
        assert step.velocities == ik.TCP_ZERO


def step_toward(q, direction, size=0.01):
    """TCP 를 direction 쪽으로 size [m] 옮기는 관절 걸음 (감쇠 최소제곱 한 번)."""
    velocities = ik.joint_velocities(CHAIN, q, (*direction, 0.0), None, size / DT, 0.3, 10.0)
    return {j: v * DT for j, v in zip(ik.ARM_JOINTS, velocities.velocities, strict=True)}


def moved_by(q, step):
    return {j: q[j] + step[j] for j in q}


def axis_distance(point):
    return math.hypot(point[0] - CHAIN.pan_origin[0], point[1] - CHAIN.pan_origin[1])


class TestWorkspace:
    def test_free_step_is_not_scaled(self):
        scale, hit = ik.workspace_scale(CHAIN, REST, step_toward(REST, (0, 0, 1)), 0.02, 0.1)
        assert scale == 1.0
        assert hit == ()

    def test_stops_at_the_height_floor(self):
        step = step_toward(WORK, (0, 0, -1))
        z, after = position(WORK)[2], position(moved_by(WORK, step))[2]
        floor = (
            z - 0.4 * (z - after) + ik.WORKSPACE_SLACK
        )  # 걸음의 40 % 에서 (하한 - 여유)에 닿는다
        scale, hit = ik.workspace_scale(CHAIN, WORK, step, floor, 0.1)
        assert scale == pytest.approx(0.4, abs=0.02)
        assert hit == ("tcp_min_z",)

    def test_sliding_along_the_floor_is_not_stopped_by_tiny_drift(self):  # 리뷰 보완
        z = position(WORK)[2]
        step = step_toward(WORK, (1, 0, 0), size=0.001)  # 앞으로 1 mm, 높이는 거의 그대로
        drop = z - position(moved_by(WORK, step))[2]
        assert abs(drop) < ik.WORKSPACE_SLACK  # 계산 오차 수준
        scale, hit = ik.workspace_scale(CHAIN, WORK, step, z, 0.1)  # 하한에 딱 붙어 있다
        assert scale == 1.0
        assert hit == ()

    def test_below_floor_only_moves_up(self):
        floor = position(REST)[2] + 0.01  # 이미 하한 아래
        down, _ = ik.workspace_scale(CHAIN, REST, step_toward(REST, (0, 0, -1)), floor, 0.1)
        up, _ = ik.workspace_scale(CHAIN, REST, step_toward(REST, (0, 0, 1)), floor, 0.1)
        assert down == 0.0
        assert up == 1.0

    def test_stops_near_the_base_axis(self):
        step = step_toward(WORK, (-1, 0, 0))  # 뒤로 = 베이스 축 쪽
        radius, after = (axis_distance(position(q)) for q in (WORK, moved_by(WORK, step)))
        limit = radius - 0.5 * (radius - after) + ik.WORKSPACE_SLACK
        scale, hit = ik.workspace_scale(CHAIN, WORK, step, -1.0, limit)
        assert scale == pytest.approx(0.5, abs=0.02)
        assert hit == ("tcp_min_radius",)


def box_across(q, step, at, depth=0.2):
    """TCP 가 q 에서 step 만큼 가는 직선이 걸음의 at 비율에서 (여유만큼 안쪽) 면에 닿는 금지 상자.

    가장 많이 움직이는 축의 면이고, 다른 축으로는 넉넉히 넓다."""
    before, after = position(q), position(moved_by(q, step))
    d = after - before
    axis = int(np.argmax(np.abs(d)))
    sign = math.copysign(1.0, d[axis])
    face = before[axis] + at * d[axis] - sign * ik.WORKSPACE_SLACK
    lo, hi = before - 0.2, before + 0.2
    lo[axis], hi[axis] = (face, face + depth) if sign > 0 else (face - depth, face)
    return ik.Box(tuple(lo), tuple(hi))


class TestBoxScale:  # 질문 24: 직선 경로와 상자 (좌표로 바로)
    BOX = ik.Box((0.0, 0.0, 0.0), (0.1, 0.1, 0.1))
    S = ik.WORKSPACE_SLACK

    def test_path_along_an_axis_beside_the_box(self):
        assert ik.box_scale((-0.05, 0.2, 0.05), (0.05, 0.2, 0.05), self.BOX) == 1.0

    def test_path_along_an_axis_into_the_box(self):
        scale = ik.box_scale((-0.05, 0.05, 0.05), (0.05, 0.05, 0.05), self.BOX)
        assert scale == pytest.approx((0.05 + self.S) / 0.1)  # 면에서 여유만큼 안쪽

    def test_path_cutting_a_corner(self):
        scale = ik.box_scale((-0.05, 0.12, 0.05), (0.05, 0.08, 0.05), self.BOX)
        assert scale == pytest.approx((0.1 - self.S - 0.12) / -0.04)  # 늦게 들어가는 y 면

    def test_path_missing_a_corner(self):
        assert ik.box_scale((-0.05, 0.16, 0.05), (0.05, 0.11, 0.05), self.BOX) == 1.0

    def test_inside_deeper_is_zero_and_out_is_free(self):
        assert ik.box_scale((0.05, 0.05, 0.095), (0.05, 0.05, 0.09), self.BOX) == 0.0
        assert ik.box_scale((0.05, 0.05, 0.095), (0.05, 0.05, 0.11), self.BOX) == 1.0

    def test_inside_box(self):
        assert ik.inside_box((0.05, 0.05, 0.05), self.BOX)
        assert not ik.inside_box((0.05, 0.05, 0.1), self.BOX)  # 면 위는 밖


class TestKeepout:  # 질문 24: 차체·장착물 금지 상자
    def test_params_make_boxes_and_skip_empty_ones(self):
        assert ik.keepout_from_params([0.0] * 6) == ((), "")
        assert ik.keepout_from_params([]) == ((), "")
        values = [-0.2, 0.1, -0.1, 0.1, -0.1, 0.02, 0.1, 0.13, -0.02, 0.02, 0.0, 0.05]
        boxes, error = ik.keepout_from_params(values)
        assert error == ""
        assert boxes == (
            ik.Box((-0.2, -0.1, -0.1), (0.1, 0.1, 0.02)),
            ik.Box((0.1, -0.02, 0.0), (0.13, 0.02, 0.05)),
        )

    @pytest.mark.parametrize(
        "values",
        [
            [0.0] * 5,  # 6개씩이 아님
            [0.1, 0.0, 0.0, 0.1, 0.0, 0.1],  # x 최소가 최대보다 큼
            [math.nan, 0.1, 0.0, 0.1, 0.0, 0.1],
            [0.0, math.inf, 0.0, 0.1, 0.0, 0.1],
        ],
    )
    def test_params_reject_bad_values(self, values):
        assert ik.keepout_from_params(values)[1]

    @pytest.mark.parametrize("direction", [(0, 0, -1), (1, 0, 0), (0, 1, 0), (-1, 0, 0)])
    def test_step_into_a_box_stops_at_its_face(self, direction):
        step = step_toward(WORK, direction)
        box = box_across(WORK, step, 0.4)
        scale, hit = ik.workspace_scale(CHAIN, WORK, step, -1.0, 0.0, (box,))
        assert scale == pytest.approx(0.4, abs=1e-9)
        assert hit == ("tcp_keepout",)

    def test_box_beside_the_path_does_not_stop(self):
        step = step_toward(WORK, (0, 0, -1))
        p = position(WORK)
        box = ik.Box((p[0] + 0.01, p[1] - 0.1, p[2] - 0.1), (p[0] + 0.1, p[1] + 0.1, p[2] + 0.1))
        assert ik.workspace_scale(CHAIN, WORK, step, -1.0, 0.0, (box,)) == (1.0, ())

    def test_sliding_along_a_box_face(self):
        p = position(WORK)
        step = step_toward(WORK, (1, 0, 0), size=0.001)  # 앞으로 1 mm, 높이는 거의 그대로
        # TCP 가 윗면 위에 있다
        box = ik.Box((p[0] - 0.1, p[1] - 0.1, p[2] - 0.1), (p[0] + 0.1, p[1] + 0.1, p[2]))
        assert ik.workspace_scale(CHAIN, WORK, step, -1.0, 0.0, (box,)) == (1.0, ())

    def test_inside_a_box_only_moves_out(self):
        p = position(WORK)
        box = ik.Box((p[0] - 0.1, p[1] - 0.1, p[2] - 0.1), (p[0] + 0.1, p[1] + 0.1, p[2] + 0.005))
        down = ik.workspace_scale(CHAIN, WORK, step_toward(WORK, (0, 0, -1)), -1.0, 0.0, (box,))
        up = ik.workspace_scale(CHAIN, WORK, step_toward(WORK, (0, 0, 1)), -1.0, 0.0, (box,))
        assert down == (0.0, ("tcp_keepout",))
        assert up == (1.0, ())

    def test_the_nearest_box_wins(self):
        step = step_toward(WORK, (0, 0, -1))
        near, far = box_across(WORK, step, 0.3), box_across(WORK, step, 0.7)
        scale, hit = ik.workspace_scale(CHAIN, WORK, step, -1.0, 0.0, (far, near))
        assert scale == pytest.approx(0.3, abs=1e-9)
        assert hit == ("tcp_keepout",)

    def test_advance_tcp_stops_at_a_box(self):
        step = step_toward(WORK, (0, 0, -1))
        box = box_across(WORK, step, 0.0)  # TCP 바로 아래가 상자 윗면
        limits = ik.TcpLimits(0.05, 0.3, 0.3, 0.1, -1.0, 0.0, DT, keepout=(box,))
        down = ik.advance_tcp(CHAIN, WORK, (0.0, 0.0, -0.5, 0.0), None, WORK, WIDE, limits)
        assert dict(down.target) == WORK
        assert down.limited == ("tcp_keepout",)
        p = position(WORK)  # 윗면 위에 서 있으면 옆으로는 간다 (높이 하한과 같은 여유)
        face = ik.Box((p[0] - 0.2, p[1] - 0.2, p[2] - 0.2), (p[0] + 0.2, p[1] + 0.2, p[2]))
        limits = ik.TcpLimits(0.05, 0.3, 0.3, 0.1, -1.0, 0.0, DT, keepout=(face,))
        side = ik.advance_tcp(CHAIN, WORK, (0.0, 0.5, 0.0, 0.0), None, WORK, WIDE, limits)
        assert dict(side.target) != WORK
        assert side.limited == ()


LIMITS = ik.TcpLimits(
    v_linear=0.05, v_pitch=0.3, joint_cap=0.3, max_lead=0.1, min_z=0.02, min_radius=0.1, dt=DT
)
WIDE = {joint: (-1.7, 1.7) for joint in ik.ARM_JOINTS}


def advance(target, ratios, measured=None, ranges=WIDE, pitch_ref=None, chain=CHAIN):
    measured = dict(target) if measured is None else measured
    return ik.advance_tcp(chain, target, ratios, pitch_ref, measured, ranges, LIMITS)


class TestAdvanceTcp:  # teleop_node 가 부르는 한 주기 (리뷰 보완: 노드 밖에서 시험)
    def test_moves_the_target_and_keeps_the_pitch_reference(self):
        moved = advance(WORK, (0.5, 0.0, 0.0, 0.0))
        assert dict(moved.target) != WORK
        assert moved.limited == ()
        assert moved.pitch_ref == pytest.approx(ik.pitch(CHAIN, WORK))

    def test_zero_ratios_keep_target(self):
        moved = advance(WORK, ik.TCP_ZERO, pitch_ref=0.1)
        assert dict(moved.target) == WORK
        assert moved.pitch_ref is None

    def test_without_chain_does_not_move(self):
        moved = advance(WORK, (0.5, 0.0, 0.0, 0.0), chain=None, pitch_ref=0.1)
        assert dict(moved.target) == WORK
        assert moved.limited == ("tcp_unavailable",)
        assert moved.pitch_ref is None
        assert advance(WORK, ik.TCP_ZERO, chain=None).limited == ()

    def test_lagging_joint_slows_every_joint_and_keeps_direction(self):
        free = advance(WORK, (0.5, 0.0, 0.0, 0.0))
        steps = {j: free.target[j] - WORK[j] for j in ik.ARM_JOINTS}
        mover = max(steps, key=lambda j: abs(steps[j]))
        # 가장 많이 움직이는 관절의 서보가 늦어 앞섬 0.1 까지 걸음의 절반만 남았다
        lag = {
            **WORK,
            mover: WORK[mover] - math.copysign(0.1 - abs(steps[mover]) / 2, steps[mover]),
        }
        slowed = advance(WORK, (0.5, 0.0, 0.0, 0.0), measured=lag)
        for joint in ik.ARM_JOINTS:
            assert slowed.target[joint] - WORK[joint] == pytest.approx(steps[joint] / 2, abs=1e-9)
        assert mover in slowed.limited

    def test_range_end_stops_the_whole_motion(self):
        free = advance(WORK, (0.5, 0.0, 0.0, 0.0))
        steps = {j: free.target[j] - WORK[j] for j in ik.ARM_JOINTS}
        mover = max(steps, key=lambda j: abs(steps[j]))
        # 그 관절이 가려는 쪽 범위 끝에 이미 있다
        end = (WORK[mover], 1.7) if steps[mover] < 0 else (-1.7, WORK[mover])
        stopped = advance(WORK, (0.5, 0.0, 0.0, 0.0), ranges={**WIDE, mover: end})
        assert dict(stopped.target) == WORK
        assert stopped.limited == (mover,)

    def test_workspace_limit_reported_with_joint_limits(self):
        floor = position(WORK)[2] + ik.WORKSPACE_SLACK  # 하한에 붙어 있다
        limits = ik.TcpLimits(0.05, 0.3, 0.3, 0.1, floor, 0.1, DT)
        down = ik.advance_tcp(CHAIN, WORK, (0.0, 0.0, -0.5, 0.0), None, WORK, WIDE, limits)
        assert dict(down.target) == WORK
        assert down.limited == ("tcp_min_z",)


class TestCheckParams:
    def test_accepts_defaults(self):
        assert ik.check_params(ik.V_LINEAR, ik.V_PITCH, ik.MIN_Z, ik.MIN_RADIUS) == ""

    @pytest.mark.parametrize(
        "args",
        [
            (0.0, 0.3, 0.02, 0.1),
            (ik.V_LINEAR_ALLOWED + 0.01, 0.3, 0.02, 0.1),
            (math.nan, 0.3, 0.02, 0.1),
            (0.05, 0.0, 0.02, 0.1),
            (0.05, 0.5, 0.02, 0.1),
            (0.05, 0.3, math.nan, 0.1),
            (0.05, 0.3, 0.02, -0.1),
            (0.05, 0.3, 0.02, math.inf),
        ],
    )
    def test_rejects_bad_values(self, args):
        assert ik.check_params(*args)
