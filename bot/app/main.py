"""수정 요청 봇 API (Docs/spec/fix-request-bot.md).

Caddy 가 /bot/* 요청을 /bot 을 뗀 경로로 넘긴다. 예: /bot/commands → /commands
오래 걸리는 일(검색, Jira)은 큐에 넣고 워커(app.worker)가 처리한다.
"""

import hmac
from typing import Annotated, Any

from fastapi import Body, Depends, FastAPI, Form, Header, HTTPException

from app import messages
from app.config import Settings, get_settings
from app.services import Services, get_services

USAGE = "사용법: `/fix 수정 요청 내용` (예: `/fix 관제 화면에서 작업 시작 버튼이 안 눌림`)"

app = FastAPI(title="a201-bot")

SettingsDep = Annotated[Settings, Depends(get_settings)]
ServicesDep = Annotated[Services, Depends(get_services)]


def ephemeral(text: str) -> dict[str, str]:
    """명령을 입력한 사람에게만 보이는 응답."""
    return {"response_type": "ephemeral", "text": text}


def require(secret: str, given: str, name: str) -> None:
    if not secret:
        raise HTTPException(status_code=503, detail=f"{name} 이 설정되지 않음")
    if not hmac.compare_digest(given, secret):
        raise HTTPException(status_code=401, detail="invalid token")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "UP"}


@app.post("/commands")
def receive_command(
    token: Annotated[str, Form()],
    user_name: Annotated[str, Form()],
    user_id: Annotated[str, Form()],
    channel_id: Annotated[str, Form()],
    settings: SettingsDep,
    services: ServicesDep,
    text: Annotated[str, Form()] = "",
    response_url: Annotated[str, Form()] = "",
) -> dict[str, str]:
    """Mattermost 슬래시 명령. 몇 초 안에 응답해야 하므로 접수만 하고 바로 답한다.

    워커는 결과를 response_url 로 보낸다 (명세 5.1).
    다른 곳으로 보내게 만들 수 없도록 주소가 Mattermost 인지 확인한다.
    """
    require(settings.command_token, token, "MATTERMOST_COMMAND_TOKEN")
    if settings.mattermost_url and not response_url.startswith(settings.mattermost_url + "/"):
        raise HTTPException(status_code=400, detail="response_url 이 Mattermost 주소가 아님")
    request_text = text.strip()
    if not request_text:
        return ephemeral(USAGE)

    request = services.pipeline.store.create(
        user_name, user_id, channel_id, request_text, response_url
    )
    services.queue.push({"type": "analyze", "request_id": request.id})
    return ephemeral(messages.received(request_text))


@app.post("/actions")
def receive_action(
    payload: Annotated[dict[str, Any], Body()],
    settings: SettingsDep,
    services: ServicesDep,
) -> dict[str, Any]:
    """메시지 버튼. 응답의 update 로 버튼이 달린 메시지를 바꾼다."""
    context = payload.get("context") or {}
    require(settings.action_secret, str(context.get("secret", "")), "BOT_ACTION_SECRET")
    action, request_id = context.get("action"), int(context["request_id"])
    pipeline = services.pipeline

    if action == "change_part":
        message, attachments = pipeline.change_part(request_id, context["selected_option"])
        return {"update": {"message": message, "props": {"attachments": attachments}}}
    if action == "cancel":
        pipeline.cancel(request_id)
        return update("취소했어요.")
    jobs = {
        "create": "이슈를 만들고 있어요…",
        "append": "기존 이슈에 덧붙이고 있어요…",
        "reopen": "새 요청으로 다시 확인할게요…",
    }
    if action not in jobs:
        raise HTTPException(status_code=400, detail=f"unknown action: {action}")
    services.queue.push({"type": action, "request_id": request_id})
    return update(jobs[action])


@app.post("/gitlab")
def receive_gitlab(
    payload: Annotated[dict[str, Any], Body()],
    settings: SettingsDep,
    services: ServicesDep,
    x_gitlab_token: Annotated[str, Header()] = "",
) -> dict[str, str]:
    """GitLab Merge request 웹훅. develop 에 병합된 MR 만 요청자 알림 작업으로 넘긴다."""
    require(settings.gitlab_webhook_secret, x_gitlab_token, "GITLAB_WEBHOOK_SECRET")
    mr = payload.get("object_attributes") or {}
    is_merge = payload.get("object_kind") == "merge_request" and mr.get("action") == "merge"
    if is_merge and mr.get("target_branch") == "develop":
        services.queue.push({"type": "merged", "title": mr["title"], "url": mr["url"]})
        return {"status": "queued"}
    return {"status": "ignored"}


def update(message: str) -> dict[str, Any]:
    # 버튼을 없애고 문장만 남긴다
    return {"update": {"message": message, "props": {"attachments": []}}}
