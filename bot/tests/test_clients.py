import httpx
import pytest
from app.clients import JiraError, _check_jira


def test_jira_error_names_the_rejected_field():
    response = httpx.Response(
        400,
        json={"errorMessages": [], "errors": {"parent": "상위 항목으로 지정할 수 없음"}},
        request=httpx.Request("POST", "https://jira.example/rest/api/2/issue"),
    )

    with pytest.raises(JiraError, match="Jira 400: parent: 상위 항목으로 지정할 수 없음"):
        _check_jira(response)


def test_jira_success_passes():
    _check_jira(httpx.Response(201, json={"key": "PROJ-1"}))
