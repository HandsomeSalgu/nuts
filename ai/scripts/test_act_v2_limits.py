"""act_v2_limits 단위 테스트 (torch·ROS 없이).

python -m pytest -q ai/scripts/test_act_v2_limits.py
"""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import act_v2_limits as lim  # noqa: E402

HOME = dict(zip(lim.ARM_JOINTS, lim.HOME_POSE, strict=True))


def test_home_matches_keyboard_teleop():
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    path = os.path.join(root, "robot", "src", "mm_teleop", "nodes", "keyboard_jog.py")
    if not os.path.isfile(path):
        pytest.skip("robot/ 없음")
    sys.path.insert(0, os.path.dirname(path))
    import keyboard_jog as kj

    assert tuple(kj.HOME_POSE) == lim.HOME_POSE


def test_start_errors():
    assert lim.start_errors(HOME) == []
    off = {**HOME, "elbow_flex": HOME["elbow_flex"] + 0.2}
    assert [n for n, _ in lim.start_errors(off)] == ["elbow_flex"]
    missing = {k: v for k, v in HOME.items() if k != "wrist_flex"}
    name, diff = lim.start_errors(missing)[0]
    assert name == "wrist_flex" and math.isnan(diff)


def test_step_and_lead_limits():
    prev = list(lim.HOME_POSE)
    far = [v + 1.0 for v in lim.HOME_POSE]
    sent, clipped = lim.limit_target(far, HOME, prev)
    assert clipped == 4
    for s, p in zip(sent, prev, strict=True):
        assert s == pytest.approx(p + lim.MAX_STEP)


def test_lead_limit_when_arm_lags():
    # 지난 목표가 이미 측정보다 앞서 있으면 MAX_LEAD 에서 멈춘다
    prev = [v + lim.MAX_LEAD for v in lim.HOME_POSE]
    sent, _ = lim.limit_target([v + 1.0 for v in lim.HOME_POSE], HOME, prev)
    for s, h in zip(sent, lim.HOME_POSE, strict=True):
        assert s == pytest.approx(h + lim.MAX_LEAD)


def test_urdf_margin():
    near_low = {**HOME, "shoulder_lift": -1.70}
    prev = [near_low[n] for n in lim.ARM_JOINTS]
    sent, _ = lim.limit_target([prev[0], -1.9, prev[2], prev[3]], near_low, prev)
    assert sent[1] == pytest.approx(-1.745 + lim.MARGIN)


def test_wrist_reaches_the_touch_demo_end_pose():
    # 11/17 터치 이동(above) 시연 끝 자세의 wrist_flex 1.62~1.658 까지 보낼 수 있어야 한다
    end = {**HOME, "wrist_flex": 1.64}
    prev = [end[n] for n in lim.ARM_JOINTS]
    sent, clipped = lim.limit_target([*prev[:3], 1.645], end, prev)
    assert sent[3] == pytest.approx(1.645) and clipped == 0
    sent, _ = lim.limit_target([*prev[:3], 1.70], end, prev)
    assert sent[3] == pytest.approx(1.658 - 0.01)
    assert lim.MARGINS["shoulder_lift"] == lim.MARGIN  # 다른 관절은 그대로


def test_small_action_passes_and_nan_keeps_previous():
    prev = list(lim.HOME_POSE)
    want = [v + 0.01 for v in lim.HOME_POSE]
    sent, clipped = lim.limit_target(want, HOME, prev)
    assert clipped == 0 and sent == pytest.approx(want)
    sent, clipped = lim.limit_target([math.nan] + want[1:], HOME, prev)
    assert sent[0] == prev[0] and clipped == 1


def test_stale():
    assert lim.stale(10.0, 9.9, {"wrist": 9.8, "head": 9.8}) == ""
    assert lim.stale(10.0, 9.5, {"wrist": 9.8}) == "관절 측정값 끊김"
    assert lim.stale(10.0, None, {}) == "관절 측정값 끊김"
    assert lim.stale(10.0, 9.9, {"wrist": 9.8, "head": 9.0}) == "head 영상 끊김"
    assert lim.stale(10.0, 9.9, {"head": None}) == "head 영상 끊김"
