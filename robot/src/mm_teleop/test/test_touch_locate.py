"""touch_locate 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q robot/src/mm_teleop/test`."""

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
WORK = {"shoulder_pan": 0.2, "shoulder_lift": -0.8, "elbow_flex": 1.0, "wrist_flex": 0.0}
WIDE = {joint: (-1.7, 1.7) for joint in ik.ARM_JOINTS}
# 640×480 핀홀 카메라 (D405 색 영상 크기. 초점 거리는 대략값)
K = (400.0, 0.0, 320.0, 0.0, 400.0, 240.0, 0.0, 0.0, 1.0)
W, H = 640, 480


def plane(z, width=W, height=H):
    return np.full((height, width), z, dtype=float)


def reach(point, q=WORK, ranges=WIDE, chain=CHAIN, min_z=0.02, min_radius=0.10, keepout=()):
    return tl.check_reach(chain, q, point, ranges, min_z, min_radius, tp.POINT_STANDOFF, keepout)


def below(radius, angle, z):
    """베이스 회전축에서 radius [m], 방위 angle [rad], 높이 z [m] 인 점."""
    ox, oy = CHAIN.pan_origin
    return np.array([ox + radius * math.cos(angle), oy + radius * math.sin(angle), z])


# 작업대 위 볼트 머리 대신. 수직 접근(질문 25)으로 3 cm 위에 갈 수 있다
POINT = below(0.18, 0.2, 0.0)


class TestDepthImage:
    def test_reads_16u_millimetres_with_row_padding(self):
        rows = np.array([[1000, 0, 250], [65535, 70, 1]], dtype="<u2")
        data = b"".join(row.tobytes() + b"\x00\x00" for row in rows)  # 줄마다 2바이트 채움
        depth = tl.depth_image("16UC1", 3, 2, 8, data, False)
        assert depth[0, 0] == pytest.approx(1.0)
        assert math.isnan(depth[0, 1])  # 0 = 깊이 없음
        assert depth[1, 1] == pytest.approx(0.07)
        assert depth.shape == (2, 3)

    def test_reads_big_endian(self):
        data = np.array([[300]], dtype=">u2").tobytes()
        assert tl.depth_image("16UC1", 1, 1, 2, data, True)[0, 0] == pytest.approx(0.3)

    def test_reads_32f_metres(self):
        data = np.array([[0.25, math.nan, -1.0]], dtype="<f4").tobytes()
        depth = tl.depth_image("32FC1", 3, 1, 12, data, False)
        assert depth[0, 0] == pytest.approx(0.25)
        assert np.isnan(depth[0, 1:]).all()

    def test_accepts_array_buffers(self):  # rclpy 는 uint8[] 를 array.array('B') 로 준다
        import array

        data = array.array("B", np.array([[500]], dtype="<u2").tobytes())
        assert tl.depth_image("16UC1", 1, 1, 2, data, False)[0, 0] == pytest.approx(0.5)

    @pytest.mark.parametrize(
        "encoding, width, height, step, size",
        [("rgb8", 1, 1, 3, 3), ("16UC1", 2, 1, 2, 4), ("16UC1", 2, 2, 4, 6), ("16UC1", 1, 1, 3, 3)],
    )
    def test_rejects_unknown_or_short_images(self, encoding, width, height, step, size):
        assert tl.depth_image(encoding, width, height, step, bytes(size), False) is None


