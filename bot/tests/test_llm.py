"""Claude 분석기. 실제 API 대신 응답을 흉내 내는 가짜 클라이언트로 시험한다."""

import json
from types import SimpleNamespace

from app.analyzer import RuleBasedAnalyzer
from app.domain import Analysis, Candidate, Scored, Verdict
from app.llm import ClaudeAnalyzer


class FakeClient:
    def __init__(self, *answers, stop_reason: str = "end_turn") -> None:
        self.answers = list(answers)
        self.stop_reason = stop_reason
        self.calls: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **request):
        self.calls.append(request)
        text = json.dumps(self.answers.pop(0), ensure_ascii=False)
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=text)],
        )


def analyzer(client: FakeClient) -> ClaudeAnalyzer:
    return ClaudeAnalyzer(
        client, model="claude-opus-5-5", effort="low", fallback=RuleBasedAnalyzer()
    )


def scored(key: str, done: bool, score: float = 0.5) -> Scored:
    return Scored(Candidate(source="jira", key=key, title=f"{key} 제목", done=done), score)


def test_analyze_uses_claude_answer():
    client = FakeClient(
        {"summary": "작업 시작 버튼이 눌리지 않음", "part": "web", "description": "증상"}
    )
    result = analyzer(client).analyze("관제 화면에서 작업 시작 버튼이 안 눌려요\n어제부터 그래요")

    assert result == Analysis(
        summary="작업 시작 버튼이 눌리지 않음", part="web", description="증상"
    )
    request = client.calls[0]
    assert request["model"] == "claude-opus-5-5"
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert request["fallbacks"] == "default"


def test_analyze_falls_back_to_rules_when_refused():
    client = FakeClient({"summary": "", "part": "", "description": ""}, stop_reason="refusal")
    result = analyzer(client).analyze("관제 화면 버튼이 안 눌림")

    assert result.summary == "관제 화면 버튼이 안 눌림"
    assert result.part == "web"


def test_judge_returns_matched_candidate():
    client = FakeClient({"match_key": "PROJ-12"})
    analysis = Analysis("버튼 안 눌림", "web", "")
    result = analyzer(client).judge(analysis, [scored("PROJ-12", done=False), scored("!3", True)])

    assert result.verdict == Verdict.IN_PROGRESS
    assert result.match.key == "PROJ-12"
    # LLM 에는 후보의 제목·상태만 보낸다
    assert "PROJ-12 제목" in client.calls[0]["messages"][0]["content"]


def test_judge_done_candidate_is_already_done():
    client = FakeClient({"match_key": "!3"})
    result = analyzer(client).judge(Analysis("x", "", ""), [scored("!3", done=True)])

    assert result.verdict == Verdict.DONE


def test_judge_unknown_or_empty_key_is_new():
    client = FakeClient({"match_key": "PROJ-999"})
    result = analyzer(client).judge(Analysis("x", "", ""), [scored("PROJ-1", False, 0.7)])

    assert result.verdict == Verdict.NEW
    assert [s.candidate.key for s in result.similar] == ["PROJ-1"]


def test_judge_without_candidates_skips_claude():
    client = FakeClient()
    result = analyzer(client).judge(Analysis("x", "", ""), [])

    assert result.verdict == Verdict.NEW
    assert client.calls == []
