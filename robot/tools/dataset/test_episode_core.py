"""episode_core 단위 테스트 (numpy·ROS·lerobot 없이). 저장소 루트에서 `pytest -q`."""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pytest  # noqa: E402
from episode_core import (  # noqa: E402
    ACT_V1_JOINTS,
    CAMERAS,
    DEFAULT_JOINTS,
    JOINTS,
    SequentialPicker,
    Track,
    action_track,
    build_frames,
    feature_names,
    frame_times,
    select,
    select_episodes,
    state_track,
    trim_still,
    unwrap_spindle,
)

MS = 1_000_000  # [ns]
ARM = list(JOINTS)


def test_track_latest_and_nearest():
    tr = Track([30, 10, 20], ["c", "a", "b"])
    assert tr.times == [10, 20, 30] and tr.values == ["a", "b", "c"]
    assert tr.latest(5) is None and tr.latest(20) == "b" and tr.latest(29) == "b"
    assert tr.nearest_index(0) == 0 and tr.nearest_index(14) == 0
    assert tr.nearest_index(15) == 0 and tr.nearest_index(16) == 1  # 같은 거리면 앞쪽
    assert tr.nearest_index(99) == 2


def test_state_track_drops_wheel_only_messages():
    msgs = [
        (1, ["left_wheel_joint", "right_wheel_joint"], [0.1, 0.2]),
        (2, ["left_wheel_joint"] + ARM, [9.0, 1, 2, 3, 4, 5, 6]),
    ]
    tr = state_track(msgs)
    assert tr.times == [2] and tr.values == [(1.0, 2.0, 3.0, 4.0, 5.0, 6.0)]


def test_action_track_merges_partial_targets_like_relay():
    states = state_track([(0, ARM, [0.0] * 6), (50, ARM, [0.5] * 6)])
    targets = [
        (10, ["shoulder_pan"], [1.0]),
        (60, ["gripper", "unknown"], [2.0, 7.0]),  # 모르는 이름은 무시
        (70, ["elbow_flex"], [math.nan]),  # 숫자가 아닌 값은 무시
    ]
    tr = action_track(targets, states)
    assert tr.values[0] == (1.0, 0.0, 0.0, 0.0, 0.0, 0.0)  # 나머지는 그때 측정값
    assert tr.values[1] == (1.0, 0.0, 0.0, 0.0, 0.0, 2.0)  # 이미 채운 관절은 마지막 목표 유지
    assert tr.values[2] == tr.values[1]


def test_action_before_first_state_is_dropped():
    states = state_track([(100, ARM, [0.0] * 6)])
    tr = action_track([(50, ["shoulder_pan"], [1.0]), (150, ["shoulder_pan"], [2.0])], states)
    assert tr.times == [150] and tr.values[0][0] == 2.0


def test_frame_times_cover_common_span():
    a = Track([0, 100 * MS], [0, 0])
    b = Track([10 * MS, 200 * MS], [0, 0])
    times = frame_times(30, (a, b))
    assert times[0] == 10 * MS and times[-1] <= 100 * MS
    assert len(times) == 3  # 10, 43.3, 76.7 ms
    assert frame_times(30, (a, Track([], []))) == []


def test_held_track_sets_start_but_not_end():
    a = Track([0, 100 * MS], [0, 0])
    held = Track([40 * MS], [0])  # 목표가 한 번만 오고 끊김
    times = frame_times(30, (a,), held=(held,))
    assert times == [40 * MS, 40 * MS + round(1e9 / 30)]  # 목표가 끊겨도 a 끝(100ms)까지


def test_build_frames_picks_nearest_image_and_converts_to_degrees():
    images = Track([0, 16 * MS, 33 * MS, 50 * MS, 67 * MS], [0, 1, 2, 3, 4])
    states = state_track(
        [(0, ARM, [0.0] * 6), (40 * MS, ARM, [math.pi / 2] * 6), (70 * MS, ARM, [math.pi / 2] * 6)]
    )
    actions = action_track([(0, ARM, [math.pi] * 6)], states)
    frames, stats = build_frames(30, images, states, actions)
    assert [f[0] for f in frames] == [0, 2, 4]  # 0, 33.3, 66.7 ms
    assert frames[0][1] == [0.0] * 6 and frames[2][1] == [90.0] * 6
    assert frames[1][2] == [180.0] * 6
    assert stats["frames"] == 3 and stats["image_gap_max_ms"] < 1.0


