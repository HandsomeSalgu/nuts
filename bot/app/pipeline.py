"""요청 처리 흐름 (명세 2장 ①~⑥). 외부 서비스는 생성자로 받아 테스트에서 가짜로 바꾼다."""

import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app import messages
from app.analyzer import Analyzer
from app.clients import GitLabClient, JiraClient, MattermostClient
from app.domain import Analysis, Candidate, FixRequest, Judgement, Scored, Status, Verdict
from app.embedding import Embedder, cosine
from app.owners import Owners
from app.safety import RISK_LABEL, is_safety_related
from app.store import RequestStore

log = logging.getLogger(__name__)

JIRA_KEY = re.compile(r"\[(PROJ-\d+)\]")
# 이전 요청 중 후보로 볼 상태 (취소·실패·접수 직후는 뺀다)
BOT_CANDIDATE_STATUS = {Status.AWAITING_CONFIRM, Status.CREATED, Status.MERGED, Status.DONE}
# 이슈를 만들지 않고 둔 확인 대기 요청은 이 기간까지만 "진행 중"으로 본다 (명세 3.1)
AWAITING_CONFIRM_WINDOW = timedelta(days=1)
# Jira 상태 분류 (명세 2장 ⑦)
JIRA_IN_PROGRESS = "indeterminate"
JIRA_DONE = "done"


class AnalyzeState(TypedDict, total=False):
    """정리(①)~확인(④) 그래프가 단계 사이에 넘기는 값."""

    request: FixRequest
    analysis: Analysis
    judgement: Judgement


def _route(state: AnalyzeState) -> str:
    """② 판정 결과로 다음 단계를 고른다 (명세 3.1 표)."""
    judgement = state["judgement"]
    if judgement.match and judgement.verdict == Verdict.DONE:
        return "already_done"
    if judgement.match and judgement.verdict == Verdict.IN_PROGRESS:
        return "in_progress"
    return "confirm"


@dataclass
class IssueSettings:
    issue_type: str
    label: str
    parent: str = ""


