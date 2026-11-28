"""테스트용 가짜 외부 서비스. 실제 네트워크·모델·DB 없이 처리 흐름을 시험한다."""

import zlib
from pathlib import Path

from app import messages
from app.analyzer import RuleBasedAnalyzer
from app.domain import Candidate
from app.jobs import MemoryQueue
from app.owners import Owners
from app.pipeline import IssueSettings, Pipeline
from app.services import Services
from app.store import MemoryStore

OWNERS_FILE = Path(__file__).resolve().parents[1] / "owners.yaml"
SECRET = "action-secret"


class FakeEmbedder:
    """글자 2개씩 묶어 해시한 벡터. 같은 문장은 유사도 1, 다른 문장은 낮다."""

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            vector = [0.0] * 64
            for i in range(len(text) - 1):
                vector[zlib.crc32(text[i : i + 2].encode()) % 64] += 1.0
            vectors.append(vector)
        return vectors


class FakeMattermost:
    def __init__(self) -> None:
        self.replies: list[tuple[str, str, list | None]] = []
        self.announcements: list[str] = []

    def reply(self, response_url: str, message: str, attachments: list | None = None) -> None:
        self.replies.append((response_url, message, attachments))

    def announce(self, message: str) -> None:
        self.announcements.append(message)


class FakeJira:
    def __init__(self, issues: list[Candidate] | None = None, fail: bool = False) -> None:
        self.issues = issues or []
        self.fail = fail
        self.created: list[dict] = []
        self.comments: list[tuple[str, str]] = []
        # 이슈 번호 → 상태 분류 (new, indeterminate, done)
        self.categories: dict[str, str] = {}
        self.category_queries: list[list[str]] = []

    def recent_issues(self) -> list[Candidate]:
        if self.fail:
            raise RuntimeError("jira down")
        return self.issues

    def create_issue(self, **fields) -> str:
        self.created.append(fields)
        return f"PROJ-{900 + len(self.created)}"

    def status_categories(self, keys: list[str]) -> dict[str, str]:
        self.category_queries.append(keys)
        return {key: self.categories[key] for key in keys if key in self.categories}

    def add_comment(self, key: str, body: str) -> None:
        self.comments.append((key, body))

    def issue_url(self, key: str) -> str:
        return f"https://jira.example/browse/{key}"


class FakeGitLab:
    def __init__(self, mrs: list[Candidate] | None = None) -> None:
        self.mrs = mrs or []

    def recent_merge_requests(self) -> list[Candidate]:
        return self.mrs


def make_pipeline(jira: FakeJira | None = None, gitlab: FakeGitLab | None = None) -> Pipeline:
    return Pipeline(
        store=MemoryStore(),
        analyzer=RuleBasedAnalyzer(),
        embedder=FakeEmbedder(),
        mattermost=FakeMattermost(),
        owners=Owners.load(OWNERS_FILE),
        actions=messages.Actions("https://bot.example", SECRET),
        issue=IssueSettings(issue_type="작업", label="bot"),
        jira=jira if jira is not None else FakeJira(),
        gitlab=gitlab if gitlab is not None else FakeGitLab(),
    )


def make_services(pipeline: Pipeline | None = None) -> Services:
    return Services(pipeline=pipeline or make_pipeline(), queue=MemoryQueue())