class TestSampleDepth:
    def test_flat_surface(self):
        sample = tl.sample_depth(plane(0.2), 100, 100)
        assert sample == tl.DepthSample(0.2, 1.0, 0.0)
        assert tl.depth_problem(sample) == ""

    def test_counts_missing_pixels(self):
        depth = plane(0.2)
        depth[97:100, 97:104] = np.nan  # 7×7 중 위 3줄 없음
        sample = tl.sample_depth(depth, 100, 100)
        assert sample.valid_fraction == pytest.approx(28 / 49)
        assert sample.depth == pytest.approx(0.2)

    def test_pixels_outside_the_image_count_as_missing(self):
        sample = tl.sample_depth(plane(0.2), 0, 0)  # 모서리: 4×4 만 영상 안
        assert sample.valid_fraction == pytest.approx(16 / 49)
        assert tl.depth_problem(sample) == tl.NO_DEPTH

    def test_rounds_to_the_nearest_pixel(self):
        depth = plane(math.nan)
        depth[10, 20] = 0.3
        assert tl.sample_depth(depth, 20.4, 9.6, window=1).depth == pytest.approx(0.3)

    @pytest.mark.parametrize("u, v", [(-1, 10), (10, H), (W, 10), (math.nan, 10)])
    def test_outside_the_image(self, u, v):
        assert tl.sample_depth(plane(0.2), u, v) is None

    def test_edge_is_not_flat(self):  # 질문 21: 퍼짐 1 cm 초과는 거부
        depth = plane(0.20)
        depth[:, 100:] = 0.23  # 모서리가 (100, 100) 을 지난다
        sample = tl.sample_depth(depth, 100, 100)
        assert sample.spread == pytest.approx(0.03)
        assert tl.depth_problem(sample) == tl.NOT_FLAT

    def test_a_few_stray_pixels_are_ignored(self):
        depth = plane(0.20)
        depth[100, 100] = 0.40
        depth[101, 101] = 0.05
        assert tl.depth_problem(tl.sample_depth(depth, 100, 100)) == ""

    @pytest.mark.parametrize("z, problem", [(0.069, tl.TOO_NEAR), (0.501, tl.TOO_FAR)])
    def test_distance_range(self, z, problem):
        assert tl.depth_problem(tl.sample_depth(plane(z), 100, 100)) == problem


class TestProjection:
    def test_centre_pixel_is_on_the_optical_axis(self):
        assert tl.deproject(320, 240, 0.2, K) == pytest.approx((0.0, 0.0, 0.2))

    def test_round_trip(self):
        p = tl.deproject(500, 100, 0.3, K)
        assert p[0] > 0 and p[1] < 0  # 오른쪽 위
        assert tl.project(p, K) == pytest.approx((500, 100))

    def test_pixel_point(self):
        reason, p, z = tl.pixel_point(plane(0.25), K, 420, 240)
        assert reason == ""
        assert z == pytest.approx(0.25)
        assert p == pytest.approx((0.0625, 0.0, 0.25))

    def test_pixel_point_reasons(self):
        assert tl.pixel_point(plane(0.25), K, -5, 0)[0] == tl.OUT_OF_IMAGE
        reason, p, _ = tl.pixel_point(plane(math.nan), K, 100, 100)
        assert (reason, p) == (tl.NO_DEPTH, None)


class TestMatrix:
    def test_identity(self):
        assert tl.matrix((0.1, 0.2, 0.3), (0, 0, 0, 1)) == pytest.approx(
            np.array([[1, 0, 0, 0.1], [0, 1, 0, 0.2], [0, 0, 1, 0.3], [0, 0, 0, 1]])
        )

    def test_quarter_turn_about_z_and_unnormalised_quaternion(self):
        s = math.sin(math.pi / 4)
        m = tl.matrix((1.0, 0.0, 0.0), (0, 0, 2 * s, 2 * s))
        assert tl.transform(m, (1.0, 0.0, 0.0)) == pytest.approx((1.0, 1.0, 0.0))


def history(samples, joint="elbow_flex"):
    """(시각, joint 값) → (시각, 관절 4개 값). 나머지 관절은 WORK 그대로."""
    return [(t, {**WORK, joint: value}) for t, value in samples]


class TestJointMotion:
    def test_still_arm(self):
        hist = history([(t / 50, 1.0 + 0.0015 * (t % 2)) for t in range(60)])  # 한 눈금 떨림
        motion = tl.joint_motion(hist, 0.1, 1.18)
        assert motion == pytest.approx(0.0015)
        assert motion <= tl.MAX_MOTION

    def test_moving_arm(self):
        hist = history([(t / 50, 1.0 + 0.05 * t / 50) for t in range(60)])  # 0.05 rad/s
        assert tl.joint_motion(hist, 0.6, 1.18) > tl.MAX_MOTION

    def test_includes_the_sample_just_before_the_window(self):
        hist = history([(0.0, 1.0), (0.5, 1.2), (1.0, 1.2)])
        assert tl.joint_motion(hist, 0.4, 1.0) == pytest.approx(0.2)

    def test_needs_measurements_from_before_the_window(self):
        assert tl.joint_motion(history([(0.5, 1.0), (1.0, 1.0)]), 0.4, 1.0) is None

    def test_needs_recent_measurements(self):
        # 마지막 값이 now - MAX_STATE_GAP 보다 오래되면 끊긴 것
        last = 1.0 - tl.MAX_STATE_GAP - 0.01
        assert tl.joint_motion(history([(0.0, 1.0), (last, 1.0)]), 0.0, 1.0) is None

    def test_tolerates_a_busy_pi(self):
        # Pi 가 바빠 마지막 관절값이 0.3 s 늦어도 팔이 서 있으면 받아들인다 (11/16 실물, -185)
        hist = history([(t / 50, 1.0) for t in range(36)])  # 0 ~ 0.7 s
        assert tl.joint_motion(hist, 0.5, 1.0) == pytest.approx(0.0)

    def test_missing_joint(self):
        hist = [(0.0, dict(WORK)), (1.0, {"elbow_flex": 1.0})]
        assert tl.joint_motion(hist, 0.5, 1.0) is None
        assert tl.joint_motion([], 0.5, 1.0) is None


