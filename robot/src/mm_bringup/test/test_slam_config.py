"""실물 SLAM 설정이 드라이버·배포와 맞는지 본다 (ROS 없이)."""

import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[4]
CONFIG = ROOT / "robot/src/mm_bringup/config"


def params(name: str) -> dict:
    return yaml.safe_load((CONFIG / name).read_text(encoding="utf-8"))["slam_toolbox"][
        "ros__parameters"
    ]


def driver_default(name: str) -> float:
    # d2_driver 는 기본값을 d2_core 상수로 선언한다: declare_parameter("range_min", MIN_RANGE_2D)
    nodes = ROOT / "robot/src/mm_drivers/nodes"
    src = (nodes / "d2_driver.py").read_text(encoding="utf-8")
    const = re.search(rf'declare_parameter\("{name}", ([A-Z0-9_]+)\)', src).group(1)
    sys.path.insert(0, str(nodes))
    import d2_core

    return float(getattr(d2_core, const))


def test_frames_and_topic_follow_rep105_and_driver():
    p = params("slam.yaml")
    assert (p["map_frame"], p["odom_frame"], p["base_frame"]) == ("map", "odom", "base_footprint")
    assert p["scan_topic"] == "/scan"
    assert p["mode"] == "mapping"


def test_laser_range_matches_driver_defaults():
    p = params("slam.yaml")
    assert p["min_laser_range"] == driver_default("range_min")
    assert p["max_laser_range"] == driver_default("range_max")


def test_no_odom_overlay_only_drops_travel_thresholds():
    base, overlay = params("slam.yaml"), params("slam_no_odom.yaml")
    assert overlay == {"minimum_travel_distance": 0.0, "minimum_travel_heading": 0.0}
    assert set(overlay) <= set(base)  # 이름이 틀리면 겹쳐도 아무 일이 없다


def test_deploy_builds_bringup():
    deploy = (ROOT / "robot/rpi/deploy.sh").read_text(encoding="utf-8")
    assert re.search(r"--packages-up-to [^\n]*\bmm_bringup\b", deploy)


def test_launch_packages_are_exec_depends():
    # launch 가 띄우는 패키지는 exec_depend 로 적는다
    # (rosdep 으로 Pi 에 깔 목록, 예: foxglove_bridge)
    bringup = ROOT / "robot/src/mm_bringup"
    launch = "".join(f.read_text(encoding="utf-8") for f in (bringup / "launch").glob("*.py"))
    used = set(re.findall(r'package="([a-z0-9_]+)"', launch))
    used |= set(re.findall(r'get_package_share_directory\("([a-z0-9_]+)"\)', launch))
    package = (bringup / "package.xml").read_text(encoding="utf-8")
    depends = set(re.findall(r"<exec_depend>([a-z0-9_]+)</exec_depend>", package))
    assert "foxglove_bridge" in used
    assert used - {"mm_bringup"} <= depends


def test_base_config_names_real_mcu_parameters():
    # config/base.yaml 의 mcu.* 는 base_bridge 가 BASE_CONFIG 로 보내는 이름이어야 한다
    # (틀린 이름은 조용히 무시된다)
    sys.path.insert(0, str(ROOT / "robot/src/mm_drivers/nodes"))
    import mcu_messages

    names = {
        n[len("BASE_CONFIG_PARAM_") :].lower()
        for n in vars(mcu_messages)
        if n.startswith("BASE_CONFIG_PARAM_")
    }
    base = yaml.safe_load((CONFIG / "base.yaml").read_text(encoding="utf-8"))
    params = base["base_bridge"]["ros__parameters"]
    assert set(params["mcu"]) <= names
    assert params["port"] == "/dev/base_mcu"
