"""환경 변수 설정. 값은 서버 .env 에만 둔다 (키 목록은 infra/app/.env.example)."""

import os
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class Settings:
    # Mattermost 슬래시 명령을 만들 때 발급되는 토큰. 요청이 진짜 Mattermost 에서 왔는지 확인한다
    command_token: str = ""
    # 버튼을 누르면 Mattermost 가 부를 봇의 외부 주소 (예: https://example.com/dev/bot)
    public_url: str = ""
    # 버튼 요청 확인용 비밀 값. Mattermost 는 버튼 요청에 서명하지 않아서 버튼 context 에 넣어 둔다
    action_secret: str = ""

    database_url: str = ""
    redis_url: str = ""

    # Mattermost 주소. 슬래시 명령의 response_url 이 이 주소로 시작하는지 확인한다
    mattermost_url: str = ""
    # 채널 공지용 Incoming Webhook URL (봇 계정을 만들 수 없어 토큰 대신 쓴다, 명세 D-11)
    mattermost_webhook_url: str = ""

    jira_url: str = ""
    jira_email: str = ""
    jira_token: str = ""
    jira_project: str = "PROJ"
    jira_issue_type: str = "작업"
    jira_parent: str = ""
    jira_label: str = "bot"
    # ⑦ 봇이 만든 이슈의 상태를 확인하는 간격(초). 0 이면 확인하지 않는다 (명세 D-12)
    jira_poll_seconds: int = 300

    gitlab_url: str = "https://gitlab.com"
    # 프로젝트 경로 또는 숫자 id (예: group/project)
    gitlab_project: str = "group/project"
    gitlab_token: str = ""
    gitlab_webhook_secret: str = ""

    # Claude API 키. 비어 있으면 LLM 없이 규칙 기반 분석기를 쓴다 (명세 D-2)
    anthropic_api_key: str = ""
    llm_model: str = "claude-opus-5-5"
    # 요약·분류 같은 짧은 일이라 낮게 둔다 (low | medium | high | xhigh | max)
    llm_effort: str = "low"

    owners_file: str = "owners.yaml"
    # ②에서 같은 요청으로 볼 유사도 (명세 3.1, D-4). 낮추면 중복을 더 많이 잡고 오판도 늘어난다
    match_threshold: float = 0.85


@lru_cache
def get_settings() -> Settings:
    env = os.environ.get
    return Settings(
        command_token=env("MATTERMOST_COMMAND_TOKEN", ""),
        public_url=env("BOT_PUBLIC_URL", "").rstrip("/"),
        action_secret=env("BOT_ACTION_SECRET", ""),
        database_url=env("BOT_DATABASE_URL", ""),
        redis_url=env("BOT_REDIS_URL", ""),
        mattermost_url=env("MATTERMOST_URL", "").rstrip("/"),
        mattermost_webhook_url=env("MATTERMOST_WEBHOOK_URL", ""),
        jira_url=env("JIRA_URL", "").rstrip("/"),
        jira_email=env("JIRA_EMAIL", ""),
        jira_token=env("JIRA_API_TOKEN", ""),
        jira_project=env("JIRA_PROJECT", "PROJ"),
        jira_issue_type=env("JIRA_ISSUE_TYPE", "작업"),
        jira_parent=env("JIRA_PARENT", ""),
        jira_label=env("JIRA_LABEL", "bot"),
        jira_poll_seconds=int(env("BOT_JIRA_POLL_SECONDS", "300")),
        gitlab_url=env("GITLAB_URL", "https://gitlab.com").rstrip("/"),
        gitlab_project=env("GITLAB_PROJECT", "group/project"),
        gitlab_token=env("GITLAB_TOKEN", ""),
        gitlab_webhook_secret=env("GITLAB_WEBHOOK_SECRET", ""),
        anthropic_api_key=env("ANTHROPIC_API_KEY", ""),
        llm_model=env("BOT_LLM_MODEL", "claude-opus-5-5"),
        llm_effort=env("BOT_LLM_EFFORT", "low"),
        owners_file=env("BOT_OWNERS_FILE", "owners.yaml"),
        match_threshold=float(env("BOT_MATCH_THRESHOLD", "0.85")),
    )
