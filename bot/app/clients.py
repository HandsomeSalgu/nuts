"""외부 서비스 클라이언트: Jira, GitLab, Mattermost (명세 5장).

LLM 에는 이슈·MR의 제목·상태만 넘긴다. 설명·diff 는 가져오지 않는다.
"""

import logging
from typing import Any
from urllib.parse import quote

import httpx

from app.domain import Candidate

log = logging.getLogger(__name__)

TIMEOUT = 10.0


class JiraError(Exception):
    """Jira 가 요청을 거절함. 메시지에 Jira 가 알려 준 이유(어느 필드가 문제인지)를 담는다."""


def _check_jira(response: httpx.Response) -> None:
    if response.is_success:
        return
    try:
        body = response.json()
        reasons = list(body.get("errorMessages", []))
        reasons += [f"{field}: {message}" for field, message in body.get("errors", {}).items()]
    except ValueError:
        reasons = []
    raise JiraError(f"Jira {response.status_code}: {'; '.join(reasons) or response.reason_phrase}")


class JiraClient:
    def __init__(self, base_url: str, email: str, token: str, project: str):
        self.project = project
        self.base_url = base_url
        self._http = httpx.Client(base_url=base_url, auth=(email, token), timeout=TIMEOUT)

    def recent_issues(self, days: int = 90, limit: int = 100) -> list[Candidate]:
        jql = f"project = {self.project} AND updated >= -{days}d ORDER BY updated DESC"
        response = self._http.get(
            "/rest/api/3/search/jql",
            params={"jql": jql, "fields": "summary,status,assignee", "maxResults": limit},
        )
        response.raise_for_status()
        return [self._candidate(issue) for issue in response.json().get("issues", [])]

    def _candidate(self, issue: dict[str, Any]) -> Candidate:
        fields = issue["fields"]
        assignee = (fields.get("assignee") or {}).get("displayName", "")
        return Candidate(
            source="jira",
            key=issue["key"],
            title=fields["summary"],
            done=fields["status"]["statusCategory"]["key"] == "done",
            url=f"{self.base_url}/browse/{issue['key']}",
            assignee=assignee,
        )

    def create_issue(
        self,
        summary: str,
        description: str,
        issue_type: str,
        labels: list[str],
        assignee_account_id: str = "",
        parent: str = "",
    ) -> str:
        fields: dict[str, Any] = {
            "project": {"key": self.project},
            "issuetype": {"name": issue_type},
            "summary": summary,
            # v2 API 는 설명을 일반 텍스트로 받는다 (v3 는 ADF 형식이 필요하다)
            "description": description,
            "labels": labels,
        }
        if assignee_account_id:
            fields["assignee"] = {"accountId": assignee_account_id}
        if parent:
            fields["parent"] = {"key": parent}
        response = self._http.post("/rest/api/2/issue", json={"fields": fields})
        _check_jira(response)
        return response.json()["key"]

    def status_categories(self, keys: list[str]) -> dict[str, str]:
        """이슈별 상태 분류 (new, indeterminate, done). 상태 이름은 보드마다 달라 분류로 본다."""
        if not keys:
            return {}
        response = self._http.get(
            "/rest/api/3/search/jql",
            params={
                "jql": f"key in ({', '.join(keys)})",
                "fields": "status",
                "maxResults": len(keys),
            },
        )
        response.raise_for_status()
        return {
            issue["key"]: issue["fields"]["status"]["statusCategory"]["key"]
            for issue in response.json().get("issues", [])
        }

    def add_comment(self, key: str, body: str) -> None:
        response = self._http.post(f"/rest/api/2/issue/{key}/comment", json={"body": body})
        _check_jira(response)

    def issue_url(self, key: str) -> str:
        return f"{self.base_url}/browse/{key}"


class GitLabClient:
    def __init__(self, base_url: str, project: str, token: str):
        # 경로형 프로젝트 id 는 / 를 %2F 로 바꿔 넣는다 (GitLab API 규칙)
        project_id = quote(project, safe="")
        self._http = httpx.Client(
            base_url=f"{base_url}/api/v4/projects/{project_id}",
            headers={"PRIVATE-TOKEN": token},
            timeout=TIMEOUT,
        )

    def recent_merge_requests(self, limit: int = 50) -> list[Candidate]:
        response = self._http.get(
            "/merge_requests",
            params={"state": "all", "order_by": "updated_at", "per_page": limit},
        )
        response.raise_for_status()
        return [
            Candidate(
                source="gitlab",
                key=f"!{mr['iid']}",
                title=mr["title"],
                done=mr["state"] == "merged",
                url=mr["web_url"],
                assignee=(mr.get("author") or {}).get("name", ""),
            )
            for mr in response.json()
            if mr["state"] != "closed"
        ]


class MattermostClient:
    """봇 계정 토큰 없이 보낸다 (명세 5.1, D-11).

    요청자에게만 보일 메시지는 슬래시 명령이 준 response_url 로,
    채널 공지는 Incoming Webhook 으로 보낸다.
    """

    def __init__(self, webhook_url: str):
        self.webhook_url = webhook_url
        self._http = httpx.Client(timeout=TIMEOUT)

    def reply(self, response_url: str, message: str, attachments: list[dict] | None = None) -> None:
        """요청자에게만 보이는 메시지.

        response_url 은 30분이 지나면 쓸 수 없다. 그때는 실패를 기록만 한다.
        """
        if not response_url:
            log.warning("response_url 이 없어 요청자 메시지를 보내지 못함: %s", message)
            return
        body: dict[str, Any] = {"response_type": "ephemeral", "text": message}
        if attachments:
            body["attachments"] = attachments
        try:
            self._http.post(response_url, json=body).raise_for_status()
        except httpx.HTTPError:
            log.exception("요청자 메시지 전송 실패 (response_url 만료 가능)")

    def announce(self, message: str) -> None:
        """채널 공지. 웹훅을 만들 때 고른 채널에 올라간다.

        공지가 실패해도 이미 끝난 일(이슈 생성 등)을 실패로 돌리지 않도록 기록만 한다.
        """
        if not self.webhook_url:
            log.warning("MATTERMOST_WEBHOOK_URL 이 없어 공지를 보내지 못함: %s", message)
            return
        try:
            self._http.post(self.webhook_url, json={"text": message}).raise_for_status()
        except httpx.HTTPError:
            log.exception("채널 공지 전송 실패")
