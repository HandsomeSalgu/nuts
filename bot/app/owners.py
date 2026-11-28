"""파트 → 담당자 (명세 3.2). 표는 owners.yaml 에 둔다."""

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Owner:
    name: str
    jira_account_id: str = ""


@dataclass(frozen=True)
class Assignment:
    owner: Owner
    undecided: bool  # 파트 담당이 정해지지 않아 기본 담당자에게 간 경우


class Owners:
    def __init__(self, by_part: dict[str, Owner | None], default: Owner):
        self._by_part = by_part
        self._default = default

    @classmethod
    def load(cls, path: str | Path) -> "Owners":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        by_part = {part: Owner(**owner) if owner else None for part, owner in data["parts"].items()}
        return cls(by_part, Owner(**data["default"]))

    def resolve(self, part: str) -> Assignment:
        owner = self._by_part.get(part)
        if owner is None:
            return Assignment(self._default, undecided=True)
        return Assignment(owner, undecided=False)
