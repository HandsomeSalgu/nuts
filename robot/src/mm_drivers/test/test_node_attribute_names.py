"""rclpy Node 의 읽기 전용 속성을 노드 클래스가 덮어쓰지 않는지 (ROS 없이, 파일을 읽어서 본다).

base_teleop_key.py 가 `self.services = {...}` 로 Jazzy 에서 시작하자마자 죽었다
(AttributeError: property 'services' of 'TeleopKey' object has no setter, 2026-11-17 실물).
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2]  # robot/src
# rclpy.node.Node 의 property (Jazzy). 대입하면 AttributeError
RESERVED = {
    "publishers",
    "subscriptions",
    "clients",
    "services",
    "timers",
    "guards",
    "waitables",
    "executor",
    "context",
    "default_callback_group",
    "handle",
}


def _is_node_class(cls: ast.ClassDef) -> bool:
    for base in cls.bases:
        name = base.id if isinstance(base, ast.Name) else getattr(base, "attr", "")
        if name in ("Node", "LifecycleNode"):
            return True
    return False


def _self_targets(cls: ast.ClassDef):
    for node in ast.walk(cls):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
            targets = [node.target]
        for target in targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
            ):
                yield target.attr, node.lineno


def test_node_classes_do_not_assign_rclpy_properties():
    found = []
    for path in sorted(SRC.rglob("*.py")):
        if "test" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
            if not _is_node_class(cls):
                continue
            for attr, line in _self_targets(cls):
                if attr in RESERVED:
                    found.append(f"{path.relative_to(SRC)}:{line} self.{attr}")
    assert found == []


def test_check_sees_node_classes():
    # 검사가 노드 파일을 실제로 읽는지 (경로가 틀려 아무것도 안 보면 늘 통과하므로)
    names = [p.name for p in SRC.rglob("base_teleop_key.py")]
    assert names == ["base_teleop_key.py"]
