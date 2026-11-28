"""joint_target_core 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q`."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

from joint_target_core import (  # noqa: E402
    ALL_JOINTS,
    PROFILES,
    JointTargetCore,
    limits_from_urdf,
    without_joints,
)

URDF = """<robot name="t">
  <joint name="shoulder_pan" type="revolute"><limit lower="-1.9" upper="1.9"/></joint>
  <joint name="gripper" type="revolute"><limit lower="-0.17" upper="1.7"/></joint>
  <joint name="arm_mount_joint" type="fixed"/>
  <joint name="wheel" type="continuous"><limit effort="1" velocity="1"/></joint>
</robot>"""


def make_core():
    core = JointTargetCore(limits_from_urdf(URDF), max_velocity=1.0, min_duration=0.1)
    core.seed(list(ALL_JOINTS), [0.0] * len(ALL_JOINTS))
    return core


def test_limits_from_urdf_reads_revolute_only():
    assert limits_from_urdf(URDF) == {"shoulder_pan": (-1.9, 1.9), "gripper": (-0.17, 1.7)}


def test_not_ready_until_all_joints_measured():
    core = JointTargetCore({}, 1.0, 0.1)
    core.seed(["shoulder_pan"], [0.0])
    assert "joint_states" in core.apply(["shoulder_pan"], [0.1]).error


def test_partial_target_keeps_other_joints_and_sends_only_its_group():
    core = make_core()
    upd = core.apply(["shoulder_pan"], [0.5])
    assert not upd.error
    assert upd.groups == {"arm_controller": [0.5, 0.0, 0.0, 0.0, 0.0]}
    upd = core.apply(["gripper"], [1.0])
    assert upd.groups == {"gripper_controller": [1.0]}
    assert core.target["shoulder_pan"] == 0.5


def test_out_of_range_is_clamped_and_reported():
    upd = make_core().apply(["shoulder_pan", "gripper"], [3.0, -1.0])
    assert sorted(upd.clamped) == ["gripper", "shoulder_pan"]
    assert upd.groups["arm_controller"][0] == 1.9
    assert upd.groups["gripper_controller"] == [-0.17]


@pytest.mark.parametrize(
    "names, positions, word",
    [
        (["shoulder_pan"], [0.1, 0.2], "다름"),
        ([], [], "없음"),
        (["base_yaw"], [0.1], "모르는"),
        (["gripper", "gripper"], [0.1, 0.2], "두 번"),
        (["shoulder_pan", "gripper"], [0.1, math.nan], "숫자"),
    ],
)
def test_bad_message_rejected_without_changing_target(names, positions, word):
    core = make_core()
    upd = core.apply(names, positions)
    assert word in upd.error and not upd.groups
    assert all(v == 0.0 for v in core.target.values())


def test_seed_does_not_overwrite_client_target():
    core = make_core()
    core.apply(["shoulder_pan"], [0.5])
    core.seed(["shoulder_pan"], [0.2])
    assert core.target["shoulder_pan"] == 0.5


def test_duration_scales_with_largest_move():
    core = make_core()
    cur = {"shoulder_pan": 0.0, "wrist_roll": 0.0}
    assert core.duration(cur, {"shoulder_pan": 0.02, "wrist_roll": 0.0}) == 0.1
    assert core.duration(cur, {"shoulder_pan": 0.5, "wrist_roll": -1.5}) == 1.5


def test_real_profile_routes_wrist_roll_to_wrench_controller():
    core = JointTargetCore({}, 1.0, 0.1, PROFILES["real"])
    core.seed(["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex"], [0.0] * 4)
    assert "joint_states" in core.apply(["wrist_roll"], [0.1]).error  # 5번 측정값 전
    core.seed(["wrist_roll"], [0.0])
    assert core.apply(["wrist_roll"], [-0.3]).groups == {"wrench_controller": [-0.3]}
    upd = core.apply(["shoulder_pan", "wrist_roll"], [0.2, -0.4])
    assert upd.groups == {"arm_controller": [0.2, 0.0, 0.0, 0.0], "wrench_controller": [-0.4]}
    assert "모르는" in core.apply(["gripper"], [0.1]).error  # 실물에는 6번이 없다


def test_wide_spindle_range_passes_multi_turn_target():
    urdf = """<robot name="t">
  <joint name="wrist_roll" type="revolute"><limit lower="-125.66" upper="125.66"/></joint>
