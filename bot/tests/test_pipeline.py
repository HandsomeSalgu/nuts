from datetime import UTC, datetime, timedelta

import pytest
from app.clients import JiraError
from app.domain import Candidate, Status
from app.worker import handle, run

from tests.fakes import FakeGitLab, FakeJira, make_pipeline

TEXT = "관제 화면에서 작업 시작 버튼이 안 눌림"
RESPONSE_URL = "https://mm.example/hooks/commands/abc"


def submit(pipeline, text: str = TEXT):
    request = pipeline.store.create("minyoung", "u1", "ch1", text, RESPONSE_URL)
    pipeline.analyze(request.id)
    return pipeline.store.get(request.id)


def action_names(attachments) -> list[str]:
    return [a["integration"]["context"]["action"] for a in attachments[0]["actions"]]


def test_new_request_asks_for_confirmation():
    pipeline = make_pipeline()

    request = submit(pipeline)

    assert request.status == Status.AWAITING_CONFIRM
    assert request.part == "web"
    assert request.assignee == "권태혁"  # 관제 화면 담당 미정 → PM
    response_url, message, attachments = pipeline.mattermost.replies[-1]
    assert response_url == RESPONSE_URL
    assert action_names(attachments) == ["create", "change_part", "cancel"]


def test_done_issue_is_reported_as_already_done():
    done = Candidate("jira", "PROJ-5", TEXT, done=True, url="https://jira/5")
    pipeline = make_pipeline(jira=FakeJira([done]))

    request = submit(pipeline)

    assert request.status == Status.ALREADY_DONE
    assert request.matched_key == "PROJ-5"
    assert "이미 반영된" in pipeline.mattermost.replies[-1][1]


def test_open_issue_offers_to_append_and_appends():
    open_issue = Candidate("jira", "PROJ-6", TEXT, done=False, assignee="박윤진")
    jira = FakeJira([open_issue])
    pipeline = make_pipeline(jira=jira)

    request = submit(pipeline)
    assert request.status == Status.IN_PROGRESS
    assert action_names(pipeline.mattermost.replies[-1][2])[0] == "append"

    pipeline.append_to_issue(request.id)
    assert jira.comments == [("PROJ-6", f"minyoung: {TEXT}")]


def test_open_merge_request_counts_as_in_progress():
    mr = Candidate("gitlab", "!12", TEXT, done=False, url="https://gitlab/12")
    pipeline = make_pipeline(gitlab=FakeGitLab([mr]))

    assert submit(pipeline).status == Status.IN_PROGRESS


def test_jira_failure_still_finishes_as_new():
    pipeline = make_pipeline(jira=FakeJira(fail=True))

    assert submit(pipeline).status == Status.AWAITING_CONFIRM


def test_create_issue_with_labels_and_announce():
    jira = FakeJira()
    pipeline = make_pipeline(jira=jira)
    request = submit(pipeline, "비상정지 버튼 반응이 늦음")

    pipeline.create_issue(request.id)

    created = pipeline.store.get(request.id)
    assert created.status == Status.CREATED
    assert created.jira_key == "PROJ-901"
    assert jira.created[0]["labels"] == ["bot", "risk-high"]
    assert jira.created[0]["summary"] == "비상정지 버튼 반응이 늦음"
    assert created.jira_status == "new"
    assert "PROJ-901" in pipeline.mattermost.announcements[-1]


def test_create_issue_runs_only_once():
    jira = FakeJira()
    pipeline = make_pipeline(jira=jira)
    request = submit(pipeline)

    pipeline.create_issue(request.id)
    pipeline.create_issue(request.id)

    assert len(jira.created) == 1


def test_change_part_changes_assignee():
    pipeline = make_pipeline()
    request = submit(pipeline)

    message, attachments = pipeline.change_part(request.id, "api")

    assert pipeline.store.get(request.id).assignee == "박윤진"
    assert attachments[0]["fields"][1]["value"] == "박윤진"


def test_previous_request_counts_as_in_progress():
    pipeline = make_pipeline()
    submit(pipeline)  # 다른 사람이 같은 요청을 먼저 했고 확인 대기 중

    assert submit(pipeline).status == Status.IN_PROGRESS


def test_merged_mr_notifies_requester():
    pipeline = make_pipeline()
    request = submit(pipeline)
    pipeline.create_issue(request.id)

    notified = pipeline.on_merged("[PROJ-901] fix(web): 버튼 수정", "https://gitlab/mr/1")

    assert notified == 1
    assert pipeline.store.get(request.id).status == Status.MERGED
    assert "@minyoung" in pipeline.mattermost.announcements[-1]


def test_worker_marks_failed_on_error():
    pipeline = make_pipeline()
    request = pipeline.store.create("minyoung", "u1", "ch1", TEXT, RESPONSE_URL)

    class OneJob:
        def pop(self, timeout=5):
            return {"type": "create", "request_id": request.id}

    pipeline.create_issue = lambda _id: (_ for _ in ()).throw(RuntimeError("boom"))
    run(pipeline, OneJob(), once=True)

    assert pipeline.store.get(request.id).status == Status.FAILED
    assert "처리하지 못했어요" in pipeline.mattermost.replies[-1][1]


