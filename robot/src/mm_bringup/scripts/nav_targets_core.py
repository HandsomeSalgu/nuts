"""이름 붙은 주행 목표 (ROS 없이 테스트한다). nav_target.py 가 쓴다.

서버의 NAVIGATE 는 좌표가 아니라 이름(`{equipmentId}.dock`, `home`)을 보낸다
(robot-server-protocol.md, 좌표는 로봇 지도에 있다 D-3).
이름 → 지도(map) 좌표를 지도 옆 파일에 둔다:

  # ~/maps/targets.yaml
  targets:
    home: {x: 0.0, y: 0.0, yaw: 0.0}
    eq-lin-01.dock: {x: 1.23, y: -0.45, yaw: 1.571}
"""

import math
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")  # home, eq-lin-01.dock (서버 ID 규칙: 소문자)


@dataclass(frozen=True)
class Target:
    x: float  # [m] map
    y: float  # [m] map
    yaw: float  # [rad] map, 왼쪽으로 돌면 +


def check_name(name: str) -> str:
    if not NAME.match(name):
        raise ValueError(f"목표 이름은 소문자·숫자·. _ - (예 home, eq-lin-01.dock): {name!r}")
    return name


def load(path: Path) -> dict[str, Target]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    targets = {}
    for name, t in (data.get("targets") or {}).items():
        values = (float(t["x"]), float(t["y"]), float(t["yaw"]))
        if not all(math.isfinite(v) for v in values):
            raise ValueError(f"{path}: {name} 의 값이 숫자가 아니다")
        targets[check_name(str(name))] = Target(*values)
    return targets


def save(path: Path, name: str, target: Target) -> dict[str, Target]:
    """name 을 더하거나 바꿔 쓰고 전체를 돌려준다. 다른 목표는 그대로 둔다."""
    targets = {**load(path), check_name(name): target}
    body = {
        "targets": {
            n: {"x": round(t.x, 3), "y": round(t.y, 3), "yaw": round(t.yaw, 3)}
            for n, t in sorted(targets.items())
        }
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "# 이름 → 지도(map) 좌표 [m, rad]. nav_target.py save 가 쓴다\n"
    path.write_text(
        text + yaml.safe_dump(body, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    return targets


def yaw_to_quaternion(yaw: float) -> tuple[float, float, float, float]:
    """(x, y, z, w)."""
    return 0.0, 0.0, math.sin(yaw / 2.0), math.cos(yaw / 2.0)


def quaternion_to_yaw(x: float, y: float, z: float, w: float) -> float:
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
