"""demo_core 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q`."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "isaac"))

import demo_core as dc  # noqa: E402


def close(a, b, tol=1e-9):
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


class TestResample:
    def test_interpolates_on_grid_and_ends_exactly_at_goal(self):
        pts = [(0.0, [0.0, 0.0]), (1.0, [1.0, -2.0])]
        out = dc.resample(pts, 4.0)
        assert [t for t, _ in out] == [0.0, 0.25, 0.5, 0.75, 1.0]
        assert close(out[2][1], [0.5, -1.0])
        assert out[-1][1] == [1.0, -2.0]

    def test_last_point_kept_when_off_grid(self):
        out = dc.resample([(0.0, [0.0]), (0.1, [1.0])], 30.0)
        assert out[-1] == (0.1, [1.0])
        assert out[-2][0] < 0.1
        assert all(b > a for (a, _), (b, _) in zip(out, out[1:], strict=False))

    def test_multi_segment(self):
        pts = [(0.0, [0.0]), (1.0, [1.0]), (3.0, [0.0])]
        out = dict((round(t, 6), q[0]) for t, q in dc.resample(pts, 2.0))
        assert out[0.5] == pytest.approx(0.5)
        assert out[2.0] == pytest.approx(0.5)
        assert out[3.0] == 0.0

    def test_single_point_and_empty(self):
        assert dc.resample([(0.0, [1.0])], 30.0) == [(0.0, [1.0])]
        assert dc.resample([], 30.0) == []

    def test_rejects_bad_input(self):
        with pytest.raises(ValueError):
            dc.resample([(0.0, [0.0])], 0.0)
        with pytest.raises(ValueError):
            dc.resample([(0.0, [0.0]), (1.0, [1.0]), (0.5, [0.0])], 10.0)


def test_ramp_is_smooth_and_hits_both_ends():
    out = dc.ramp(1.0, -2.0, 1.0, 10.0)
    assert out[0] == (0.0, 1.0)
    assert out[-1][0] == pytest.approx(1.0)
    assert out[-1][1] == pytest.approx(-1.0)
    values = [v for _, v in out]
    assert all(b <= a for a, b in zip(values, values[1:], strict=False))  # 한 방향
    # 코사인: 처음과 끝이 느리다
    assert abs(values[1] - values[0]) < abs(values[6] - values[5])


def test_clamp_turn_stays_inside_limits():
    assert dc.clamp_turn(0.0, -3.0, (-2.0, 2.0), margin=0.0) == -2.0
    assert dc.clamp_turn(0.0, 1.0, (-2.0, 2.0)) == 1.0
    assert dc.clamp_turn(1.9, 1.0, (-2.0, 2.0), margin=0.1) == pytest.approx(0.0)


def test_standoff_point_backs_off_against_approach():
    assert close(dc.standoff_point((1.0, 0.0, 0.5), (1.0, 0.0, 0.0), 0.05), (0.95, 0.0, 0.5))


def test_world_to_base_rotates_and_translates():
    # 차체가 (1, 1) 에서 +y 를 본다 → 월드 (1, 2) 는 차체 앞 1 m
    local, vec = dc.world_to_base((1.0, 1.0, 0.0, math.pi / 2), (1.0, 2.0, 0.3), (0.0, 1.0, 0.0))
    assert close(local, (1.0, 0.0, 0.3), 1e-12)
    assert close(vec, (1.0, 0.0, 0.0), 1e-12)


def test_tilt():
    assert close(dc.tilt((1.0, 0.0, 0.0), 0.0, 0.0), (1.0, 0.0, 0.0))
    v = dc.tilt((1.0, 0.0, 0.0), math.pi / 2, 0.0)
    assert close(v, (0.0, 1.0, 0.0), 1e-12)
    v = dc.tilt((1.0, 0.0, 0.0), 0.0, math.radians(30))
    assert v[2] == pytest.approx(0.5)
    assert math.hypot(*v) == pytest.approx(1.0)


class TestSample:
    def test_zero_ranges_give_defaults(self):
        s = dc.sample(3, dc.Ranges(), 5, 0.3, 2.0)
        assert s.start_offsets == [0.0] * 5
        assert s.target_offset == (0.0, 0.0, 0.0)
        assert (s.approach_yaw, s.speed_scale, s.dwell) == (0.0, 0.3, 2.0)

    def test_same_seed_same_values_and_within_range(self):
        r = dc.Ranges(start_joint=0.2, target_xyz=(0.01, 0.02, 0.0), speed=0.1, dwell=0.5)
        a, b = dc.sample(7, r, 5, 0.3, 2.0), dc.sample(7, r, 5, 0.3, 2.0)
        assert a == b
        assert a != dc.sample(8, r, 5, 0.3, 2.0)
        assert all(abs(v) <= 0.2 for v in a.start_offsets)
        assert abs(a.target_offset[1]) <= 0.02 and a.target_offset[2] == 0.0
        assert 0.2 <= a.speed_scale <= 0.4

    def test_speed_and_dwell_clamped(self):
        s = dc.sample(1, dc.Ranges(speed=5.0, dwell=10.0), 5, 0.3, 0.0)
        assert 0.05 <= s.speed_scale <= 1.0
        assert s.dwell >= 0.0

    def test_to_dict_is_json_friendly(self):
        d = dc.sample(1, dc.Ranges(start_joint=0.1), 5, 0.3, 2.0).to_dict()
        assert d["seed"] == 1 and len(d["start_offsets"]) == 5
        assert isinstance(d["target_offset"], list)


def test_clamp_pose():
    assert dc.clamp_pose([3.0, -3.0], [(-1.0, 1.0), (-1.0, 1.0)], margin=0.1) == [0.9, -0.9]


def test_wrap():
    assert dc.wrap(3 * math.pi / 2) == pytest.approx(-math.pi / 2)
    assert dc.wrap(-3 * math.pi / 2) == pytest.approx(math.pi / 2)


def run_drive(pose, goal, steps=4000, dt=0.02):
    """차동 구동 운동학으로 drive_cmd 를 돌린다. (끝 자세, 끝남, 후진했는지)"""
    x, y, yaw = pose
    backward = False
    for _ in range(steps):
        v, w, done = dc.drive_cmd((x, y, yaw), goal)
        if done:
            return (x, y, yaw), True, backward
        backward = backward or v < 0
        x += v * math.cos(yaw) * dt
        y += v * math.sin(yaw) * dt
        yaw += w * dt
    return (x, y, yaw), False, backward


@pytest.mark.parametrize(
    "pose,goal,expect_backward",
    [
        ((-0.135, 0.0, 0.0), (0.0, 0.0, 0.0), False),  # 11/03 VM: 13.5 cm 뒤로 밀림
        ((0.02, 0.0, 0.0), (0.0, 0.0, 0.0), True),  # 앞으로 나가 있으면 후진
        ((0.0, 0.03, 0.1), (0.01, -0.02, -0.05), None),  # 옆 오프셋 + 방향
        ((0.0, 0.0, 0.0), (0.0, 0.0, 0.2), False),  # 방향만
        ((0.00647, 0.0, -0.00517), (0.00942, 0.0, -0.01027), False),  # 11/03 VM 에서 안 끝난 경우
    ],
)
def test_drive_cmd_converges(pose, goal, expect_backward):
    (x, y, yaw), done, backward = run_drive(pose, goal)
    assert done
    assert math.hypot(goal[0] - x, goal[1] - y) <= 0.005
    assert abs(dc.wrap(goal[2] - yaw)) <= 0.01
    if expect_backward is not None:
        assert backward == expect_backward


def test_drive_cmd_respects_speed_limits():
    v, w, done = dc.drive_cmd((-1.0, 0.0, 0.0), (0.0, 0.0, 0.0), max_lin=0.05)
    assert not done and 0 < v <= 0.05 and w == 0.0
    v, w, _ = dc.drive_cmd((0.0, 0.0, 0.0), (0.0, 0.0, 3.0), max_ang=0.3)
    assert v == 0.0 and w == pytest.approx(0.3)


def test_sample_stop_offset():
    s = dc.sample(5, dc.Ranges(stop_xy=(0.02, 0.0), stop_yaw=0.05), 5, 0.3, 2.0)
    assert abs(s.stop_offset[0]) <= 0.02 and s.stop_offset[1] == 0.0
    assert abs(s.stop_offset[2]) <= 0.05
    assert dc.sample(5, dc.Ranges(), 5, 0.3, 2.0).stop_offset == (0.0, 0.0, 0.0)


def test_drive_cmd_small_errors_use_minimum_speed():
    # 11/03 VM: 방향 오차 0.005 rad 에 0.01 rad/s 를 보내 차체가 마찰로 안 움직였다
    v, w, done = dc.drive_cmd((0.0, 0.0, 0.0), (0.0, 0.0, -0.011))
    assert not done and v == 0.0 and w == pytest.approx(-0.05)
    v, w, done = dc.drive_cmd((0.0, 0.0, 0.0), (0.006, 0.0, 0.0))
    assert not done and v == pytest.approx(0.01)


def test_light_orientation_yaw_then_own_pitch():
    q0 = (0.0, 0.0, 0.0, 1.0)
    assert dc.light_orientation(q0, 0.0, 0.0) == pytest.approx(q0)
    # 월드 z 둘레 90°
    assert dc.light_orientation(q0, math.pi / 2, 0.0) == pytest.approx(
        (0.0, 0.0, math.sin(math.pi / 4), math.cos(math.pi / 4))
    )
    q = dc.light_orientation(q0, 0.3, -0.2)
    assert sum(v * v for v in q) == pytest.approx(1.0)


def test_sample_light_and_offset_position():
    r = dc.Ranges(light_yaw=0.5, light_pitch=0.1, target_xyz=(0.01, 0.0, 0.0))
    s = dc.sample(7, r, 5, 0.3, 2.0)
    assert abs(s.light[0]) <= 0.5 and abs(s.light[1]) <= 0.1
    assert s == dc.sample(7, r, 5, 0.3, 2.0)  # 같은 seed = 같은 값
    assert dc.offset_position((1.0, 2.0, 3.0), s.target_offset)[1:] == (2.0, 3.0)
    assert "light" in s.to_dict()


# ---- 풀린 볼트 조이기 ----
def rotate(q, v):
    """쿼터니언 (x, y, z, w) 로 벡터 v 를 돌린다."""
    x, y, z, _ = dc.qmul(dc.qmul(q, (*v, 0.0)), (-q[0], -q[1], -q[2], q[3]))
    return (x, y, z)


def test_quat_from_axes_matches_known_rotations():
    assert dc.quat_from_axes((1, 0, 0), (0, 1, 0), (0, 0, 1)) == pytest.approx((0, 0, 0, 1))
    # y 축 둘레 +90°: x → -z, z → x (station_2 볼트 링크의 기본 자세)
    q = dc.quat_from_axes((0, 0, -1), (0, 1, 0), (1, 0, 0))
    h = math.sqrt(0.5)
    assert q == pytest.approx((0, h, 0, h)) or q == pytest.approx((0, -h, 0, -h))
    # 대각합이 음수인 경우 (z 축 둘레 180°)
    q = dc.quat_from_axes((-1, 0, 0), (0, -1, 0), (0, 0, 1))
    assert rotate(q, (1, 0, 0)) == pytest.approx((-1, 0, 0), abs=1e-12)


def test_screw_orientation_points_x_along_approach_and_y_along_the_wing():
    q = dc.screw_orientation(
        (0.0, 0.0, -1.0), (0.6, 0.8, 0.3)
    )  # 날개가 조금 기울어도 수평으로 투영
    assert rotate(q, (1, 0, 0)) == pytest.approx((0, 0, -1), abs=1e-12)
    assert rotate(q, (0, 1, 0)) == pytest.approx((0.6, 0.8, 0), abs=1e-12)
    assert rotate(q, (0, 0, 1)) == pytest.approx((0.8, -0.6, 0), abs=1e-12)  # 오른손 좌표


def test_screw_progress_is_clamped_and_signed():
    turn = -4 * math.pi  # 조이기 = wrist_roll 감소
    assert dc.screw_progress(0.0, turn) == 0.0
    assert dc.screw_progress(-2 * math.pi, turn) == pytest.approx(0.5)
    assert dc.screw_progress(-5 * math.pi, turn) == 1.0
    assert dc.screw_progress(+0.3, turn) == 0.0  # 거꾸로 돈 만큼은 풀지 않는다
    assert dc.screw_progress(0.0, 0.0) == 1.0


def test_screw_path_turns_the_spindle_and_lowers_the_arm_together():
    q0, q1 = [0.1, -0.2, 0.3, 0.4, 6.0], [0.1, -0.1, 0.25, 0.45, 0.0]
    turn = -12.0
    path = dc.screw_path(q0, q1, turn, 8.0, 30.0)
    assert path[0] == (0.0, pytest.approx(q0))
    t_end, q_end = path[-1]
    assert t_end == pytest.approx(8.0)
    assert q_end[:4] == pytest.approx(q1[:4])
    assert q_end[4] == pytest.approx(6.0 + turn)
    rolls = [q[4] for _, q in path]
    assert all(b <= a for a, b in zip(rolls, rolls[1:], strict=False))  # 한 방향으로만
    for _, q in path:  # 팔은 주축이 돈 비율만큼만 움직인다
        f = (q[4] - 6.0) / turn
        assert q[1] == pytest.approx(-0.2 + 0.1 * f)


def test_base_to_world_undoes_world_to_base():
    base = (1.0, -0.5, 0.0, 0.7)
    _, v_base = dc.world_to_base(base, (0.0, 0.0, 0.0), (0.3, -0.4, 0.5))
    assert dc.base_to_world(base, v_base) == pytest.approx((0.3, -0.4, 0.5))
