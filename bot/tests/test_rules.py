from app.analyzer import RuleBasedAnalyzer, guess_part
from app.domain import Analysis, Candidate, Scored, Verdict
from app.owners import Owners
from app.safety import is_safety_related

from tests.fakes import OWNERS_FILE


def test_owner_of_decided_part():
    assignment = Owners.load(OWNERS_FILE).resolve("api")

    assert assignment.owner.name == "박윤진"
    assert not assignment.undecided


def test_undecided_part_goes_to_default_owner():
    owners = Owners.load(OWNERS_FILE)

    for part in ("web", "nav", ""):
        assignment = owners.resolve(part)
        assert assignment.undecided
        assert assignment.owner.name == "권태혁"


def test_guess_part_by_keywords():
    assert guess_part("관제 화면에서 작업 시작 버튼이 안 눌림") == "web"
    assert guess_part("Jenkins 배포가 실패함") == "repo"
    assert guess_part("라이다 값이 튐") == "sensor"
    assert guess_part("뭔가 이상함") == ""


def test_safety_keywords():
    assert is_safety_related("비상정지 버튼이 늦게 반응함")
    assert is_safety_related("Watchdog 타임아웃이 짧음")
    assert not is_safety_related("화면 글자가 작음")


def test_summary_uses_first_line_and_is_trimmed():
    analysis = RuleBasedAnalyzer().analyze("  첫 줄   요약\n자세한 내용")

    assert analysis.summary == "첫 줄 요약"
    assert analysis.description == "첫 줄   요약\n자세한 내용"


def candidate(done: bool) -> Candidate:
    return Candidate(source="jira", key="PROJ-1", title="같은 요청", done=done)


def test_judge_done_in_progress_and_new():
    analyzer = RuleBasedAnalyzer(match_threshold=0.85)
    analysis = Analysis("같은 요청", "web", "")

    assert analyzer.judge(analysis, [Scored(candidate(True), 0.9)]).verdict == Verdict.DONE
    assert analyzer.judge(analysis, [Scored(candidate(False), 0.9)]).verdict == Verdict.IN_PROGRESS
    low = analyzer.judge(analysis, [Scored(candidate(True), 0.7)])
    assert low.verdict == Verdict.NEW
    assert [s.score for s in low.similar] == [0.7]
