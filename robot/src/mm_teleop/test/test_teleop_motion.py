"""teleop_motion 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q robot/src/mm_teleop/test`."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import teleop_motion as tm  # noqa: E402

START = {"shoulder_pan": 0.0, "shoulder_lift": 0.1, "elbow_flex": 0.2, "wrist_flex": 0.3}
DT = 0.02
WIDE = {joint: (-1.5, 1.5) for joint in tm.ARM_JOINTS}
INF4 = [math.inf] * 4
NEG_INF4 = [-math.inf] * 4


def advance(target, ratios, measured=START, ranges=WIDE):
    return tm.advance(target, ratios, measured, ranges, DT, 0.3, 0.1)


class TestAdvance:
    def test_moves_by_ratio_times_speed_times_period(self):
        target, limited = advance(START, (1.0, -0.5, 0.0, 0.0))
        assert target["shoulder_pan"] == pytest.approx(0.006)
        assert target["shoulder_lift"] == pytest.approx(0.1 - 0.003)
        assert target["elbow_flex"] == START["elbow_flex"]
        assert limited == ()

    def test_zero_ratio_keeps_target(self):
        target, limited = advance(START, (0.0, 0.0, 0.0, 0.0))
        assert dict(target) == START
        assert limited == ()

    def test_stops_when_target_would_lead_too_far(self):
        ahead = {**START, "shoulder_pan": 0.1}  # 측정 0.0 보다 이미 0.1 앞섬
        target, limited = advance(ahead, (1.0, 0.0, 0.0, 0.0))
        assert target["shoulder_pan"] == 0.1
        assert limited == ("shoulder_pan",)

    def test_can_always_move_back_toward_measured(self):
        ahead = {**START, "shoulder_pan": 0.2}  # 막혀 있던 팔: 목표가 멀리 앞섬
        target, limited = advance(ahead, (-1.0, 0.0, 0.0, 0.0))
        assert target["shoulder_pan"] == pytest.approx(0.2 - 0.006)
        assert limited == ()

    @pytest.mark.parametrize("value", [None, math.nan])
    def test_does_not_move_a_joint_without_measurement(self, value):
        measured = {**START, "elbow_flex": value}
        if value is None:
            del measured["elbow_flex"]
        target, limited = advance(START, (0.0, 0.0, 1.0, 0.0), measured)
        assert target["elbow_flex"] == START["elbow_flex"]
        assert limited == ("elbow_flex",)

    def test_returns_a_frozen_copy(self):
        before = dict(START)
        target, _ = advance(before, (1.0, 0.0, 0.0, 0.0))
        assert before == START
        with pytest.raises(TypeError):
            target["shoulder_pan"] = 1.0

    def test_holding_a_ratio_reaches_v_max(self):
        target = START
        for _ in range(50):  # 1 s, 측정값이 목표를 그대로 따라온다고 둔다
            target, limited = advance(target, (1.0, 0.0, 0.0, 0.0), measured=target)
            assert limited == ()
        assert target["shoulder_pan"] == pytest.approx(0.3)


class TestRange:
    def test_stops_at_the_upper_end(self):
        ranges = {**WIDE, "shoulder_pan": (-1.5, 0.003)}
        target, limited = advance(START, (1.0, 0.0, 0.0, 0.0), ranges=ranges)
        assert target["shoulder_pan"] == 0.003
        assert limited == ("shoulder_pan",)

    def test_stops_at_the_lower_end(self):
        ranges = {**WIDE, "shoulder_pan": (-0.002, 1.5)}
        target, limited = advance(START, (-1.0, 0.0, 0.0, 0.0), ranges=ranges)
        assert target["shoulder_pan"] == -0.002
        assert limited == ("shoulder_pan",)

    def test_leaves_the_end_at_once_when_reversed(self):
        # 범위 끝에서 목표가 밖으로 앞서 나가지 않으므로 반대로 누르면 바로 움직인다
        ranges = {**WIDE, "shoulder_pan": (-1.5, 0.003)}
        at_end = {**START, "shoulder_pan": 0.003}
        target, limited = advance(at_end, (-1.0, 0.0, 0.0, 0.0), measured=at_end, ranges=ranges)
        assert target["shoulder_pan"] == pytest.approx(0.003 - 0.006)
        assert limited == ()

    def test_outside_the_range_is_not_pulled_in(self):
        ranges = {**WIDE, "shoulder_pan": (-0.3, 0.3)}
        outside = {**START, "shoulder_pan": 0.5}  # 범위 밖에서 시작한 관절
        target, limited = advance(outside, (1.0, 0.0, 0.0, 0.0), measured=outside, ranges=ranges)
        assert target["shoulder_pan"] == 0.5  # 더 밖으로는 못 간다
        assert limited == ("shoulder_pan",)
        target, limited = advance(outside, (-1.0, 0.0, 0.0, 0.0), measured=outside, ranges=ranges)
        assert target["shoulder_pan"] == pytest.approx(0.494)  # 안쪽으로는 간다
        assert limited == ()

    def test_joint_without_a_range_does_not_move(self):
        ranges = {j: r for j, r in WIDE.items() if j != "elbow_flex"}
        target, limited = advance(START, (0.0, 0.0, 1.0, 0.0), ranges=ranges)
        assert target["elbow_flex"] == START["elbow_flex"]
        assert limited == ("elbow_flex",)


URDF = """<robot name="t">
  <joint name="shoulder_pan" type="revolute"><limit lower="-1.9" upper="1.9"/></joint>
  <joint name="elbow_flex" type="revolute"/>
  <joint name="wrist_roll" type="revolute"><limit lower="-125" upper="125"/></joint>
  <joint name="wheel" type="continuous"><limit effort="1" velocity="1"/></joint>
