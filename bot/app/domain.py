"""봇이 다루는 값 (명세 6·7장)."""

from dataclasses import dataclass, field
from datetime import datetime

# 파트는 커밋 범위 값을 그대로 쓴다 (Docs/GIT_CONVENTION.md 4.3)
PARTS = ("base", "arm", "nav", "sensor", "ai", "api", "web", "sim", "repo")


class Status:
    RECEIVED = "RECEIVED"
    ALREADY_DONE = "ALREADY_DONE"
    IN_PROGRESS = "IN_PROGRESS"
    AWAITING_CONFIRM = "AWAITING_CONFIRM"
    CREATED = "CREATED"
    CANCELLED = "CANCELLED"
    MERGED = "MERGED"
    DONE = "DONE"
    FAILED = "FAILED"


class Verdict:
    DONE = "DONE"
    IN_PROGRESS = "IN_PROGRESS"
    NEW = "NEW"


@dataclass
class FixRequest:
    id: int
    requester: str
    requester_id: str
    channel_id: str
    raw_text: str
    status: str = Status.RECEIVED
    summary: str = ""
    part: str = ""
    assignee: str = ""
    description: str = ""
    risk_high: bool = False
    embedding: list[float] | None = None
    matched_key: str = ""
    jira_key: str = ""
    # ⑦에서 마지막으로 본 Jira 상태 분류 (new, indeterminate, done)
    jira_status: str = ""
    # 슬래시 명령의 응답 주소. 요청자에게만 보이는 메시지를 여기로 보낸다
    response_url: str = ""
    created_at: datetime | None = None


@dataclass(frozen=True)
class Candidate:
    """②에서 요청과 비교할 기존 항목 (Jira 이슈, GitLab MR, 이전 요청)."""

    source: str  # jira | gitlab | bot
    key: str  # PROJ-12, !34, #5
    title: str
    done: bool  # 완료·병합됨이면 True, 열려 있으면 False
    url: str = ""
    assignee: str = ""


@dataclass(frozen=True)
class Scored:
    candidate: Candidate
    score: float


@dataclass
class Analysis:
    summary: str
    part: str  # PARTS 중 하나, 모르면 ""
    description: str


@dataclass
class Judgement:
    verdict: str
    match: Candidate | None = None
    similar: list[Scored] = field(default_factory=list)
