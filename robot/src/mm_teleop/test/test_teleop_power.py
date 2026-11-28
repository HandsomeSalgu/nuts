"""teleop_power 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q robot/src/mm_teleop/test`."""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import teleop_power as tpw  # noqa: E402

ARM = "So101Arm"
BOTH = tpw.CONTROLLERS
ALL_INACTIVE = {name: tpw.INACTIVE for name in BOTH}
ALL_ACTIVE = {name: tpw.ACTIVE for name in BOTH}


class TestPlan:
    def test_first_session_turns_on_hardware_then_both_controllers(self):
        step = tpw.plan(ARM, {ARM: tpw.INACTIVE}, BOTH, ALL_INACTIVE)
        assert step == tpw.PowerPlan(True, BOTH)
        assert not step.nothing_to_do

    def test_second_session_touches_nothing(self):
        step = tpw.plan(ARM, {ARM: tpw.ACTIVE, f"{ARM}Placeholders": tpw.ACTIVE}, BOTH, ALL_ACTIVE)
        assert step == tpw.PowerPlan(False, ())
        assert step.nothing_to_do

    def test_hardware_on_but_controller_left_off_only_turns_on_that_controller(self):
        # 지난번에 부품은 켜졌지만 제어기 켜기가 실패한 경우
        states = {"arm_controller": tpw.ACTIVE, "wrench_controller": tpw.INACTIVE}
        step = tpw.plan(ARM, {ARM: tpw.ACTIVE}, BOTH, states)
        assert step == tpw.PowerPlan(False, ("wrench_controller",))

    def test_missing_component_is_an_error(self):
        step = tpw.plan(ARM, {f"{ARM}Placeholders": tpw.ACTIVE}, BOTH, ALL_INACTIVE)
        assert step.error and ARM in step.error
        assert not step.activate_hardware and step.controllers == ()
        assert not step.nothing_to_do

    def test_component_after_driver_error_is_not_turned_on(self):
        for state in ("unconfigured", "finalized"):
            step = tpw.plan(ARM, {ARM: state}, BOTH, ALL_INACTIVE)
            assert step.error and state in step.error
            assert not step.activate_hardware

    def test_missing_or_unconfigured_controller_turns_nothing_on(self):
        step = tpw.plan(ARM, {ARM: tpw.INACTIVE}, BOTH, {"arm_controller": tpw.INACTIVE})
        assert step.error and "wrench_controller" in step.error
        assert not step.activate_hardware
        states = {**ALL_INACTIVE, "arm_controller": "unconfigured"}
        step = tpw.plan(ARM, {ARM: tpw.INACTIVE}, BOTH, states)
        assert step.error and "arm_controller" in step.error
        assert not step.activate_hardware


class TestCheckParams:
    def test_off_by_default(self):
        assert tpw.check_params("", tpw.CONTROLLERS) == ""

    def test_component_needs_controllers(self):
        assert tpw.check_params(ARM, ()) != ""

    def test_rejects_empty_controller_name(self):
        assert tpw.check_params(ARM, ("arm_controller", "")) != ""

    def test_real_setup_ok(self):
        assert tpw.check_params(ARM, BOTH) == ""


class TestFreshSince:
    JOINTS = ("a", "b")

    def test_all_joints_after_power_on(self):
        assert tpw.fresh_since({"a": (0.1, 2.0), "b": (0.2, 2.1)}, self.JOINTS, 1.0)

    def test_sample_from_before_power_on_is_not_enough(self):
        assert not tpw.fresh_since({"a": (0.1, 2.0), "b": (0.2, 1.0)}, self.JOINTS, 1.0)

    def test_missing_joint(self):
        assert not tpw.fresh_since({"a": (0.1, 2.0)}, self.JOINTS, 1.0)

    def test_nan_position(self):
        assert not tpw.fresh_since({"a": (math.nan, 2.0), "b": (0.2, 2.0)}, self.JOINTS, 1.0)