class Pipeline:
    def __init__(
        self,
        store: RequestStore,
        analyzer: Analyzer,
        embedder: Embedder,
        mattermost: MattermostClient,
        owners: Owners,
        actions: messages.Actions,
        issue: IssueSettings,
        jira: JiraClient | None = None,
        gitlab: GitLabClient | None = None,
    ):
        self.store = store
        self.analyzer = analyzer
        self.embedder = embedder
        self.mattermost = mattermost
        self.owners = owners
        self.actions = actions
        self.issue = issue
        self.jira = jira
        self.gitlab = gitlab
        self.graph = self._build_graph()

    # ① 정리 → ② 처리 여부 → ③ 담당자 → ④ 확인 버튼 (LangGraph, 명세 D-9)
    def analyze(self, request_id: int) -> None:
        request = self._get(request_id)
        self.graph.invoke({"request": request})
        self.store.save(request)

    def _build_graph(self):
        graph = StateGraph(AnalyzeState)
        graph.add_node("summarize", self._summarize)
        graph.add_node("judge", self._judge)
        graph.add_node("already_done", self._already_done)
        graph.add_node("in_progress", self._in_progress)
        graph.add_node("confirm", self._confirm)
        graph.add_edge(START, "summarize")
        graph.add_edge("summarize", "judge")
        graph.add_conditional_edges("judge", _route)
        for end in ("already_done", "in_progress", "confirm"):
            graph.add_edge(end, END)
        return graph.compile()

    def _summarize(self, state: "AnalyzeState") -> dict:
        request = state["request"]
        analysis = self.analyzer.analyze(request.raw_text)
        request.summary = analysis.summary
        request.part = analysis.part
        request.description = analysis.description
        request.risk_high = is_safety_related(request.raw_text)
        request.embedding = self.embedder.embed([analysis.summary])[0]
        return {"analysis": analysis}

    def _judge(self, state: "AnalyzeState") -> dict:
        scored = self._scored_candidates(state["request"])
        return {"judgement": self.analyzer.judge(state["analysis"], scored)}

    def _already_done(self, state: "AnalyzeState") -> dict:
        request, match = state["request"], state["judgement"].match
        request.status = Status.ALREADY_DONE
        request.matched_key = match.key
        self._reply(request, *messages.already_done(request, match, self.actions))
        return {}

    def _in_progress(self, state: "AnalyzeState") -> dict:
        request, match = state["request"], state["judgement"].match
        request.status = Status.IN_PROGRESS
        request.matched_key = match.key
        self._reply(request, *messages.in_progress(request, match, self.actions))
        return {}

    def _confirm(self, state: "AnalyzeState") -> dict:
        request, similar = state["request"], state["judgement"].similar
        request.description = messages.issue_description(request, similar)
        self._ask_confirm(request, similar)
        return {}

    def reopen(self, request_id: int) -> None:
        """이미 처리됨·진행 중으로 판정된 요청을 새 요청으로 다시 진행한다."""
        request = self._get(request_id)
        request.matched_key = ""
        self._ask_confirm(request, [])
        self.store.save(request)

    def change_part(self, request_id: int, part: str) -> tuple[str, list]:
        """파트를 바꾸고 바뀐 확인 메시지를 돌려준다 (버튼 응답으로 메시지를 고친다)."""
        request = self._get(request_id)
        request.part = part
        assignment = self.owners.resolve(part)
        request.assignee = assignment.owner.name
        self.store.save(request)
        return messages.confirm(request, assignment, [], self.actions)

    def cancel(self, request_id: int) -> None:
        request = self._get(request_id)
        request.status = Status.CANCELLED
        self.store.save(request)

    # ⑤ 이슈 생성
    def create_issue(self, request_id: int) -> None:
        request = self._get(request_id)
        if request.status != Status.AWAITING_CONFIRM:
            return
        if self.jira is None:
            log.warning("Jira 설정이 없어 이슈를 만들지 못함 (요청 %s)", request.id)
            self._reply(request, messages.jira_missing())
            return
        assignment = self.owners.resolve(request.part)
        labels = [self.issue.label] + ([RISK_LABEL] if request.risk_high else [])
        request.jira_key = self.jira.create_issue(
            summary=request.summary,
            description=request.description,
            issue_type=self.issue.issue_type,
            labels=labels,
            assignee_account_id=assignment.owner.jira_account_id,
            parent=self.issue.parent,
        )
        request.status = Status.CREATED
        request.jira_status = "new"
        self.store.save(request)
        url = self.jira.issue_url(request.jira_key)
        self.mattermost.announce(messages.created(request, url))

    def append_to_issue(self, request_id: int) -> None:
        request = self._get(request_id)
        if not request.matched_key.startswith("PROJ-"):
            return
        if self.jira is None:
            log.warning("Jira 설정이 없어 댓글을 달지 못함 (요청 %s)", request.id)
            self._reply(request, messages.jira_missing())
            return
        self.jira.add_comment(request.matched_key, f"{request.requester}: {request.raw_text}")
        self._reply(request, messages.appended(request.matched_key))

    # ⑥ MR 병합 알림
    def on_merged(self, title: str, mr_url: str) -> int:
        notified = 0
        for key in JIRA_KEY.findall(title):
            for request in self.store.by_jira_key(key):
                if request.status != Status.CREATED:
                    continue
                request.status = Status.MERGED
                self.store.save(request)
                self.mattermost.announce(messages.merged(request, mr_url))
                notified += 1
        return notified

    # ⑦ Jira 상태 추적
    def track_jira(self) -> int:
        """봇이 만든 이슈의 상태 분류가 바뀌었으면 알린다. 알린 수를 돌려준다."""
        if self.jira is None:
            return 0
        requests = self.store.tracked()
        if not requests:
            return 0
        categories = self.jira.status_categories(sorted({r.jira_key for r in requests}))
        notified = 0
        for request in requests:
            category = categories.get(request.jira_key, "")
            if not category or category == request.jira_status:
                continue
            request.jira_status = category
            url = self.jira.issue_url(request.jira_key)
            if category == JIRA_DONE:
                request.status = Status.DONE
                self.mattermost.announce(messages.jira_done(request, url))
                notified += 1
            elif category == JIRA_IN_PROGRESS and request.status == Status.CREATED:
                # MR 이 이미 병합됐으면(MERGED) 진행 시작은 늦은 소식이라 알리지 않는다
                self.mattermost.announce(messages.jira_started(request, url))
                notified += 1
            self.store.save(request)
        return notified

    def fail(self, request_id: int, reason: str) -> None:
        request = self.store.get(request_id)
        if request is None:
            return
        request.status = Status.FAILED
        self.store.save(request)
        self._reply(request, messages.failed(reason))

    def _ask_confirm(self, request: FixRequest, similar: list[Scored]) -> None:
        assignment = self.owners.resolve(request.part)
        request.assignee = assignment.owner.name
        request.status = Status.AWAITING_CONFIRM
        self._reply(request, *messages.confirm(request, assignment, similar, self.actions))

    def _scored_candidates(self, request: FixRequest) -> list[Scored]:
        assert request.embedding is not None
        external = self._external_candidates()
        scored = []
        if external:
            vectors = self.embedder.embed([c.title for c in external])
            pairs = zip(external, vectors, strict=True)
            scored = [Scored(c, cosine(request.embedding, v)) for c, v in pairs]
        for previous, score in self.store.similar(request.embedding, 5, exclude_id=request.id):
            if previous.status in BOT_CANDIDATE_STATUS and not _abandoned(previous):
                scored.append(Scored(self._bot_candidate(previous), score))
        return scored

    def _external_candidates(self) -> list[Candidate]:
        candidates: list[Candidate] = []
        # 한쪽이 실패해도 나머지 후보로 계속 판정한다
        for name, fetch in (
            ("jira", self.jira and self.jira.recent_issues),
            ("gitlab", self.gitlab and self.gitlab.recent_merge_requests),
        ):
            if not fetch:
                continue
            try:
                candidates.extend(fetch())
            except Exception:
                log.exception("%s 후보 조회 실패", name)
        return candidates

    def _bot_candidate(self, previous: FixRequest) -> Candidate:
        key = previous.jira_key or f"요청 #{previous.id}"
        url = self.jira.issue_url(previous.jira_key) if self.jira and previous.jira_key else ""
        return Candidate(
            source="jira" if previous.jira_key else "bot",
            key=key,
            title=previous.summary,
            done=previous.status in (Status.MERGED, Status.DONE),
            url=url,
            assignee=previous.assignee,
        )

    def _reply(self, request: FixRequest, message: str, attachments: list | None = None) -> None:
        self.mattermost.reply(request.response_url, message, attachments)

    def _get(self, request_id: int) -> FixRequest:
        request = self.store.get(request_id)
        if request is None:
            raise KeyError(f"요청 {request_id} 없음")
        return request


def _abandoned(request: FixRequest) -> bool:
    """이슈를 만들지 않고 오래 둔 확인 대기 요청. 이것 때문에 같은 요청이 계속 막히지 않게 한다."""
    if request.status != Status.AWAITING_CONFIRM or request.created_at is None:
        return False
    return datetime.now(UTC) - request.created_at > AWAITING_CONFIRM_WINDOW
