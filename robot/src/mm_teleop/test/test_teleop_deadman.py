"""teleop_deadman 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q robot/src/mm_teleop/test`."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import teleop_deadman as dm  # noqa: E402

ZERO4 = (0.0, 0.0, 0.0, 0.0)
MOVE = dm.Motion((0.5, 0.0, -1.0, 0.0))


def armed_at(t=0.0):
    """세션을 시작하고 0 명령을 받아 무장된 상태."""
    return dm.receive(dm.begin(t), dm.STOP, t)


class TestParse:
    def test_valid_joint_command(self):
        motion = dm.parse(dm.SPACE_JOINT, [0.5, 0, -1, 1], ZERO4, 1)
        assert motion == dm.Motion((0.5, 0.0, -1.0, 1.0), 1)

    @pytest.mark.parametrize(
        "joint",
        [[1.01, 0, 0, 0], [0, -1.5, 0, 0], [math.nan, 0, 0, 0], [0, 0, math.inf, 0], [0, 0, 0]],
    )
    def test_rejects_bad_joint_values(self, joint):
        assert dm.parse(dm.SPACE_JOINT, joint, ZERO4, 0) is None

    def test_valid_tcp_command(self):  # 질문 11~17
        motion = dm.parse(dm.SPACE_TCP, ZERO4, [1, 0, -0.5, 0.2], 0)
        assert motion == dm.Motion(ZERO4, 0, dm.SPACE_TCP, (1.0, 0.0, -0.5, 0.2))
        assert not motion.is_zero

    @pytest.mark.parametrize("space", [3, 255])
    def test_rejects_unknown_space(self, space):
        assert dm.parse(space, ZERO4, ZERO4, 0) is None

    @pytest.mark.parametrize("tcp", [[0.1, 0, 0, 0], [0, 0, 0, math.nan]])
    def test_rejects_tcp_values_in_joint_space(self, tcp):
        assert dm.parse(dm.SPACE_JOINT, ZERO4, tcp, 0) is None

    @pytest.mark.parametrize("joint", [[0.1, 0, 0, 0], [0, 0, 0, math.nan]])
    def test_rejects_joint_values_in_tcp_space(self, joint):
        assert dm.parse(dm.SPACE_TCP, joint, ZERO4, 0) is None

    @pytest.mark.parametrize(
        "tcp", [[1.01, 0, 0, 0], [0, 0, 0, -1.5], [math.inf, 0, 0, 0], [0, 0, 0], [math.nan] * 4]
    )
    def test_rejects_bad_tcp_values(self, tcp):
        assert dm.parse(dm.SPACE_TCP, ZERO4, tcp, 0) is None

    def test_tcp_zero_is_zero(self):
        assert dm.parse(dm.SPACE_TCP, ZERO4, ZERO4, 0).is_zero

    def test_joint_drive_is_the_ratios(self):
        assert MOVE.drive == (0.5, 0.0, -1.0, 0.0)

    def test_tcp_drive_moves_all_four_joints(self):  # 손을 떼면 관절 4개를 모두 당긴다 (질문 10)
        assert dm.Motion(space=dm.SPACE_TCP, tcp=(0.0, 0.0, 0.0, -0.3)).drive == (1.0,) * 4
        assert dm.Motion(space=dm.SPACE_TCP).drive == ZERO4

    @pytest.mark.parametrize("spindle", [2, -2])
    def test_rejects_bad_spindle(self, spindle):
        assert dm.parse(dm.SPACE_JOINT, ZERO4, ZERO4, spindle) is None

    def test_all_zero_is_zero(self):
        assert dm.parse(dm.SPACE_JOINT, ZERO4, ZERO4, 0).is_zero

    def test_spindle_alone_is_not_zero(self):
        assert not dm.Motion(spindle=1).is_zero


POINT = (0.3, -0.05, 0.02)


class TestParsePoint:  # 터치 이동 (-68, 질문 18~23)
    def test_valid_point_command(self):
        motion = dm.parse(dm.SPACE_POINT, ZERO4, ZERO4, 0, list(POINT), 0.5)
        assert motion == dm.Motion(ZERO4, 0, dm.SPACE_POINT, ZERO4, POINT, 0.5)
        assert not motion.is_zero

    def test_point_drive_moves_all_four_joints(self):  # 손을 떼면 관절 4개를 모두 당긴다 (질문 10)
        assert dm.parse(dm.SPACE_POINT, ZERO4, ZERO4, 0, POINT, 1.0).drive == (1.0,) * 4

    def test_zero_speed_is_zero_and_rearms(self):
        motion = dm.parse(dm.SPACE_POINT, ZERO4, ZERO4, 0, POINT, 0.0)
        assert motion.is_zero
        assert motion.drive == ZERO4
        assert dm.receive(dm.begin(0.0), motion, 0.0).armed

    @pytest.mark.parametrize("speed", [-0.1, 1.01, math.nan, math.inf])
    def test_rejects_bad_speed(self, speed):
        assert dm.parse(dm.SPACE_POINT, ZERO4, ZERO4, 0, POINT, speed) is None

    @pytest.mark.parametrize(
        "point",
        [
            (math.nan, 0, 0),
            (0, math.inf, 0),
            (0, 0, -dm.POINT_LIMIT - 0.01),
            (0.3, 0.0),
            (0, 0, 0, 0),
        ],
    )
    def test_rejects_bad_point(self, point):
        assert dm.parse(dm.SPACE_POINT, ZERO4, ZERO4, 0, point, 0.5) is None

    @pytest.mark.parametrize("joint, tcp", [((0.1, 0, 0, 0), ZERO4), (ZERO4, (0, 0, 0.2, 0))])
    def test_rejects_joint_or_tcp_values_in_point_space(self, joint, tcp):
        assert dm.parse(dm.SPACE_POINT, joint, tcp, 0, POINT, 0.5) is None

    @pytest.mark.parametrize("space", [dm.SPACE_JOINT, dm.SPACE_TCP])
    def test_rejects_point_or_speed_in_other_spaces(self, space):
        assert dm.parse(space, ZERO4, ZERO4, 0, POINT, 0.0) is None
        assert dm.parse(space, ZERO4, ZERO4, 0, (0.0, 0.0, 0.0), 0.5) is None
        assert dm.parse(space, ZERO4, ZERO4, 0, (0.0, 0.0, 0.0), math.nan) is None

    def test_spindle_with_point_motion(self):
        assert dm.parse(dm.SPACE_POINT, ZERO4, ZERO4, -1, POINT, 0.5).spindle == -1


class TestArming:
    def test_does_not_move_right_after_start(self):
        state, motion, expired = dm.step(dm.begin(0.0), 0.1)
        assert motion == dm.STOP
        assert not state.armed
        assert not expired

    def test_nonzero_before_zero_does_not_move(self):
        state = dm.receive(dm.begin(0.0), MOVE, 0.05)
        assert dm.step(state, 0.06)[1] == dm.STOP

    def test_moves_after_zero_command(self):
        state = dm.receive(armed_at(), MOVE, 0.05)
        assert dm.step(state, 0.06)[1] == MOVE

    def test_release_stops_and_stays_armed(self):
        state = dm.receive(dm.receive(armed_at(), MOVE, 0.05), dm.STOP, 0.1)
        after, motion, _ = dm.step(state, 0.11)
        assert motion == dm.STOP
        assert after.armed

    def test_malformed_command_stops_and_disarms(self):
        state = dm.receive(dm.receive(armed_at(), MOVE, 0.05), None, 0.1)
        after, motion, _ = dm.step(state, 0.11)
        assert motion == dm.STOP
        assert not after.armed
        # 다시 움직이려면 0 명령이 먼저 와야 한다
        assert dm.step(dm.receive(after, MOVE, 0.12), 0.13)[1] == dm.STOP

    def test_spindle_only_command_does_not_arm(self):
        state = dm.receive(dm.begin(0.0), dm.Motion(spindle=1), 0.05)
        assert not state.armed
        assert dm.step(state, 0.06)[1] == dm.STOP

    def test_receive_and_step_leave_the_old_state_unchanged(self):
        state = armed_at()
        dm.receive(state, None, 0.1)
        dm.step(state, 10.0)
        assert state == armed_at()
        with pytest.raises(AttributeError):
            state.armed = False


class TestHold:
    def test_keeps_last_command_up_to_t_hold(self):
        state = dm.receive(armed_at(), MOVE, 1.0)
        after, motion, _ = dm.step(state, 1.0 + dm.T_HOLD)
        assert motion == MOVE
        assert not after.holding

    def test_stops_after_t_hold(self):
        state = dm.receive(armed_at(), MOVE, 1.0)
        after, motion, expired = dm.step(state, 1.0 + dm.T_HOLD + 0.01)
        assert motion == dm.STOP
        assert after.holding
        assert not after.armed
        assert not expired

    def test_after_hold_needs_zero_before_moving_again(self):
        held, _, _ = dm.step(dm.receive(armed_at(), MOVE, 1.0), 2.0)
        back = dm.receive(held, MOVE, 2.1)  # 끊김이 풀린 뒤 밀려 온 옛 명령
        state, motion, _ = dm.step(back, 2.11)
        assert motion == dm.STOP
        assert not state.holding
        assert not state.armed
        rearmed = dm.receive(dm.receive(back, dm.STOP, 2.15), MOVE, 2.2)
        assert dm.step(rearmed, 2.21)[1] == MOVE

    def test_stalled_control_loop_stops_even_with_a_fresh_command(self):
        # 실행기가 멈췄다 풀리면 밀린 명령이 방금 받은 것처럼 보인다. 주기 간격으로 막는다
        state = dm.receive(armed_at(), MOVE, 1.0)
        after, motion, expired = dm.step(state, 1.01, tick_gap=dm.T_HOLD + 0.01)
        assert motion == dm.STOP
        assert after.holding
        assert not after.armed
        assert not expired

    def test_tick_gap_up_to_t_hold_is_fine(self):
        state = dm.receive(armed_at(), MOVE, 1.0)
        assert dm.step(state, 1.01, tick_gap=dm.T_HOLD)[1] == MOVE

    def test_malformed_while_holding_then_zero_rearms(self):
        held, _, _ = dm.step(dm.receive(armed_at(), MOVE, 1.0), 2.0)
        bad = dm.receive(held, None, 2.1)
        assert dm.step(bad, 2.11)[1] == dm.STOP
        rearmed = dm.receive(dm.receive(bad, dm.STOP, 2.15), MOVE, 2.2)
        assert dm.step(rearmed, 2.21)[1] == MOVE


class TestSessionTimeout:
    def test_ends_session_after_t_session(self):
        state = dm.receive(armed_at(), MOVE, 1.0)
        _, motion, expired = dm.step(state, 1.0 + dm.T_SESSION + 0.01)
        assert expired
        assert motion == dm.STOP

    def test_does_not_end_at_exactly_t_session(self):
        state = dm.receive(armed_at(), MOVE, 1.0)
        after, motion, expired = dm.step(state, 1.0 + dm.T_SESSION)
        assert not expired
        assert motion == dm.STOP
        assert after.holding

    def test_ends_session_when_no_command_ever_comes(self):
        assert dm.step(dm.begin(0.0), dm.T_SESSION + 0.01)[2]

    def test_zero_commands_keep_the_session(self):
        state = armed_at()
        for i in range(1, 300):  # 15 s 동안 20 Hz 로 0 명령
            t = i * 0.05
            state, _, expired = dm.step(dm.receive(state, dm.STOP, t), t + 0.01)
            assert not expired
