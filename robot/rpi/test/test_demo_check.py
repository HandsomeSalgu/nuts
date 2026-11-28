"""robot/rpi/arm/demo_check.py (ACT v2 시연 녹화 검사, 위치 계획) 테스트. ROS 없이 돈다."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "arm"))
import demo_check as dc  # noqa: E402


def meta(duration=5.0, rates=None, notes="pos=A", outcome="success", task=dc.TASK):
    rates = rates or {"wrist": 29.6, "head": 29.6, "joints": 49.4, "target": 50.0}
    topics = dict(zip(dc.MIN_RATES, ("wrist", "head", "joints", "target"), strict=True))
    counts = {t: int(rates[k] * duration) for t, k in topics.items() if rates.get(k)}
    return {
        "duration": duration,
        "message_counts": counts,
        "notes": notes,
        "outcome": outcome,
        "task": task,
        "source": "real",
    }


def test_good_recording_passes():
    assert dc.check_episode(meta()) == []


def test_missing_head_camera():
    problems = dc.check_episode(meta(rates={"wrist": 29.6, "joints": 49.4, "target": 50.0}))
    assert any("머리 영상 없음" in p for p in problems)


def test_no_session_means_no_target():
    problems = dc.check_episode(meta(rates={"wrist": 29.6, "head": 29.6, "joints": 49.4}))
    assert any("관절 목표" in p for p in problems)


def test_slow_camera_and_bad_duration():
    slow = meta(rates={"wrist": 10.0, "head": 29.6, "joints": 49.4, "target": 50.0})
    assert any("손목 영상 초당" in p for p in dc.check_episode(slow))
    assert any("짧음" in p for p in dc.check_episode(meta(duration=0.3)))
    assert any("김" in p for p in dc.check_episode(meta(duration=90.0)))


def test_summary_line():
    line = dc.summary(meta(duration=2.0))
    assert line.startswith("2.0s ") and "머리 59" in line


def write(root, name, data):
    folder = root / name
    folder.mkdir()
    (folder / "episode.json").write_text(json.dumps(data), encoding="utf-8")


def test_count_done_only_good_successes(tmp_path):
    write(tmp_path, "e1", meta(notes="pos=A"))
    write(tmp_path, "e2", meta(notes="pos=a\n메모"))
    write(tmp_path, "e3", meta(notes="pos=B", outcome="failure"))
    write(tmp_path, "e4", meta(notes="pos=C", duration=0.2))  # 검사 불통과
    write(tmp_path, "e5", meta(notes="pos=D", task="fasten_bolt"))
    (tmp_path / "broken").mkdir()
    done = dc.count_done(str(tmp_path))
    assert done == {"A": 2, "B": 0, "C": 0, "D": 0, "E": 0}
    assert dc.count_done(str(tmp_path / "없음")) == {p: 0 for p in dc.POSITIONS}


def test_next_position_order():
    done = {p: 0 for p in dc.POSITIONS}
    assert dc.next_position(done) == "A"
    done["A"] = dc.PER_POSITION
    assert dc.next_position(done, "A") == "B"
    assert dc.next_position(done, "C") == "C"  # 사용자가 고른 위치가 덜 찼으면 그대로
    full = {p: dc.PER_POSITION for p in dc.POSITIONS}
    assert dc.next_position(full) is None
    assert dc.PER_POSITION * len(dc.POSITIONS) == 20