def test_power_timeout_below_client_timeout():
    # 화면(rosbridge.ts CALL_TIMEOUT_MS 5000)·키보드(CALL_TIMEOUT 5 s)가 거부 사유를 받을 수 있게
    assert 0.0 < tpw.POWER_TIMEOUT < 5.0


class TestRejoin:
    """오류 난 팔 다시 붙이기 (11/17 임시 조치)."""

    B = tpw.BROADCASTER

    def test_dropped_arm_is_configured_and_broadcaster_turned_back_on(self):
        # 허브가 끊김: 부품 unconfigured, controller_manager 가 broadcaster 까지 끔
        step = tpw.rejoin(ARM, {ARM: tpw.UNCONFIGURED}, {self.B: tpw.INACTIVE}, False)
        assert step == tpw.RejoinPlan(configure=True, activate=(self.B,))

    def test_session_is_ended_when_arm_dropped(self):
        step = tpw.rejoin(ARM, {ARM: tpw.UNCONFIGURED}, {self.B: tpw.INACTIVE}, True)
        assert step.end_session and step.configure

    def test_broadcaster_still_on_is_restarted_to_pick_up_the_arm(self):
        # Pi 가 서보 전원보다 먼저 켜짐: broadcaster 가 팔 없이 켜졌다 (모든 인터페이스 설정)
        step = tpw.rejoin(ARM, {ARM: tpw.UNCONFIGURED}, {self.B: tpw.ACTIVE}, False)
        assert step == tpw.RejoinPlan(configure=True, restart=(self.B,), activate=(self.B,))

    def test_arm_configured_but_broadcaster_off_only_turns_on_broadcaster(self):
        # 지난번에 부품은 다시 설정했지만 broadcaster 켜기가 실패한 경우
        step = tpw.rejoin(ARM, {ARM: tpw.INACTIVE}, {self.B: tpw.INACTIVE}, False)
        assert step == tpw.RejoinPlan(activate=(self.B,))

    def test_arm_configured_but_broadcaster_without_it_is_restarted(self):
        # 다시 설정한 뒤 teleop_node 가 다시 떴거나, 사람이 부품만 다시 설정한 경우
        step = tpw.rejoin(ARM, {ARM: tpw.INACTIVE}, {self.B: tpw.ACTIVE}, False)
        assert step == tpw.RejoinPlan(restart=(self.B,), activate=(self.B,))

    def test_session_kept_while_arm_active(self):
        step = tpw.rejoin(ARM, {ARM: tpw.ACTIVE}, {self.B: tpw.ACTIVE}, True)
        assert not step.end_session and not step.configure and not step.error

    def test_session_ended_when_arm_inactive(self):
        step = tpw.rejoin(ARM, {ARM: tpw.INACTIVE}, {self.B: tpw.ACTIVE}, True)
        assert step.end_session and not step.configure

    def test_finalized_needs_relaunch(self):
        step = tpw.rejoin(ARM, {ARM: "finalized"}, {self.B: tpw.INACTIVE}, True)
        assert step.end_session and not step.configure and not step.activate
        assert "finalized" in step.error

    def test_missing_component(self):
        step = tpw.rejoin(ARM, {}, {self.B: tpw.INACTIVE}, False)
        assert not step.configure and "없음" in step.error

    def test_missing_broadcaster_touches_nothing(self):
        for controllers in ({}, {self.B: "unconfigured"}):
            step = tpw.rejoin(ARM, {ARM: tpw.UNCONFIGURED}, controllers, False)
            assert not step.configure and not step.activate and step.error


def test_watch_sees_a_gap_before_the_next_check():
    # 끊김 판정이 확인 주기보다 짧아야 한 주기 안에 알아챈다. 세션 판정(MAX_STATE_AGE)보다는 길다
    assert 0.1 < tpw.STALE_AFTER < tpw.WATCH_PERIOD
