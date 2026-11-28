"""keyboard_jog 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q robot/src/mm_teleop/test`."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import keyboard_jog as kj  # noqa: E402


def test_nothing_pressed_is_zero():
    assert kj.ratios(kj.Jog(), 0.0) == (0.0, 0.0, 0.0, 0.0)


@pytest.mark.parametrize(
    "key, expected",
    [
        # 윗줄 qwer = - (들어 올림), 아랫줄 asdf = + (11/16 조작자 요청)
        ("q", (-0.5, 0.0, 0.0, 0.0)),
        ("a", (0.5, 0.0, 0.0, 0.0)),
        ("w", (0.0, -0.5, 0.0, 0.0)),
        ("s", (0.0, 0.5, 0.0, 0.0)),
        ("e", (0.0, 0.0, -0.5, 0.0)),
        ("d", (0.0, 0.0, 0.5, 0.0)),
        ("r", (0.0, 0.0, 0.0, -0.5)),
        ("F", (0.0, 0.0, 0.0, 0.5)),  # 대문자(Caps Lock)도 같다
    ],
)
def test_key_moves_one_joint_at_the_default_scale(key, expected):
    assert kj.ratios(kj.press(kj.Jog(), key, 1.0), 1.0) == expected


def test_stops_after_hold_without_repeat():
    jog = kj.press(kj.Jog(), "a", 0.0)  # 0.0 기준이라 경계가 정확히 HOLD
    assert kj.ratios(jog, kj.HOLD)[0] == 0.5
    assert kj.ratios(jog, kj.HOLD + 0.01)[0] == 0.0


def test_key_repeat_keeps_moving():
    jog = kj.Jog()
    for i in range(10):  # 자동 반복 30 Hz 로 0.3 s
        jog = kj.press(jog, "a", 1.0 + i / 30)
        assert kj.ratios(jog, 1.0 + i / 30 + 0.02)[0] == 0.5
    assert kj.ratios(jog, 1.0 + 9 / 30 + kj.HOLD / 2)[0] == 0.5


def test_two_joints_at_once():
    jog = kj.press(kj.press(kj.Jog(), "a", 1.0), "e", 1.0)
    assert kj.ratios(jog, 1.0) == (0.5, 0.0, -0.5, 0.0)


def test_opposite_key_takes_over():
    jog = kj.press(kj.press(kj.Jog(), "a", 1.0), "q", 1.05)
    assert kj.ratios(jog, 1.05)[0] == -0.5


@pytest.mark.parametrize("key, scale", [("1", 0.1), ("9", 0.9), ("0", 1.0)])
def test_number_keys_set_the_scale(key, scale):
    jog = kj.press(kj.press(kj.Jog(), key, 1.0), "a", 1.0)
    assert kj.ratios(jog, 1.0)[0] == pytest.approx(scale)


def test_space_stops_everything():
    jog = kj.press(kj.press(kj.Jog(), "q", 1.0), "w", 1.0)
    assert kj.ratios(kj.press(jog, " ", 1.0), 1.0) == (0.0, 0.0, 0.0, 0.0)


def test_unknown_key_changes_nothing():
    jog = kj.press(kj.Jog(), "q", 1.0)
    assert kj.press(jog, "z", 1.0) is jog


def test_press_leaves_the_old_state_unchanged():
    jog = kj.Jog()
    kj.press(jog, "q", 1.0)
    assert jog == kj.Jog()


def test_starts_in_joint_mode_and_toggles_to_tcp():
    jog = kj.Jog()
    assert jog.space == kj.SPACE_JOINT
    tcp = kj.press(jog, "m", 1.0)
    assert tcp.space == kj.SPACE_TCP
    assert kj.press(tcp, "M", 1.0).space == kj.SPACE_JOINT


def test_switching_mode_releases_held_keys():
    jog = kj.press(kj.Jog(), "w", 1.0)  # 관절 모드에서 lift 를 누르던 중
    switched = kj.press(jog, "m", 1.0)
    assert kj.ratios(switched, 1.0) == (0.0, 0.0, 0.0, 0.0)  # TCP '앞'으로 바뀌지 않는다


@pytest.mark.parametrize(
    "key, expected",
    [
        ("w", (0.5, 0.0, 0.0, 0.0)),  # 앞
        ("s", (-0.5, 0.0, 0.0, 0.0)),
        ("a", (0.0, 0.5, 0.0, 0.0)),  # 왼쪽
        ("d", (0.0, -0.5, 0.0, 0.0)),
        ("r", (0.0, 0.0, 0.5, 0.0)),  # 위
        ("f", (0.0, 0.0, -0.5, 0.0)),
        ("t", (0.0, 0.0, 0.0, 0.5)),  # 기울기
        ("g", (0.0, 0.0, 0.0, -0.5)),
    ],
)
def test_tcp_keys(key, expected):
    jog = kj.press(kj.Jog(), "m", 0.0)
    assert kj.ratios(kj.press(jog, key, 1.0), 1.0) == expected


def test_joint_only_keys_do_nothing_in_tcp_mode():
    jog = kj.press(kj.Jog(), "m", 0.0)
    assert kj.press(jog, "q", 1.0) is jog


# --- 시작 자세로 가기 (h) ---

HOME = (0.0, 0.0, 0.0, 0.0)


def at(*values):
    return dict(zip(kj.ARM_JOINTS, values, strict=True))


def test_home_key_is_held_like_other_keys():
    jog = kj.press(kj.Jog(), "h", 0.0)
    assert kj.homing(jog, kj.HOLD)
    assert not kj.homing(jog, kj.HOLD + 0.01)
    assert not kj.homing(kj.Jog(), 0.0)


def test_home_key_clears_pressed_keys_and_other_keys_clear_home():
    jog = kj.press(kj.press(kj.Jog(), "q", 0.0), "h", 0.0)
    assert kj.ratios(jog, 0.0) == (0.0, 0.0, 0.0, 0.0)
    for key in ("q", " ", "m"):
        assert not kj.homing(kj.press(jog, key, 0.0), 0.0)
    assert kj.homing(kj.press(jog, "3", 0.0), 0.0)  # 속도 키는 그대로 둔다


def test_home_key_works_in_tcp_mode():
    jog = kj.press(kj.press(kj.Jog(), "m", 0.0), "h", 1.0)
    assert kj.homing(jog, 1.0)


def test_far_joints_move_toward_home_at_scale():
    ratios = kj.home_ratios(kj.Jog(), at(1.0, -1.0, 0.5, -0.5), HOME)
    assert ratios == (-0.5, 0.5, -0.5, 0.5)


def test_slows_down_near_home_and_stops_inside_tolerance():
    near = kj.HOME_SLOW_ZONE / 2
    ratios = kj.home_ratios(kj.Jog(), at(near, -0.005, 0.0, -kj.HOME_TOLERANCE), HOME)
    assert ratios == pytest.approx((-0.25, 0.0, 0.0, 0.0))


def test_never_slower_than_min_ratio_outside_tolerance():
    ratios = kj.home_ratios(kj.Jog(scale=0.1), at(0.02, 0.0, 0.0, 0.0), HOME)
    assert ratios[0] == -kj.HOME_MIN_RATIO


def test_missing_or_nan_measurement_does_not_move():
    measured = {"shoulder_pan": 1.0, "shoulder_lift": float("nan")}
    assert kj.home_ratios(kj.Jog(), measured, HOME) == (-0.5, 0.0, 0.0, 0.0)
    assert kj.home_remaining(measured, HOME) is None


def test_home_remaining_is_largest_joint_error():
    assert kj.home_remaining(at(0.1, -0.3, 0.0, 0.2), HOME) == pytest.approx(0.3)


def test_default_home_pose_is_inside_urdf_limits():
    limits = (1.91986, 1.74533, 1.69, 1.65806)  # robot_description so101_arm.xacro
    assert all(abs(v) < lim for v, lim in zip(kj.HOME_POSE, limits, strict=True))


def test_home_pose_matches_web_teleop():
    """조종 화면(frontend/src/teleop/jog.ts)의 시작 자세(H)와 같은 값."""
    import re

    root = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
    path = os.path.join(root, "frontend", "src", "teleop", "jog.ts")
    if not os.path.isfile(path):
        pytest.skip("frontend 없음 (robot/ 만 배포된 Pi)")
    with open(path, encoding="utf-8") as f:
        match = re.search(r"HOME_POSE: readonly number\[\] = \[([^\]]+)\]", f.read())
    assert match
    web = tuple(float(v) for v in match.group(1).split(","))
    assert web == kj.HOME_POSE


def test_joint_keys_match_web_teleop():
    """조종 화면(frontend/src/teleop/jog.ts JOINT_KEYS)과 같은 키 방향 (11/16)."""
    import re

    root = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..")
    path = os.path.join(root, "frontend", "src", "teleop", "jog.ts")
    if not os.path.isfile(path):
        pytest.skip("frontend 없음 (robot/ 만 배포된 Pi)")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    block = text[text.index("const JOINT_KEYS") :]
    block = block[: block.index("}")]
    web = {
        m.group(1).lower(): (int(m.group(2)), float(m.group(3)))
        for m in re.finditer(r"Key([A-Z]): \[(\d), (-?1)\]", block)
    }
    assert web == {k: (i, s) for k, (i, s) in kj.KEYS.items()}
