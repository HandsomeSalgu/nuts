"""로봇 Pi 장치 이름 udev 규칙과 그 이름을 쓰는 기본값이 맞는지 본다.

규칙 문법 자체는 Pi 에서 `udevadm verify` 로 본다 (PC 의 Ubuntu 22.04 udevadm 에는 verify 가 없다).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
RULES = ROOT / "robot/rpi/udev/70-robot-devices.rules"
SERVO_BUS_DEFAULTS = (
    # (파일, 기본 포트를 잡는 정규식)
    (
        "robot/src/robot_moveit_config/launch/teleop_real.launch.py",
        r'"port",\s*default_value="([^"]+)"',
    ),
    (
        "robot/src/robot_moveit_config/config/mobile_manipulator_real.urdf.xacro",
        r'name="port" default="([^"]+)"',
    ),
    ("robot/src/robot_moveit_config/config/so101_real.ros2_control.xacro", r"port:=(\S+)"),
)


def rules() -> list[str]:
    lines = RULES.read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line.strip() and not line.lstrip().startswith("#")]


def symlink(rule: str) -> str:
    return re.search(r'SYMLINK\+="([^"]+)"', rule).group(1)


def test_names_from_hardware_doc():
    assert sorted(symlink(r) for r in rules()) == ["base_mcu", "head_camera", "lidar", "servo_bus"]


def test_serial_ports_chosen_by_serial_number_and_hidden_from_modemmanager():
    tty = [r for r in rules() if 'SUBSYSTEM=="tty"' in r]
    assert len(tty) == 3
    for rule in tty:
        assert re.search(r'ATTRS\{serial\}=="[^"]+"', rule), rule
        assert 'ENV{ID_MM_DEVICE_IGNORE}="1"' in rule, rule


def test_arm_defaults_open_the_servo_bus_name():
    for path, pattern in SERVO_BUS_DEFAULTS:
        match = re.search(pattern, (ROOT / path).read_text(encoding="utf-8"))
        assert match, path
        assert match.group(1) == "/dev/servo_bus", path


def test_no_numbered_follower_port_left_in_pi_scripts():
    scripts = sorted((ROOT / "robot/rpi/arm").glob("*.py"))
    assert scripts
    for script in scripts:
        assert "/dev/ttyACM" not in script.read_text(encoding="utf-8"), script.name