class TestCheckReach:
    def test_reachable_point(self):
        result = reach(POINT)
        assert (result.reachable, result.reason) == (True, "")
        assert result.goal == pytest.approx(POINT + np.array([0.0, 0.0, tp.POINT_STANDOFF]))

    def test_solution_matches_the_goal_with_the_tool_down(self):  # 질문 25
        goal = tp.goal_position(POINT, tp.POINT_STANDOFF)
        q, converged = tl.solve_pose(CHAIN, WORK, goal, tp.APPROACH_PITCH, WIDE)
        assert converged
        assert np.linalg.norm(ik.tcp_pose(CHAIN, q)[:3, 3] - goal) <= tl.REACH_POSITION_TOLERANCE
        assert abs(ik.pitch(CHAIN, q) - tp.APPROACH_PITCH) <= tl.REACH_PITCH_TOLERANCE
        assert all(WIDE[j][0] <= q[j] <= WIDE[j][1] for j in ik.ARM_JOINTS)

    def test_too_high_for_a_vertical_approach(self):  # 질문 25: 수직이면 받침 위 약 7 cm 까지
        assert not reach(below(0.18, 0.2, 0.12)).reachable

    def test_goal_below_the_floor(self):
        assert reach((0.3, 0.0, -0.05)).reason == tl.TCP_MIN_Z

    def test_goal_inside_a_keepout_box(self):  # 질문 24
        goal = reach(POINT).goal
        box = ik.Box(tuple(goal - 0.01), tuple(goal + 0.01))
        result = reach(POINT, keepout=(box,))
        assert (result.reachable, result.reason) == (False, tl.TCP_KEEPOUT)
        aside = ik.Box(tuple(goal + 0.02), tuple(goal + 0.04))
        assert reach(POINT, keepout=(aside,)).reachable

    def test_goal_too_close_to_the_base_axis(self):
        ox, oy = CHAIN.pan_origin
        assert reach((ox + 0.05, oy, 0.0)).reason == tl.TCP_MIN_RADIUS
        assert reach((ox, oy, 0.0)).reason == tl.TCP_MIN_RADIUS

    def test_too_far(self):
        result = reach((0.8, 0.0, 0.0))
        assert (result.reachable, result.reason) == (False, tl.OUT_OF_REACH)

    def test_joint_range(self):
        ranges = {**WIDE, "shoulder_pan": (0.2, 0.2)}  # 베이스가 돌 수 없다
        result = reach(below(0.18, 0.6, 0.0), ranges=ranges)
        assert (result.reachable, result.reason) == (False, tl.JOINT_RANGE)

    def test_joint_at_its_limit_with_a_far_goal_is_out_of_reach(self):  # 리뷰 보완
        ranges = {**WIDE, "shoulder_pan": (WORK["shoulder_pan"], 1.7)}  # 베이스가 범위 끝에서 시작
        result = reach((0.8, 0.0, 0.0), ranges=ranges)
        assert (result.reachable, result.reason) == (False, tl.OUT_OF_REACH)

    def test_without_chain(self):
        assert reach(POINT, chain=None).reason == tl.NO_CHAIN
        assert reach(POINT, ranges=None).reason == tl.NO_CHAIN