def test_select_episodes_filters_and_sorts():
    metas = [
        {"episode_id": "b", "source": "sim", "split": "train", "outcome": "success", "start_ns": 2},
        {
            "episode_id": "a",
            "source": "real",
            "split": "train",
            "outcome": "success",
            "start_ns": 1,
        },
        {"episode_id": "c", "source": "sim", "split": "eval", "outcome": "failure", "start_ns": 3},
    ]
    assert [m["episode_id"] for m in select_episodes(metas)] == ["a", "b"]
    assert [m["episode_id"] for m in select_episodes(metas, sources=["sim"])] == ["b"]
    picked = select_episodes(metas, splits=["eval"], include_failures=True)
    assert [m["episode_id"] for m in picked] == ["c"]


def test_select_act_v1_joints_in_rad():
    values = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6)
    assert select(values, ACT_V1_JOINTS, "rad") == [0.1, 0.2, 0.3, 0.4]
    assert select(values, ("wrist_roll",), "deg") == [math.degrees(0.5)]
    assert feature_names(ACT_V1_JOINTS) == [
        "shoulder_pan.pos",
        "shoulder_lift.pos",
        "elbow_flex.pos",
        "wrist_flex.pos",
    ]


def test_build_frames_with_act_v1_selection():
    images = Track([0, 34 * MS], [0, 1])
    states = state_track([(0, ARM, [0.1, 0.2, 0.3, 0.4, 0.5, 0.6]), (40 * MS, ARM, [0.0] * 6)])
    actions = action_track([(0, ARM, [1.0] * 6)], states)
    frames, _ = build_frames(30, images, states, actions, joints=ACT_V1_JOINTS, unit="rad")
    assert frames[0][1] == [0.1, 0.2, 0.3, 0.4] and frames[0][2] == [1.0] * 4


def _arm(roll):
    return (0.0, 0.0, 0.0, 0.0, roll, 0.0)


def test_default_joints_are_five_without_gripper():
    assert DEFAULT_JOINTS == JOINTS[:5] and "gripper" not in DEFAULT_JOINTS


def test_unwrap_spindle_joins_wraps_and_aligns_action_to_state():
    # 측정이 +170° → -170° 로 감김 (실제로는 +190°). 목표는 측정과 다른 바퀴(-190°)에서 시작
    d = math.radians
    states = Track([0, 10, 20], [_arm(d(170)), _arm(d(-170)), _arm(d(-150))])
    actions = Track([5, 15], [_arm(d(-190)), _arm(d(-160))])
    s, a = unwrap_spindle(states, actions)
    assert [round(math.degrees(v[4])) for v in s.values] == [170, 190, 210]
    assert [round(math.degrees(v[4])) for v in a.values] == [170, 200]
    assert s.values[1][:4] == (0.0, 0.0, 0.0, 0.0)  # 다른 관절은 그대로


def test_build_frames_spindle_relative_starts_at_zero():
    d = math.radians
    images = Track([0, 100 * MS], [0, 1])
    states = Track([0, 50 * MS, 100 * MS], [_arm(d(170)), _arm(d(-170)), _arm(d(-150))])
    actions = Track([0], [_arm(d(-150))])  # 같은 각(+210°)을 다른 바퀴로 보낸 목표
    frames, stats = build_frames(
        10, images, states, actions, joints=DEFAULT_JOINTS, spindle="relative"
    )
    rolls = [(round(f[1][4]), round(f[2][4])) for f in frames]
    assert rolls[0] == (0, 40) and rolls[-1] == (40, 40)
    assert all(len(f[1]) == 5 for f in frames)
    assert round(stats["spindle_start_deg"]) == 170


def test_build_frames_spindle_absolute_keeps_raw_value():
    images = Track([0], [0])
    states = Track([0], [_arm(1.0)])
    frames, stats = build_frames(10, images, states, Track([0], [_arm(1.0)]))
    assert round(frames[0][1][4], 3) == round(math.degrees(1.0), 3)
    assert stats["spindle_start_deg"] == 0.0


def test_build_frames_without_extra_cameras_has_empty_dict():
    images = Track([0], [0])
    states = Track([0], [_arm(0.0)])
    frames, stats = build_frames(10, images, states, Track([0], [_arm(0.0)]))
    assert frames[0][3] == {} and not any(k.startswith("head") for k in stats)