def test_worker_dispatches_analyze():
    pipeline = make_pipeline()
    request = pipeline.store.create("minyoung", "u1", "ch1", TEXT)

    handle(pipeline, {"type": "analyze", "request_id": request.id})

    assert pipeline.store.get(request.id).status == Status.AWAITING_CONFIRM


def created_request(jira: FakeJira):
    pipeline = make_pipeline(jira=jira)
    request = submit(pipeline)
    pipeline.create_issue(request.id)
    return pipeline, pipeline.store.get(request.id)


def test_jira_progress_and_done_are_announced_once():
    jira = FakeJira()
    pipeline, request = created_request(jira)
    before = len(pipeline.mattermost.announcements)

    jira.categories[request.jira_key] = "new"
    assert pipeline.track_jira() == 0

    jira.categories[request.jira_key] = "indeterminate"
    assert pipeline.track_jira() == 1
    assert pipeline.track_jira() == 0  # 같은 상태는 다시 알리지 않는다
    assert "시작됐어요" in pipeline.mattermost.announcements[-1]

    jira.categories[request.jira_key] = "done"
    assert pipeline.track_jira() == 1
    assert pipeline.store.get(request.id).status == Status.DONE
    assert "완료됐어요" in pipeline.mattermost.announcements[-1]
    assert len(pipeline.mattermost.announcements) == before + 2

    # 완료된 요청은 더 조회하지 않는다
    queries = len(jira.category_queries)
    pipeline.track_jira()
    assert len(jira.category_queries) == queries


def test_merged_request_is_tracked_until_jira_done():
    jira = FakeJira()
    pipeline, request = created_request(jira)
    pipeline.on_merged(f"[{request.jira_key}] fix(web): 버튼 수정", "https://gitlab/mr/1")
    before = len(pipeline.mattermost.announcements)

    jira.categories[request.jira_key] = "indeterminate"
    pipeline.track_jira()
    assert len(pipeline.mattermost.announcements) == before  # 병합 뒤 진행 시작은 알리지 않는다

    jira.categories[request.jira_key] = "done"
    pipeline.track_jira()
    assert pipeline.store.get(request.id).status == Status.DONE


def test_done_request_counts_as_already_done():
    jira = FakeJira()
    pipeline, request = created_request(jira)
    jira.categories[request.jira_key] = "done"
    pipeline.track_jira()

    assert submit(pipeline).status == Status.ALREADY_DONE


def test_worker_tracks_jira_on_interval():
    calls = []
    pipeline = make_pipeline()
    pipeline.track_jira = lambda: calls.append(clock.t) or 0

    class Clock:
        t = 0

    clock = Clock()

    class Stop(Exception):
        pass

    class EmptyQueue:
        """꺼낼 때마다 100초가 지나고, 7번째에 멈춘다."""

        pops = 0

        def pop(self, timeout=5):
            self.pops += 1
            if self.pops == 7:
                raise Stop
            clock.t += 100
            return None

    with pytest.raises(Stop):
        run(pipeline, EmptyQueue(), poll_seconds=300, now=lambda: clock.t)

    assert calls == [0, 300, 600]


def test_worker_keeps_running_when_tracking_fails():
    pipeline = make_pipeline()
    pipeline.track_jira = lambda: (_ for _ in ()).throw(RuntimeError("jira down"))
    request = pipeline.store.create("minyoung", "u1", "ch1", TEXT, RESPONSE_URL)

    class OneJob:
        def pop(self, timeout=5):
            return {"type": "analyze", "request_id": request.id}

    run(pipeline, OneJob(), once=True, poll_seconds=300)

    assert pipeline.store.get(request.id).status == Status.AWAITING_CONFIRM


def test_create_without_jira_tells_requester():
    pipeline = make_pipeline()
    pipeline.jira = None
    request = submit(pipeline)

    pipeline.create_issue(request.id)

    assert pipeline.store.get(request.id).status == Status.AWAITING_CONFIRM
    assert "Jira 설정이 없어" in pipeline.mattermost.replies[-1][1]


def test_abandoned_confirmation_does_not_block_same_request():
    pipeline = make_pipeline()
    old = submit(pipeline)  # 이틀 전에 요청하고 이슈를 만들지 않음
    old.created_at = datetime.now(UTC) - timedelta(days=2)
    pipeline.store.save(old)

    assert submit(pipeline).status == Status.AWAITING_CONFIRM


def test_jira_rejection_reason_reaches_requester():
    pipeline = make_pipeline()
    request = submit(pipeline)

    def reject(**_fields):
        raise JiraError("Jira 400: parent: 상위 항목으로 지정할 수 없음")

    pipeline.jira.create_issue = reject

    class OneJob:
        def pop(self, timeout=5):
            return {"type": "create", "request_id": request.id}

    run(pipeline, OneJob(), once=True)

    assert pipeline.store.get(request.id).status == Status.FAILED
    assert "parent: 상위 항목으로 지정할 수 없음" in pipeline.mattermost.replies[-1][1]
