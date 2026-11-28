"""설정으로 실제 서비스(저장소, 큐, 외부 클라이언트, 처리 흐름)를 만든다."""

from dataclasses import dataclass
from functools import lru_cache

import anthropic

from app import messages
from app.analyzer import RuleBasedAnalyzer
from app.clients import GitLabClient, JiraClient, MattermostClient
from app.config import Settings, get_settings
from app.embedding import FastEmbedEmbedder
from app.jobs import JobQueue, RedisQueue
from app.llm import ClaudeAnalyzer
from app.owners import Owners
from app.pipeline import IssueSettings, Pipeline
from app.store import SqlStore


@dataclass
class Services:
    pipeline: Pipeline
    queue: JobQueue


def build_services(settings: Settings) -> Services:
    jira = None
    if settings.jira_url and settings.jira_token:
        jira = JiraClient(
            settings.jira_url, settings.jira_email, settings.jira_token, settings.jira_project
        )
    gitlab = None
    if settings.gitlab_token:
        gitlab = GitLabClient(settings.gitlab_url, settings.gitlab_project, settings.gitlab_token)
    analyzer = RuleBasedAnalyzer(match_threshold=settings.match_threshold)
    if settings.anthropic_api_key:
        analyzer = ClaudeAnalyzer(
            anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=60.0),
            model=settings.llm_model,
            effort=settings.llm_effort,
            fallback=analyzer,
        )
    pipeline = Pipeline(
        store=SqlStore(settings.database_url),
        # 키가 없으면 규칙 기반 분석기 (명세 D-2)
        analyzer=analyzer,
        embedder=FastEmbedEmbedder(),
        mattermost=MattermostClient(settings.mattermost_webhook_url),
        owners=Owners.load(settings.owners_file),
        actions=messages.Actions(settings.public_url, settings.action_secret),
        issue=IssueSettings(settings.jira_issue_type, settings.jira_label, settings.jira_parent),
        jira=jira,
        gitlab=gitlab,
    )
    return Services(pipeline=pipeline, queue=RedisQueue(settings.redis_url))


@lru_cache
def get_services() -> Services:
    return build_services(get_settings())