def test_build_frames_picks_nearest_head_image_and_reports_gaps():
    # 손목 0, 33, 67 ms / 머리는 10 ms 늦게 (10, 43, 77 ms) + 끝에 하나 더
    wrist = Track([0, 33 * MS, 67 * MS], [0, 1, 2])
    head = Track([10 * MS, 43 * MS, 77 * MS, 110 * MS], [0, 1, 2, 3])
    states = Track([0, 100 * MS], [_arm(0.0), _arm(0.0)])
    actions = Track([0], [_arm(0.0)])
    frames, stats = build_frames(30, wrist, states, actions, extra_images={"head": head})
    # 시작은 모든 카메라에 영상이 생긴 10 ms, 끝은 먼저 끝나는 손목(67 ms)
    assert [(f[0], f[3]["head"]) for f in frames] == [(0, 0), (1, 1)]
    assert 9.9 < stats["head_vs_main_max_ms"] < 10.1
    assert stats["head_gap_max_ms"] < stats["head_vs_main_max_ms"]


def test_build_frames_needs_every_camera():
    images = Track([0, 100 * MS], [0, 1])
    states = Track([0, 100 * MS], [_arm(0.0), _arm(0.0)])
    frames, _ = build_frames(
        10, images, states, Track([0], [_arm(0.0)]), extra_images={"head": Track([], [])}
    )
    assert frames == []


def test_cameras_have_raw_and_compressed_topics():
    assert set(CAMERAS) == {"wrist", "head"}
    for raw, compressed in CAMERAS.values():
        assert compressed == raw + "/compressed"


def test_sequential_picker_decodes_only_picked_messages_in_one_pass():
    decoded = []

    def decode(m):
        decoded.append(m)
        return m.upper()

    picker = SequentialPicker(["a", "b", "c", "d"], decode)
    assert picker.get(1) == "B"
    assert picker.get(1) == "B"  # 같은 번호는 다시 해독하지 않는다
    assert picker.get(3) == "D"
    assert decoded == ["b", "d"]
    with pytest.raises(ValueError):
        picker.get(2)  # 번호가 줄면 안 된다
    with pytest.raises(IndexError):
        picker.get(9)


def still_frames(path_rad, unit="rad"):
    """trim_still 시험용 프레임: 관절 4개가 path_rad 의 값으로 같이 움직인다 (state = action)."""
    scale = 180 / math.pi if unit == "deg" else 1.0
    return [(k, [v * scale] * 4, [v * scale] * 4, {}) for k, v in enumerate(path_rad)]


def test_trim_still_keeps_a_little_before_and_after_moving():
    path = (
        [0.0] * 60 + [0.01 * k for k in range(1, 31)] + [0.3] * 90
    )  # 2 s 정지, 1 s 이동, 3 s 정지
    frames, cut_start, cut_end = trim_still(still_frames(path), 30, 0.5, 1.0, unit="rad")
    # 출발 직전 프레임(59) 앞 15프레임(0.5 s), 도착 프레임(89) 뒤 30프레임(1 s)을 남긴다
    assert (cut_start, cut_end) == (44, 60)
    assert frames[0][0] == 44 and frames[-1][0] == 119
    assert len(frames) == 76


def test_trim_still_uses_unit_and_action():
    path = [0.0] * 30 + [0.2] * 30
    deg = still_frames(path, unit="deg")
    frames, cut_start, _ = trim_still(deg, 30, 0.0, 0.0, unit="deg")
    assert cut_start == 29 and frames[0][0] == 29 and frames[-1][0] == 30
    # state 는 그대로인데 action(보낸 목표)이 먼저 움직이면 거기서부터 움직인 것으로 본다
    early = [(k, [0.0] * 4, [0.0 if k < 10 else 0.1] * 4, {}) for k in range(40)]
    _, cut_start, _ = trim_still(early, 30, 0.0, 0.0, unit="rad")
    assert cut_start == 9


def test_trim_still_leaves_still_or_empty_episodes():
    frames = still_frames([0.0] * 50)
    assert trim_still(frames, 30, 0.5, 1.0, unit="rad") == (frames, 0, 0)
    assert trim_still([], 30, 0.5, 1.0) == ([], 0, 0)
    tiny = still_frames([0.0] * 10 + [0.002] * 10)  # 0.3° 안 떨림은 움직임이 아니다
    assert trim_still(tiny, 30, 0.0, 0.0, unit="rad")[1:] == (0, 0)
