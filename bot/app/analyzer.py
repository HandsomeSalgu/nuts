"""요청 정리(①)와 처리 여부 판정(②) (명세 2·3장).

명세상 둘 다 LLM 이 하지만, LLM 키를 받기 전까지는 규칙 기반 구현(RuleBasedAnalyzer)을 쓴다.
LLM 구현은 같은 Analyzer 인터페이스로 만들어 바꿔 끼운다.
"""

import re
from typing import Protocol

from app.domain import Analysis, Judgement, Scored, Verdict

SUMMARY_MAX = 80

# 요청 문장에 이 단어가 있으면 그 파트로 본다. 앞에 있을수록 우선한다
PART_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("web", ("관제 화면", "관제화면", "화면", "버튼", "ui", "프런트", "프론트", "frontend")),
    ("nav", ("주행", "경로", "지도", "slam", "nav2", "nav", "도킹")),
    ("arm", ("로봇팔", "로봇 팔", "그리퍼", "arm", "비트", "툴체인저", "도구 교체")),
    ("sensor", ("센서", "라이다", "lidar", "imu", "카메라", "진동")),
    ("base", ("차체", "바퀴", "구동", "오도메트리", "펌웨어", "nucleo")),
    ("ai", ("학습", "추론", "모델", "lerobot", "이상 감지", "데이터셋")),
    ("sim", ("시뮬", "gazebo", "디지털 트윈", "moveit")),
    ("api", ("api", "백엔드", "서버 응답", "db", "데이터베이스", "작업 상태", "websocket")),
    ("repo", ("배포", "jenkins", "ci", "빌드", "봇", "깃랩", "gitlab", "jira", "인프라")),
)


class Analyzer(Protocol):
    def analyze(self, raw_text: str) -> Analysis: ...

    def judge(self, analysis: Analysis, scored: list[Scored]) -> Judgement: ...


class RuleBasedAnalyzer:
    """LLM 없이 동작하는 기본 구현.

    요약은 첫 줄을 자르고, 파트는 키워드로, 판정은 유사도로 정한다.
    """

    def __init__(self, match_threshold: float = 0.85, similar_threshold: float = 0.6):
        self.match_threshold = match_threshold
        self.similar_threshold = similar_threshold

    def analyze(self, raw_text: str) -> Analysis:
        first_line = re.sub(r"\s+", " ", raw_text.strip().splitlines()[0])
        summary = first_line[:SUMMARY_MAX] + ("…" if len(first_line) > SUMMARY_MAX else "")
        return Analysis(summary=summary, part=guess_part(raw_text), description=raw_text.strip())

    def judge(self, analysis: Analysis, scored: list[Scored]) -> Judgement:
        ranked = sorted(scored, key=lambda s: s.score, reverse=True)
        similar = [s for s in ranked if s.score >= self.similar_threshold][:3]
        if ranked and ranked[0].score >= self.match_threshold:
            best = ranked[0].candidate
            verdict = Verdict.DONE if best.done else Verdict.IN_PROGRESS
            return Judgement(verdict, match=best, similar=similar)
        # 확신이 낮으면 새 요청으로 본다 (잘못 막는 것보다 중복이 하나 생기는 편이 낫다)
        return Judgement(Verdict.NEW, similar=similar)


def guess_part(text: str) -> str:
    lowered = text.lower()
    for part, keywords in PART_KEYWORDS:
        if any(keyword in lowered for keyword in keywords):
            return part
    return ""