</robot>"""
    core = JointTargetCore(limits_from_urdf(urdf), 1.0, 0.1, PROFILES["real"])
    core.seed(list(ALL_JOINTS), [0.0] * 4 + [18.8, 0.0])  # 5번이 이미 3바퀴 돈 상태
    upd = core.apply(["wrist_roll"], [18.7])
    assert not upd.error and not upd.clamped
    assert upd.groups == {"wrench_controller": [18.7]}


def test_outside_range_is_not_pulled_back_inside():
    core = make_core()  # shoulder_pan 범위 ±1.9
    measured = {"shoulder_pan": 2.5}  # 이미 범위 밖
    # 더 밖으로: 측정값에서 멈춘다 (끝값 1.9 로 끌어당기지 않음)
    upd = core.apply(["shoulder_pan"], [3.0], measured)
    assert upd.clamped == ["shoulder_pan"] and core.target["shoulder_pan"] == 2.5
    # 안쪽으로: 그대로 간다
    upd = core.apply(["shoulder_pan"], [2.2], measured)
    assert not upd.clamped and core.target["shoulder_pan"] == 2.2
    # 측정값이 범위 안이면 예전처럼 끝값으로
    upd = core.apply(["shoulder_pan"], [3.0], {"shoulder_pan": 0.0})
    assert core.target["shoulder_pan"] == 1.9


def make_real_core(max_jump=0.2):
    core = JointTargetCore(limits_from_urdf(URDF), 1.0, 0.1, PROFILES["real"], max_jump=max_jump)
    core.seed(list(ALL_JOINTS), [0.0] * len(ALL_JOINTS))
    return core


MEASURED = {joint: 0.0 for joint in PROFILES["real"]["arm_controller"]}


def test_far_target_is_rejected_without_changing_target():
    # 실물 안전망 (질문 9): 측정 위치에서 max_jump 넘게 먼 목표는 통째로 버린다
    core = make_real_core()
    upd = core.apply(["shoulder_pan", "elbow_flex"], [0.1, 0.25], MEASURED)
    assert "너무 먼" in upd.error
    assert not upd.groups
    assert core.target["shoulder_pan"] == 0.0


def test_near_target_passes_the_jump_check():
    upd = make_real_core().apply(["shoulder_pan"], [0.15], MEASURED)
    assert not upd.error
    assert upd.groups["arm_controller"][0] == 0.15


def test_jump_is_measured_after_clamping_to_the_range():
    # 범위 끝(1.9) 근처에서 범위 밖 목표: 잘린 뒤의 거리로 본다
    upd = make_real_core().apply(["shoulder_pan"], [3.0], {**MEASURED, "shoulder_pan": 1.85})
    assert not upd.error
    assert upd.clamped == ["shoulder_pan"]


def test_jump_check_needs_a_measurement():
    measured = {j: p for j, p in MEASURED.items() if j != "shoulder_pan"}
    upd = make_real_core().apply(["shoulder_pan"], [0.0], measured)
    assert "너무 먼" in upd.error


def test_sim_has_no_jump_limit():
    upd = make_core().apply(["shoulder_pan"], [1.5])
    assert not upd.error


def test_servo_output_drops_wrist_roll():
    names = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
    assert without_joints(names, [0.1, 0.2, 0.3, 0.4, 2.84]) == (names[:4], [0.1, 0.2, 0.3, 0.4])
    assert without_joints(["wrist_roll"], [1.0]) == ([], [])
