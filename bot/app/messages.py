"""Mattermost 로 보내는 메시지와 버튼 (명세 2장 ②~⑥)."""

from typing import Any

from app.domain import PARTS, Candidate, FixRequest, Scored
from app.owners import Assignment

PART_NAMES = {
    "base": "차체·구동",
    "arm": "로봇 팔",
    "nav": "자율주행",
    "sensor": "센서",
    "ai": "학습·추론",
    "api": "백엔드",
    "web": "관제 화면",
    "sim": "시뮬레이션",
    "repo": "저장소·인프라",
}


class Actions:
    """버튼. 누르면 Mattermost 가 {public_url}/actions 로 context 를 보낸다."""

    def __init__(self, public_url: str, secret: str):
        self.url = f"{public_url}/actions"
        self.secret = secret

    def button(self, name: str, action: str, request_id: int, style: str = "default") -> dict:
        return {
            "id": action.replace("_", ""),
            "name": name,
            "style": style,
            "integration": {"url": self.url, "context": self._context(action, request_id)},
        }

    def part_select(self, request_id: int) -> dict:
        return {
            "id": "changepart",
            "name": "파트 바꾸기",
            "type": "select",
            "options": [{"text": f"{p} ({PART_NAMES[p]})", "value": p} for p in PARTS],
            "integration": {"url": self.url, "context": self._context("change_part", request_id)},
        }

    def _context(self, action: str, request_id: int) -> dict[str, Any]:
        return {"action": action, "request_id": request_id, "secret": self.secret}


def link(candidate: Candidate) -> str:
    return (
        f"[{candidate.key}]({candidate.url}) {candidate.title}" if candidate.url else candidate.key
    )


def received(text: str) -> str:
    return f"접수했습니다: {text}\n이미 처리된 요청인지 확인하고 있어요."


def already_done(request: FixRequest, match: Candidate, actions: Actions) -> tuple[str, list]:
    message = f"이미 반영된 것 같아요: {link(match)}"
    buttons = [actions.button("여전히 문제가 있어요", "reopen", request.id)]
    return message, [{"text": "다른 문제라면 아래 버튼으로 새로 요청하세요.", "actions": buttons}]


def in_progress(request: FixRequest, match: Candidate, actions: Actions) -> tuple[str, list]:
    owner = f" (담당 {match.assignee})" if match.assignee else ""
    message = f"이미 진행 중인 작업이 있어요: {link(match)}{owner}"
    buttons = [
        actions.button("새로 만들기", "reopen", request.id),
        actions.button("취소", "cancel", request.id),
    ]
    if match.source == "jira":
        buttons.insert(0, actions.button("이 이슈에 덧붙이기", "append", request.id, "primary"))
    return message, [{"actions": buttons}]


def confirm(
    request: FixRequest, assignment: Assignment, similar: list[Scored], actions: Actions
) -> tuple[str, list]:
    part = f"{request.part} ({PART_NAMES[request.part]})" if request.part else "미정"
    owner = assignment.owner.name + (" — 파트 담당 미정, PM 배정" if assignment.undecided else "")
    fields = [
        {"short": True, "title": "파트", "value": part},
        {"short": True, "title": "담당자", "value": owner},
    ]
    if request.risk_high:
        fields.append(
            {"short": False, "title": "위험도", "value": "높음: 안전 코드 관련, 리뷰 2인"}
        )
    if similar:
        value = "\n".join(f"- {link(s.candidate)}" for s in similar)
        fields.append({"short": False, "title": "비슷한 항목", "value": value})
    buttons = [
        actions.button("이슈 만들기", "create", request.id, "primary"),
        actions.part_select(request.id),
        actions.button("취소", "cancel", request.id),
    ]
    attachment = {"title": request.summary, "fields": fields, "actions": buttons}
    return "새 요청으로 보여요. 내용을 확인하고 이슈를 만들어 주세요.", [attachment]


def created(request: FixRequest, url: str) -> str:
    return (
        f"@{request.requester} 님의 수정 요청을 이슈로 만들었어요: [{request.jira_key}]({url}) "
        f"{request.summary} (담당 {request.assignee})"
    )


def jira_started(request: FixRequest, url: str) -> str:
    return (
        f"@{request.requester} 요청하신 [{request.jira_key}]({url}) 작업이 시작됐어요 "
        f"(담당 {request.assignee})"
    )


def jira_done(request: FixRequest, url: str) -> str:
    return (
        f"@{request.requester} 요청하신 [{request.jira_key}]({url}) 가 완료됐어요: "
        f"{request.summary}"
    )


def appended(match_key: str) -> str:
    return f"{match_key} 에 요청 내용을 댓글로 덧붙였어요."


def merged(request: FixRequest, mr_url: str) -> str:
    return f"@{request.requester} 요청하신 {request.jira_key} 가 반영됐어요: {mr_url}"


def jira_missing() -> str:
    return "Jira 설정이 없어 이슈를 만들 수 없어요. 인프라 담당에게 알려 주세요."


def failed(reason: str) -> str:
    return (
        f"요청을 처리하지 못했어요 ({reason}). 잠시 뒤 다시 시도하거나 인프라 담당에게 알려 주세요."
    )


def issue_description(request: FixRequest, similar: list[Scored]) -> str:
    lines = [
        request.description,
        "",
        f"요청자: {request.requester} (Mattermost 수정 요청 봇)",
    ]
    if similar:
        lines.append("비슷한 항목: " + ", ".join(s.candidate.key for s in similar))
    return "\n".join(lines)