</robot>"""


class TestUrdfLimits:
    def test_reads_limited_arm_joints_only(self):
        # elbow_flex 는 limit 이 없고, wrist_roll·wheel 은 관절 1~4 가 아니다
        assert tm.urdf_limits(URDF) == {"shoulder_pan": (-1.9, 1.9)}


class TestEffectiveRanges:
    def test_defaults_use_the_urdf_range(self):
        ranges, error = tm.effective_ranges(WIDE, NEG_INF4, INF4)
        assert error == ""
        assert ranges == WIDE

    def test_narrows_inside_the_urdf_range(self):
        joint_min = [-0.5, -math.inf, -math.inf, -math.inf]
        joint_max = [math.inf, 0.2, math.inf, math.inf]
        ranges, error = tm.effective_ranges(WIDE, joint_min, joint_max)
        assert error == ""
        assert ranges["shoulder_pan"] == (-0.5, 1.5)
        assert ranges["shoulder_lift"] == (-1.5, 0.2)

    def test_cannot_widen_beyond_the_urdf_range(self):
        ranges, _ = tm.effective_ranges(WIDE, [-3.0] * 4, [3.0] * 4)
        assert ranges == WIDE

    def test_rejects_a_joint_missing_from_the_urdf(self):
        urdf = {j: r for j, r in WIDE.items() if j != "elbow_flex"}
        ranges, error = tm.effective_ranges(urdf, NEG_INF4, INF4)
        assert error
        assert ranges == {}

    @pytest.mark.parametrize(
        "joint_min, joint_max",
        [
            ([1.0] + NEG_INF4[1:], [0.5] + INF4[1:]),  # 빈 범위
            (NEG_INF4[:3], INF4),  # 값 개수가 다름
            ([math.nan] + NEG_INF4[1:], INF4),
        ],
    )
    def test_rejects_bad_settings(self, joint_min, joint_max):
        ranges, error = tm.effective_ranges(WIDE, joint_min, joint_max)
        assert error
        assert ranges == {}


class TestRelease:
    def test_pulls_a_far_ahead_target_back_to_measured(self):
        ahead = {**START, "shoulder_pan": 0.1}  # 막힌 팔: 측정 0.0 보다 0.1 앞섬
        target = tm.release(ahead, START, ("shoulder_pan",))
        assert target["shoulder_pan"] == 0.0

    def test_keeps_a_small_lead(self):
        # 평소 따라가는 차이(중력 처짐 포함)는 그대로 둔다. 매번 당기면 팔이 조금씩 내려앉는다
        close = {**START, "shoulder_pan": tm.RELEASE_LEAD}
        assert tm.release(close, START, ("shoulder_pan",))["shoulder_pan"] == tm.RELEASE_LEAD

    def test_touches_only_released_joints(self):
        ahead = {**START, "shoulder_pan": 0.1, "elbow_flex": 0.35}
        target = tm.release(ahead, START, ("shoulder_pan",))
        assert target["elbow_flex"] == 0.35

    @pytest.mark.parametrize("value", [None, math.nan])
    def test_keeps_target_without_measurement(self, value):
        measured = {**START, "shoulder_pan": value}
        if value is None:
            del measured["shoulder_pan"]
        ahead = {**START, "shoulder_pan": 0.1}
        assert tm.release(ahead, measured, ("shoulder_pan",))["shoulder_pan"] == 0.1

    def test_returns_a_frozen_copy(self):
        ahead = {**START, "shoulder_pan": 0.1}
        target = tm.release(ahead, START, ("shoulder_pan",))
        assert ahead["shoulder_pan"] == 0.1
        with pytest.raises(TypeError):
            target["shoulder_pan"] = 1.0


class TestReleasedJoints:
    def test_finds_joints_whose_ratio_dropped_to_zero(self):
        released = tm.released_joints((1.0, -0.5, 0.0, 0.3), (0.0, 0.0, 0.0, 0.3))
        assert released == ("shoulder_pan", "shoulder_lift")

    def test_slowing_down_is_not_releasing(self):
        assert tm.released_joints((1.0, 0.0, 0.0, 0.0), (0.2, 0.0, 0.0, 0.0)) == ()

    def test_reversing_is_not_releasing(self):
        assert tm.released_joints((1.0, 0.0, 0.0, 0.0), (-1.0, 0.0, 0.0, 0.0)) == ()


def coordinated(target, step, measured=START, ranges=WIDE):
    return tm.advance_coordinated(target, step, measured, ranges, 0.1)


class TestAdvanceCoordinated:  # TCP 조작 (질문 15)
    def test_moves_every_joint_by_its_step(self):
        step = {"shoulder_pan": 0.004, "elbow_flex": -0.002}
        target, limited = coordinated(START, step)
        assert target["shoulder_pan"] == pytest.approx(0.004)
        assert target["elbow_flex"] == pytest.approx(0.2 - 0.002)
        assert target["shoulder_lift"] == START["shoulder_lift"]
        assert limited == ()

    def test_lead_limit_on_one_joint_scales_all_joints_equally(self):
        ahead = {**START, "shoulder_pan": 0.098}  # 앞섬 0.1 까지 0.002 남음
        target, limited = coordinated(ahead, {"shoulder_pan": 0.004, "elbow_flex": 0.004})
        assert target["shoulder_pan"] == pytest.approx(0.1)  # 절반만 간다
        assert target["elbow_flex"] == pytest.approx(0.2 + 0.002)  # 다른 관절도 절반
        assert limited == ("shoulder_pan",)

    def test_range_end_on_one_joint_stops_all_joints(self):
        at_end = {**START, "elbow_flex": 1.5}
        target, limited = coordinated(
            at_end, {"elbow_flex": 0.003, "shoulder_lift": -0.003}, measured=at_end
        )
        assert dict(target) == at_end  # 방향이 틀어지지 않게 모두 선다
        assert limited == ("elbow_flex",)

    def test_moving_away_from_the_range_end_is_free(self):
        at_end = {**START, "elbow_flex": 1.5}
        target, limited = coordinated(at_end, {"elbow_flex": -0.003}, measured=at_end)
        assert target["elbow_flex"] == pytest.approx(1.497)
        assert limited == ()

    def test_outside_range_can_only_move_back_in(self):
        outside = {**START, "elbow_flex": 1.6}  # 범위 1.5 밖 (시작할 때부터)
        out, _ = coordinated(outside, {"elbow_flex": 0.003}, measured=outside)
        back, _ = coordinated(outside, {"elbow_flex": -0.003}, measured=outside)
        assert out["elbow_flex"] == 1.6
        assert back["elbow_flex"] == pytest.approx(1.597)

    def test_can_always_move_back_toward_measured(self):
        ahead = {**START, "shoulder_pan": 0.2}  # 막혀 있던 팔
        target, limited = coordinated(ahead, {"shoulder_pan": -0.004, "elbow_flex": 0.004})
        assert target["shoulder_pan"] == pytest.approx(0.196)
        assert limited == ()

    @pytest.mark.parametrize("value", [None, math.nan])
    def test_missing_measurement_stops_all_joints(self, value):
        measured = {**START, "elbow_flex": value}
        if value is None:
            del measured["elbow_flex"]
        step = {"shoulder_pan": 0.004, "elbow_flex": 0.004}
        target, limited = coordinated(START, step, measured)
        assert dict(target) == START
        assert limited == ("elbow_flex",)

    def test_missing_measurement_of_a_still_joint_does_not_matter(self):
        measured = {k: v for k, v in START.items() if k != "wrist_flex"}
        target, limited = coordinated(START, {"shoulder_pan": 0.004}, measured)
        assert target["shoulder_pan"] == pytest.approx(0.004)
        assert limited == ()

    def test_non_finite_step_stops_all_joints(self):
        target, limited = coordinated(START, {"shoulder_pan": math.nan, "elbow_flex": 0.004})
        assert dict(target) == START
        assert limited == ("shoulder_pan",)

    def test_returns_a_frozen_copy(self):
        before = dict(START)
        target, _ = coordinated(before, {"shoulder_pan": 0.004})
        assert before == START
        with pytest.raises(TypeError):
            target["shoulder_pan"] = 1.0


class TestCheckParams:
    def test_accepts_defaults(self):
        assert tm.check_params(tm.V_MAX, tm.MAX_LEAD) == ""

    @pytest.mark.parametrize("v_max", [0.0, -0.1, tm.V_ALLOWED + 0.01, math.nan, math.inf])
    def test_rejects_bad_speed(self, v_max):
        assert tm.check_params(v_max, tm.MAX_LEAD)

    @pytest.mark.parametrize("max_lead", [0.0, -0.1, math.nan, math.inf])
    def test_rejects_bad_lead(self, max_lead):
        assert tm.check_params(tm.V_MAX, max_lead)
