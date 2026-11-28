"""실물 Nav2 설정·행동 트리·주행 목표 도구 검사 (ROS 없이)."""

import math
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[4]
BRINGUP = ROOT / "robot/src/mm_bringup"
NAV = yaml.safe_load((BRINGUP / "config/nav2.yaml").read_text(encoding="utf-8"))
sys.path.insert(0, str(BRINGUP / "scripts"))
sys.path.insert(0, str(ROOT / "robot/src/mm_drivers/nodes"))

import d2_core  # noqa: E402
from nav_targets_core import (  # noqa: E402
    Target,
    check_name,
    load,
    quaternion_to_yaw,
    save,
    yaw_to_quaternion,
)


def p(node: str) -> dict:
    return NAV[node]["ros__parameters"]


def costmap(name: str) -> dict:
    return NAV[name][name]["ros__parameters"]


def polygon(text: str) -> list[tuple[float, float]]:
    return [tuple(pt) for pt in yaml.safe_load(text)]


def test_launch_starts_exactly_the_configured_servers():
    launch = (BRINGUP / "launch/nav.launch.py").read_text(encoding="utf-8")
    names = re.findall(r'"(\w+)",?\n', launch.split("NAVIGATION = [")[1].split("]")[0])
    assert set(names) | {"map_server", "amcl"} <= set(NAV)
    assert "docking_server" not in launch and "route_server" not in launch


def test_wheel_odometry_and_frames():
    for node in ("bt_navigator", "controller_server", "velocity_smoother"):
        assert p(node)["odom_topic"] == "/odom/wheel", node
    assert p("amcl")["base_frame_id"] == "base_footprint"
    assert costmap("local_costmap")["global_frame"] == "odom"
    assert costmap("global_costmap")["global_frame"] == "map"


def test_no_reversing_anywhere():
    # LiDAR 가 앞 120° 만 본다 (-50 계획): 후진 경로를 세 겹으로 막는다
    assert p("velocity_smoother")["min_velocity"][0] == 0.0
    assert p("controller_server")["FollowPath"]["allow_reversing"] is False
    assert set(p("behavior_server")["behavior_plugins"]) == {"spin", "wait"}
    tree = ET.parse(BRINGUP / "config/bt/navigate_no_backup.xml")
    tags = {el.tag for el in tree.iter()}
    assert "BackUp" not in tags and "DriveOnHeading" not in tags
    assert {"ComputePathToPose", "FollowPath", "Spin", "Wait", "ClearEntireCostmap"} <= tags


def test_cmd_vel_chain_ends_at_collision_monitor():
    launch = (BRINGUP / "launch/nav.launch.py").read_text(encoding="utf-8")
    assert launch.count("remappings=to_nav") == 3  # controller, behavior, velocity_smoother
    cm = p("collision_monitor")
    assert (cm["cmd_vel_in_topic"], cm["cmd_vel_out_topic"]) == ("cmd_vel_smoothed", "cmd_vel")
    assert cm["source_timeout"] <= 1.0  # /scan 이 끊기면 멈춘다


def test_collision_zones_start_in_front_of_the_body():
    cm = p("collision_monitor")
    front = 0.155
    stop = polygon(cm["PolygonStop"]["points"])
    slow = polygon(cm["PolygonSlow"]["points"])
    assert cm["PolygonStop"]["action_type"] == "stop"
    assert cm["PolygonSlow"]["action_type"] == "slowdown"
    assert max(x for x, _ in stop) == pytest.approx(front + 0.15)
    assert max(x for x, _ in slow) == pytest.approx(front + 0.40)
    assert max(x for x, _ in slow) > max(x for x, _ in stop)
    assert "⚠️" in (BRINGUP / "config/nav2.yaml").read_text(encoding="utf-8")


def test_footprint_covers_cad_collision_boxes():
    xacro = (ROOT / "robot/src/robot_description/urdf/base_collision.xacro").read_text(
        encoding="utf-8"
    )
    xs, ys = [], []
    for xyz, size in re.findall(r'xyz="([-\d.e ]+)".*?size="([-\d.e ]+)"', xacro, re.S):
        x, y, _ = map(float, xyz.split())
        sx, sy, _ = map(float, size.split())
        xs += [x - sx / 2, x + sx / 2]
        ys += [y - sy / 2, y + sy / 2]
    for name in ("local_costmap", "global_costmap"):
        fp = polygon(costmap(name)["footprint"])
        assert min(x for x, _ in fp) <= min(xs) and max(x for x, _ in fp) >= max(xs), name
        assert min(y for _, y in fp) <= min(ys) and max(y for _, y in fp) >= max(ys), name


def test_laser_ranges_follow_d2_driver():
    assert p("amcl")["laser_min_range"] == d2_core.MIN_RANGE_2D
    assert p("amcl")["laser_max_range"] == d2_core.MAX_RANGE_2D
    for name in ("local_costmap", "global_costmap"):
        scan = costmap(name)["obstacle_layer"]["scan"]
        assert scan["obstacle_min_range"] == d2_core.MIN_RANGE_2D
        assert scan["obstacle_max_range"] <= d2_core.MAX_RANGE_2D


def test_targets_roundtrip_and_keep_others(tmp_path):
    path = tmp_path / "maps" / "targets.yaml"
    assert load(path) == {}
    save(path, "home", Target(0.0, 0.0, 0.0))
    save(path, "eq-lin-01.dock", Target(1.2345, -0.5, 1.5708))
    save(path, "home", Target(0.1, 0.2, -3.0))  # 같은 이름은 바꿔 쓴다
    targets = load(path)
    assert set(targets) == {"home", "eq-lin-01.dock"}
    assert targets["home"] == Target(0.1, 0.2, -3.0)
    assert targets["eq-lin-01.dock"].x == pytest.approx(1.2345, abs=1e-3)  # 소수 셋째 자리로 저장


@pytest.mark.parametrize("bad", ["", "Home", "eq lin", "../x", "a" * 65])
def test_target_names_follow_server_ids(bad):
    with pytest.raises(ValueError):
        check_name(bad)


def test_target_file_with_bad_number_is_rejected(tmp_path):
    path = tmp_path / "targets.yaml"
    path.write_text("targets:\n  home: {x: .nan, y: 0, yaw: 0}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load(path)


@pytest.mark.parametrize("yaw", [0.0, 1.0, -2.5, math.pi - 1e-6])
def test_yaw_quaternion_roundtrip(yaw):
    assert quaternion_to_yaw(*yaw_to_quaternion(yaw)) == pytest.approx(yaw)