class TestAim:
    # TCP 가 카메라 앞 아래쪽 12 cm 에 있고 공구 축이 광축에서 20° 위로 기운 경우 (손목 카메라 배치)
    ORIGIN = np.array((0.0, 0.045, 0.12))
    DIRECTION = np.array((0.0, -math.sin(math.radians(20)), math.cos(math.radians(20))))

    def test_hits_a_flat_surface(self):
        aimed = tl.aim(self.ORIGIN, self.DIRECTION, K, plane(0.20))
        assert aimed.hit is not None
        u, v, s = aimed.hit
        expected = (0.20 - 0.12) / self.DIRECTION[2]
        assert expected <= s < expected + tl.AIM_STEP
        assert (u, v) == pytest.approx(tl.project(self.ORIGIN + s * self.DIRECTION, K))

    def test_axis_starts_at_the_tcp_and_rises_in_the_image(self):
        aimed = tl.aim(self.ORIGIN, self.DIRECTION, K, plane(math.nan))
        assert aimed.hit is None
        assert aimed.axis[0] == pytest.approx(tl.project(self.ORIGIN, K))
        assert aimed.axis[-1][1] < aimed.axis[0][1]  # 멀어질수록 영상 위쪽

    def test_skips_points_outside_the_image(self):
        origin = np.array((0.0, 0.2, 0.12))  # 처음 점들은 영상 아래로 벗어난다
        aimed = tl.aim(origin, self.DIRECTION, K, plane(math.nan))
        assert all(0 <= v < H for _, v in aimed.axis)
        assert 0 < len(aimed.axis) < round(tl.AIM_MAX / tl.AIM_STEP) + 1

    def test_min_distance_ignores_the_tool_itself(self):
        near = plane(0.10)  # TCP 보다 앞에 무엇이 비친다 (공구 자신)
        assert tl.aim(self.ORIGIN, self.DIRECTION, K, near).hit[2] == 0.0
        assert tl.aim(self.ORIGIN, self.DIRECTION, K, near, 0.05).hit[2] == pytest.approx(0.05)


class TestReachKeep:
    """point_approach:=keep (11/11 방식): 지금 기울기로 점 앞.

    수직으로는 못 가는 높은 점에도 닿는다."""

    def test_high_point_in_front_is_reachable_only_with_keep(self):
        # WORK 자세의 공구 끝 바로 앞 높은 점 (공구 거의 수평, 높이 약 0.16 m)
        pose = ik.tcp_pose(CHAIN, WORK)
        point = pose[:3, 3] + 0.03 * pose[:3, 2] + np.array([0.0, 0.02, 0.0])
        vertical = reach(point)
        keep = tl.check_reach(CHAIN, WORK, point, WIDE, 0.02, 0.10, tp.POINT_STANDOFF, (), tp.KEEP)
        assert not vertical.reachable
        assert keep.reachable and keep.reason == ""

    def test_keep_on_the_base_axis(self):
        ox, oy = CHAIN.pan_origin
        r = tl.check_reach(
            CHAIN, WORK, (ox, oy, 0.1), WIDE, 0.02, 0.10, tp.POINT_STANDOFF, (), tp.KEEP
        )
        assert not r.reachable and r.reason == tl.TCP_MIN_RADIUS and r.goal is None


class TestReachAbove:
    """point_approach:=above: 지금 기울기로 점 바로 위에 갈 수 있으면 갈 수 있음. 수직까지 숙일 수
    있는지는 vertical 로 따로 알린다."""

    def test_low_point_reachable_and_can_turn_down(self):
        ox, oy = CHAIN.pan_origin
        point = np.array([ox + 0.18, oy, 0.0])
        r = tl.check_reach(CHAIN, WORK, point, WIDE, 0.02, 0.10, tp.POINT_STANDOFF, (), tp.ABOVE)
        assert r.reachable and r.vertical is True
        assert r.goal == pytest.approx(point + tp.POINT_STANDOFF * np.array([0.0, 0.0, 1.0]))

    def test_other_approaches_leave_vertical_empty(self):
        ox, oy = CHAIN.pan_origin
        point = np.array([ox + 0.18, oy, 0.0])
        for approach in (tp.VERTICAL, tp.KEEP):
            r = tl.check_reach(
                CHAIN, WORK, point, WIDE, 0.02, 0.10, tp.POINT_STANDOFF, (), approach
            )
            assert r.vertical is None

    def test_forward_moves_the_goal(self):
        ox, oy = CHAIN.pan_origin
        point = np.array([ox + 0.18, oy, 0.0])
        r = tl.check_reach(
            CHAIN, WORK, point, WIDE, 0.02, 0.10, tp.POINT_STANDOFF, (), tp.ABOVE, 0.005
        )
        assert r.reachable
        assert r.goal == pytest.approx([ox + 0.185, oy, tp.POINT_STANDOFF])
