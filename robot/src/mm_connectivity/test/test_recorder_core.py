"""recorder_core 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q`."""

import os
import sys
from datetime import UTC, datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

from recorder_core import (  # noqa: E402
    Episode,
    make_episode_id,
    resolve_topics,
    subscribe_reliable,
    validate_start,
)


def test_episode_id_is_utc_and_folder_safe():
    kst = datetime(2026, 11, 2, 21, 5, 9, tzinfo=timezone(timedelta(hours=9)))
    assert make_episode_id(kst, "sim", " fasten bolt/M6 ") == "20261102T120509Z_sim_fasten_bolt_M6"
    assert make_episode_id(datetime(2026, 1, 1, tzinfo=UTC), "real", "  ").endswith("_real_task")


def test_resolve_topics_splits_found_missing_ambiguous():
    graph = [("/a", ["std_msgs/msg/String"]), ("/b", ["x/msg/A", "y/msg/B"])]
    found, missing, ambiguous = resolve_topics(["/a", "/b", "/c"], graph)
    assert found == {"/a": "std_msgs/msg/String"}
    assert missing == ["/c"] and ambiguous == ["/b"]


def test_reliable_only_when_every_publisher_is_reliable():
    assert subscribe_reliable([True, True])
    assert not subscribe_reliable([True, False])
    assert not subscribe_reliable([])


def test_validate_start():
    assert validate_start("t", "", "sim") == ("train", "")
    assert validate_start("t", "eval", "real") == ("eval", "")
    assert "task" in validate_start(" ", "", "sim")[1]
    assert "split" in validate_start("t", "test", "sim")[1]
    assert "source" in validate_start("t", "", "gazebo")[1]


def test_episode_finish_metadata():
    ep = Episode("id", "/p", "sim", "t", "train", "kim", "first", {"/a": "T", "/b": "T"}, 1_000)
    ep.add("/a")
    ep.add("/a")
    meta = ep.finish(1, "dropped bolt", 2_500_000_000)
    assert meta["outcome"] == "failure"
    assert meta["notes"] == "first\ndropped bolt"
    assert meta["message_counts"] == {"/a": 2, "/b": 0}
    assert abs(meta["duration"] - 2.499999) < 1e-6
    assert meta["source"] == "sim" and meta["split"] == "train"


def test_stop_time_never_before_last_message():
    """종료 때 시뮬 시계가 0 으로 읽혀도 길이가 음수가 되지 않는다 (11/02 -104.6 s 기록)."""
    ep = Episode("id", "/p", "sim", "t", "train", "", "", {"/a": "T"}, 104_000_000_000)
    ep.add("/a", 110_000_000_000)
    meta = ep.finish(1, "", 66_666_666)
    assert meta["stop_ns"] == 110_000_000_000 and meta["duration"] == 6.0
