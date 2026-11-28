"""teleop_session 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q robot/src/mm_teleop/test`."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import teleop_session as ts  # noqa: E402

POSE = {joint: 0.1 * i for i, joint in enumerate(ts.JOINTS)}


def started(session_id="tp-1", measured=None):
    session, reply = ts.start(None, session_id, POSE if measured is None else measured, 0.0)
    assert reply == ts.Reply(True)
    return session


class TestStart:
    def test_takes_measured_pose_as_start_pose(self):
        session = started()
        assert session.session_id == "tp-1"
        assert dict(session.start_pose) == POSE
        assert session.last_seq == 0

    def test_keeps_only_arm_joints(self):
        session = started(measured={**POSE, "left_wheel_joint": 3.0})
        assert set(session.start_pose) == set(ts.JOINTS)

    def test_start_pose_is_a_frozen_copy(self):
        measured = dict(POSE)
        session = started(measured=measured)
        measured["shoulder_pan"] = 9.0
        assert session.start_pose["shoulder_pan"] == POSE["shoulder_pan"]
        with pytest.raises(TypeError):
            session.start_pose["shoulder_pan"] = 9.0

    @pytest.mark.parametrize("value", [math.nan, math.inf])
    def test_refuses_non_finite_measurement(self, value):
        session, reply = ts.start(None, "tp-1", {**POSE, "wrist_roll": value}, 0.0)
        assert session is None
        assert reply == ts.Reply(False, ts.DRIVER_NOT_READY)

    def test_refuses_missing_joint(self):
        measured = {j: p for j, p in POSE.items() if j != "elbow_flex"}
        session, reply = ts.start(None, "tp-1", measured, 0.0)
        assert session is None
        assert reply == ts.Reply(False, ts.DRIVER_NOT_READY)

    @pytest.mark.parametrize("age", [ts.MAX_STATE_AGE + 0.01, math.inf, math.nan])
    def test_refuses_old_measurement(self, age):
        session, reply = ts.start(None, "tp-1", POSE, age)
        assert session is None
        assert reply == ts.Reply(False, ts.DRIVER_NOT_READY)

    def test_accepts_measurement_at_the_age_limit(self):
        _, reply = ts.start(None, "tp-1", POSE, ts.MAX_STATE_AGE)
        assert reply == ts.Reply(True)

    def test_refuses_empty_session_id(self):
        session, reply = ts.start(None, "", POSE, 0.0)
        assert session is None
        assert reply == ts.Reply(False, ts.EMPTY_SESSION_ID)

    def test_same_session_again_changes_nothing(self):
        # 중복 요청이라 측정값이 바뀌었거나 오래돼도 세션을 그대로 둔다
        session, _ = ts.accept(started(), "tp-1", 7)
        again, reply = ts.start(session, "tp-1", {j: 5.0 for j in ts.JOINTS}, math.inf)
        assert reply == ts.Reply(True)
        assert again is session

    def test_other_session_is_refused_while_one_runs(self):
        session = started()
        after, reply = ts.start(session, "tp-2", POSE, 0.0)
        assert reply == ts.Reply(False, ts.NOT_IDLE)
        assert after is session


class TestFreshness:
    def test_keeps_only_recent_joints(self):
        samples = {"shoulder_pan": (0.1, 9.95), "elbow_flex": (0.2, 9.0)}
        assert ts.fresh_positions(samples, 10.0) == {"shoulder_pan": 0.1}

    def test_sample_at_the_age_limit_is_fresh(self):
        samples = {"shoulder_pan": (0.1, 0.0)}  # 0.0 기준이라 나이가 정확히 MAX_STATE_AGE
        assert ts.fresh_positions(samples, ts.MAX_STATE_AGE) == {"shoulder_pan": 0.1}

    def test_oldest_age_over_arm_joints(self):
        samples = {joint: (0.0, 10.0) for joint in ts.JOINTS}
        samples["wrist_flex"] = (0.0, 9.5)
        samples["left_wheel_joint"] = (0.0, 0.0)  # 팔이 아닌 관절은 보지 않는다
        assert ts.oldest_age(samples, 10.0) == pytest.approx(0.5)

    def test_oldest_age_is_inf_when_a_joint_never_came(self):
        samples = {joint: (0.0, 10.0) for joint in ts.JOINTS if joint != "wrist_roll"}
        assert ts.oldest_age(samples, 10.0) == math.inf


class TestEnd:
    def test_ends_matching_session(self):
        session, reply = ts.end(started(), "tp-1")
        assert session is None
        assert reply == ts.Reply(True)

    def test_refuses_when_no_session(self):
        session, reply = ts.end(None, "tp-1")
        assert session is None
        assert reply == ts.Reply(False, ts.NOT_TELEOP)

    def test_refuses_other_session(self):
        session = started()
        after, reply = ts.end(session, "tp-2")
        assert reply == ts.Reply(False, ts.SESSION_MISMATCH)
        assert after is session

    def test_next_session_counts_seq_from_zero(self):
        session, _ = ts.accept(started(), "tp-1", 40)
        session, _ = ts.end(session, "tp-1")
        session = started("tp-2")
        _, reply = ts.accept(session, "tp-2", 1)
        assert reply == ts.Reply(True)


class TestAccept:
    def test_accepts_increasing_seq_and_remembers_it(self):
        session = started()
        for seq in (1, 2, 5):  # 번호가 건너뛰어도 받는다 (QoS 0 이라 빠질 수 있다)
            session, reply = ts.accept(session, "tp-1", seq)
            assert reply == ts.Reply(True)
            assert session.last_seq == seq

    @pytest.mark.parametrize("seq", [0, 2, 3])
    def test_drops_seq_not_after_last(self, seq):
        session, _ = ts.accept(started(), "tp-1", 3)
        after, reply = ts.accept(session, "tp-1", seq)
        assert reply == ts.Reply(False, ts.OLD_SEQ)
        assert after is session

    def test_drops_when_no_session(self):
        session, reply = ts.accept(None, "tp-1", 1)
        assert session is None
        assert reply == ts.Reply(False, ts.NOT_TELEOP)

    @pytest.mark.parametrize("session_id", ["tp-2", ""])
    def test_drops_other_session(self, session_id):
        session = started()
        after, reply = ts.accept(session, session_id, 1)
        assert reply == ts.Reply(False, ts.SESSION_MISMATCH)
        assert after is session

    def test_accept_leaves_the_old_session_unchanged(self):
        session = started()
        after, _ = ts.accept(session, "tp-1", 1)
        assert after.start_pose == session.start_pose
        assert session.last_seq == 0
