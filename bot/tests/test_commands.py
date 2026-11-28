import pytest
from app.config import Settings, get_settings
from app.main import app
from app.services import get_services
from fastapi.testclient import TestClient

from tests.fakes import SECRET, make_services

TOKEN = "test-token"
MM_URL = "https://mm.example"
RESPONSE_URL = f"{MM_URL}/hooks/commands/abc"
GITLAB_SECRET = "gitlab-secret"


@pytest.fixture
def services():
    return make_services()


@pytest.fixture
def client(services):
    settings = Settings(
        command_token=TOKEN,
        action_secret=SECRET,
        gitlab_webhook_secret=GITLAB_SECRET,
        mattermost_url=MM_URL,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_services] = lambda: services
    yield TestClient(app)
    app.dependency_overrides.clear()


def command(client: TestClient, text: str, token: str = TOKEN, response_url: str = RESPONSE_URL):
    # Mattermost 는 슬래시 명령을 form 으로 보낸다 (그 밖의 필드는 봇이 쓰지 않으면 무시된다)
    return client.post(
        "/commands",
        data={
            "token": token,
            "user_name": "minyoung",
            "user_id": "u1",
            "channel_id": "ch1",
            "command": "/fix",
            "text": text,
            "response_url": response_url,
        },
    )


def action(client: TestClient, name: str, request_id: int, secret: str = SECRET, **extra):
    context = {"action": name, "request_id": request_id, "secret": secret, **extra}
    return client.post("/actions", json={"user_id": "u1", "context": context})


def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "UP"}


def test_command_is_saved_and_queued(client, services):
    response = command(client, "  작업 시작 버튼이 안 눌림  ")

    assert response.status_code == 200
    assert response.json()["text"].startswith("접수했습니다: 작업 시작 버튼이 안 눌림")
    assert services.pipeline.store.get(1).raw_text == "작업 시작 버튼이 안 눌림"
    assert services.pipeline.store.get(1).response_url == RESPONSE_URL
    assert list(services.queue.jobs) == [{"type": "analyze", "request_id": 1}]


def test_empty_command_shows_usage(client, services):
    response = command(client, "   ")

    assert response.json()["text"].startswith("사용법")
    assert not services.queue.jobs


def test_response_url_outside_mattermost_is_rejected(client, services):
    response = command(client, "요청", response_url="https://evil.example/hooks/x")

    assert response.status_code == 400
    assert not services.queue.jobs


def test_wrong_token_is_rejected(client):
    assert command(client, "요청", token="wrong").status_code == 401


def test_missing_token_setting_is_rejected(services):
    app.dependency_overrides[get_settings] = lambda: Settings()
    app.dependency_overrides[get_services] = lambda: services
    try:
        response = command(TestClient(app), "요청", token="anything")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503


def test_create_button_is_queued(client, services):
    response = action(client, "create", 7)

    assert response.status_code == 200
    assert response.json()["update"]["props"]["attachments"] == []
    assert list(services.queue.jobs) == [{"type": "create", "request_id": 7}]


def test_action_with_wrong_secret_is_rejected(client, services):
    assert action(client, "create", 7, secret="wrong").status_code == 401
    assert not services.queue.jobs


def test_cancel_and_change_part_are_handled_immediately(client, services):
    command(client, "관제 화면 버튼 오류")
    services.pipeline.analyze(1)

    changed = action(client, "change_part", 1, selected_option="api")
    assert changed.status_code == 200
    assert services.pipeline.store.get(1).part == "api"

    cancelled = action(client, "cancel", 1)
    assert cancelled.json()["update"]["message"] == "취소했어요."
    assert services.pipeline.store.get(1).status == "CANCELLED"


def gitlab_event(target: str = "develop", action_name: str = "merge") -> dict:
    return {
        "object_kind": "merge_request",
        "object_attributes": {
            "action": action_name,
            "target_branch": target,
            "title": "[PROJ-901] fix(web): 버튼 수정",
            "url": "https://gitlab/mr/1",
        },
    }


def test_merged_mr_to_develop_is_queued(client, services):
    response = client.post(
        "/gitlab", json=gitlab_event(), headers={"X-Gitlab-Token": GITLAB_SECRET}
    )

    assert response.json() == {"status": "queued"}
    assert services.queue.jobs[0]["type"] == "merged"


def test_other_mr_events_are_ignored(client, services):
    headers = {"X-Gitlab-Token": GITLAB_SECRET}

    assert client.post("/gitlab", json=gitlab_event("release"), headers=headers).json() == {
        "status": "ignored"
    }
    assert client.post(
        "/gitlab", json=gitlab_event(action_name="open"), headers=headers
    ).json() == {"status": "ignored"}
    assert not services.queue.jobs


def test_gitlab_wrong_token_is_rejected(client):
    response = client.post("/gitlab", json=gitlab_event(), headers={"X-Gitlab-Token": "wrong"})

    assert response.status_code == 401
