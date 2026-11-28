"""Claude 로 요청 정리(①)와 처리 여부 판정(②)을 한다 (명세 2·3장, D-2).

LLM 에는 요청 원문과 후보의 제목·상태만 보낸다. 코드, diff, 비밀 값은 보내지 않는다.
호출이 실패하거나 거절되면 규칙 기반 분석기로 대신한다 (요청을 실패로 끝내지 않는다).
"""

import json
import logging

import anthropic

from app.analyzer import SUMMARY_MAX, RuleBasedAnalyzer
from app.domain import PARTS, Analysis, Judgement, Scored, Verdict

log = logging.getLogger(__name__)

# 판정에 넘길 후보 수. 유사도가 높은 것부터 자른다
JUDGE_CANDIDATES = 10
MAX_TOKENS = 8000

PART_GUIDE = """\
- web: 관제 화면(프런트엔드), 버튼·화면 표시
- api: 백엔드 API, DB, 작업 상태, WebSocket
- ai: 학습, 추론, 이상 감지 모델, 데이터셋
- sim: 시뮬레이션, 디지털 트윈, MoveIt
- base: 차체, 바퀴 구동, 오도메트리, 차체 펌웨어
- arm: 로봇 팔, 그리퍼, 비트 교체
- sensor: 센서, 라이다, 카메라, 설비 진동 측정, 설비 게이트웨이
- nav: 자율주행, 경로, 지도, 도킹
- repo: 저장소, CI/CD, 배포, 인프라, 수정 요청 봇"""

ANALYZE_SYSTEM = f"""\
너는 로봇 정비 관제 프로젝트 팀의 수정 요청을 Jira 이슈로 정리한다.
요청 문장을 읽고 다음을 한국어로 만든다.
- summary: 무엇을 고쳐야 하는지 한 줄 ({SUMMARY_MAX}자 이내). Jira 이슈 제목으로 쓴다
- part: 고칠 곳의 파트. 아래 목록에서 하나를 고르고, 판단할 수 없으면 빈 문자열
- description: 이슈 설명 초안. 증상, 기대 동작, 알 수 있는 재현 조건을 짧게.
  요청에 없는 내용은 지어내지 않는다

파트 목록:
{PART_GUIDE}"""

JUDGE_SYSTEM = """\
너는 새 수정 요청이 이미 있는 Jira 이슈·GitLab MR·이전 요청과 같은 일인지 판정한다.
같은 증상이나 같은 변경을 다루면 같은 일이다.
화면이나 기능이 비슷할 뿐 고칠 내용이 다르면 다른 일이다.
- 같은 일인 후보가 있으면 match_key 에 그 후보의 key 를 그대로 쓴다
- 확신이 없으면 match_key 를 빈 문자열로 둔다 (잘못 막는 것보다 중복이 하나 생기는 편이 낫다)"""

ANALYZE_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "part": {"type": "string", "enum": [*PARTS, ""]},
        "description": {"type": "string"},
    },
    "required": ["summary", "part", "description"],
    "additionalProperties": False,
}

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"match_key": {"type": "string"}},
    "required": ["match_key"],
    "additionalProperties": False,
}


class LLMError(Exception):
    pass


class ClaudeAnalyzer:
    """같은 Analyzer 인터페이스로 RuleBasedAnalyzer 를 바꿔 끼운다."""

    def __init__(
        self,
        client: anthropic.Anthropic,
        model: str,
        effort: str,
        fallback: RuleBasedAnalyzer,
    ):
        self.client = client
        self.model = model
        self.effort = effort
        self.fallback = fallback

    def analyze(self, raw_text: str) -> Analysis:
        try:
            data = self._ask(ANALYZE_SYSTEM, raw_text.strip(), ANALYZE_SCHEMA)
        except LLMError as error:
            log.warning("LLM 정리 실패, 규칙 기반으로 대신함: %s", error)
            return self.fallback.analyze(raw_text)
        summary = data["summary"].strip()[:SUMMARY_MAX] or self.fallback.analyze(raw_text).summary
        return Analysis(summary=summary, part=data["part"], description=data["description"].strip())

    def judge(self, analysis: Analysis, scored: list[Scored]) -> Judgement:
        ranked = sorted(scored, key=lambda s: s.score, reverse=True)
        # 확인 메시지의 "비슷한 이슈"는 지금처럼 유사도로 고른다
        similar = [s for s in ranked if s.score >= self.fallback.similar_threshold][:3]
        top = ranked[:JUDGE_CANDIDATES]
        if not top:
            return Judgement(Verdict.NEW, similar=similar)
        try:
            data = self._ask(JUDGE_SYSTEM, _judge_prompt(analysis, top), JUDGE_SCHEMA)
        except LLMError as error:
            log.warning("LLM 판정 실패, 규칙 기반으로 대신함: %s", error)
            return self.fallback.judge(analysis, scored)
        match = next((s.candidate for s in top if s.candidate.key == data["match_key"]), None)
        if match is None:
            return Judgement(Verdict.NEW, similar=similar)
        verdict = Verdict.DONE if match.done else Verdict.IN_PROGRESS
        return Judgement(verdict, match=match, similar=similar)

    def _ask(self, system: str, content: str, schema: dict) -> dict:
        try:
            response = self.client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": schema},
                },
                # 안전 분류기가 거절하면 서버가 다른 모델로 다시 돌린다
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.APIError as error:
            raise LLMError(f"{type(error).__name__}: {error}") from error
        if response.stop_reason != "end_turn":
            raise LLMError(f"stop_reason={response.stop_reason}")
        text = next((block.text for block in response.content if block.type == "text"), "")
        try:
            return json.loads(text)
        except json.JSONDecodeError as error:
            raise LLMError("응답이 JSON 이 아님") from error


def _judge_prompt(analysis: Analysis, top: list[Scored]) -> str:
    candidates = [
        {
            "key": s.candidate.key,
            "source": s.candidate.source,
            "title": s.candidate.title,
            "status": "완료" if s.candidate.done else "진행 중",
        }
        for s in top
    ]
    return (
        f"새 요청: {analysis.summary}\n\n"
        f"후보:\n{json.dumps(candidates, ensure_ascii=False, indent=1)}"
    )
