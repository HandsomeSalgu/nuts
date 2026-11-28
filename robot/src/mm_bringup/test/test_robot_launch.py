"""로봇 전체 launch·자동 시작 서비스가 다른 launch 와 맞는지 본다 (ROS 없이)."""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
LAUNCH = ROOT / "robot/src/mm_bringup/launch"
ROBOT = (LAUNCH / "robot.launch.py").read_text(encoding="utf-8")
BASE = (LAUNCH / "base.launch.py").read_text(encoding="utf-8")
ARM = (ROOT / "robot/src/robot_moveit_config/launch/teleop_real.launch.py").read_text(
    encoding="utf-8"
)
SERVICE = (ROOT / "robot/rpi/systemd/mm-robot.service").read_text(encoding="utf-8")


def declared(src: str) -> set[str]:
    return set(re.findall(r'DeclareLaunchArgument\(\s*"([a-z_]+)"', src))


def arm_args() -> dict:
    tree = ast.parse(ROBOT)
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "ARM_ARGS":
            return ast.literal_eval(node.value)
    raise AssertionError("ARM_ARGS 없음")


def test_arm_args_exist_in_arm_launch():
    args = arm_args()
    assert set(args) | {"mount"} <= declared(ARM)
    assert args["hardware"] == "real"
    # 부팅 때 토크를 켜지 않는 것은 hardware:=real input:=joint 일 때다 (팔 launch)
    assert args["input"] == "joint"


def test_base_args_exist_and_default_keeps_old_behaviour():
    assert {"description", "exit_on_bridge_error"} <= declared(BASE)
    # 차체만 띄울 때는 전처럼 브리지가 끝나면 launch 도 끝난다
    assert default(BASE, "exit_on_bridge_error") == "true"


def default(src: str, name: str) -> str:
    return re.search(rf'"{name}",\s*default_value="([^"]*)"', src).group(1)


def test_ports_are_explicit_and_includes_are_scoped():
    # 두 launch 가 같은 port 인자를 쓴다. 새면 차체 브리지가 팔 서보 버스를 연다
    assert arm_args()["port"] == default(ARM, "port") == "/dev/servo_bus"
    assert re.search(r'BASE_PORT = "([^"]+)"', ROBOT).group(1) == default(BASE, "port")
    assert '"port": BASE_PORT' in ROBOT
    assert "scoped=True" in ROBOT and ROBOT.count("_include(") == 3  # 정의 1 + 팔 1 + 차체 1


def test_robot_launch_keeps_running_when_base_bridge_dies():
    # 차체 때문에 팔 launch 까지 끝나면 들고 있던 팔이 힘을 잃는다
    assert '"exit_on_bridge_error": "false"' in ROBOT
    # 끄는 조건은 launch 때 본다 (종료 이벤트 때는 include 범위가 이미 닫혀 인자가 없다)
    assert 'condition=IfCondition(LaunchConfiguration("exit_on_bridge_error"))' in BASE
    # 모델 TF 는 하나만: 팔 launch 가 내면 차체 launch 는 내지 않는다
    assert '"description": "false" if arm else "true"' in ROBOT


def test_service_starts_robot_launch_from_deployed_workspace():
    exec_start = re.search(r"^ExecStart=(.+)$", SERVICE, re.M).group(1)
    assert "mm/current/robot/rpi/mm_env.sh" in exec_start
    assert "exec ros2 launch mm_bringup robot.launch.py" in exec_start


def test_service_stops_like_ctrl_c_and_restarts_only_on_failure():
    # SIGINT 여야 base_bridge 가 0 명령·DISABLE 을 보내고 ros2_control 이 토크를 끈다
    assert re.search(r"^KillSignal=SIGINT$", SERVICE, re.M)
    assert re.search(r"^Restart=on-failure$", SERVICE, re.M)
    assert re.search(r"^WantedBy=default.target$", SERVICE, re.M)  # 사용자 서비스


def test_service_reads_secret_from_home_not_repo():
    assert re.search(r"^EnvironmentFile=-%h/\.config/mm/robot\.env$", SERVICE, re.M)
    assert not re.search(r"^Environment=.*PASSWORD", SERVICE, re.M)
