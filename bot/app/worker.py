"""큐에서 작업을 꺼내 처리한다. 실행: python -m app.worker"""

import logging
import time
from collections.abc import Callable
from typing import Any

from app.clients import JiraError
from app.config import get_settings
from app.jobs import JobQueue
from app.pipeline import Pipeline
from app.services import get_services

log = logging.getLogger(__name__)


def handle(pipeline: Pipeline, job: dict[str, Any]) -> None:
    kind, request_id = job["type"], job.get("request_id")
    if kind == "analyze":
        pipeline.analyze(request_id)
    elif kind == "reopen":
        pipeline.reopen(request_id)
    elif kind == "create":
        pipeline.create_issue(request_id)
    elif kind == "append":
        pipeline.append_to_issue(request_id)
    elif kind == "merged":
        pipeline.on_merged(job["title"], job["url"])
    else:
        log.warning("알 수 없는 작업: %s", job)


def run(
    pipeline: Pipeline,
    queue: JobQueue,
    once: bool = False,
    poll_seconds: int = 0,
    now: Callable[[], float] = time.monotonic,
) -> None:
    """작업을 처리하고, poll_seconds 마다 Jira 상태를 확인한다 (⑦).

    큐를 기다리는 시간이 최대 5초라 확인 시각이 그만큼 늦어질 수 있다.
    """
    next_poll = now()
    while True:
        if poll_seconds and now() >= next_poll:
            next_poll = now() + poll_seconds
            try:
                pipeline.track_jira()
            except Exception:
                log.exception("Jira 상태 확인 실패")
        job = queue.pop()
        if job:
            try:
                handle(pipeline, job)
            except Exception as error:
                log.exception("작업 실패: %s", job)
                if job.get("request_id"):
                    reason = str(error) if isinstance(error, JiraError) else "내부 오류"
                    pipeline.fail(job["request_id"], reason)
        if once:
            return


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # httpx 는 INFO 로 요청 주소를 남긴다. response_url·웹훅 URL 은 그 자체가 비밀 값이라 끈다
    logging.getLogger("httpx").setLevel(logging.WARNING)
    services = get_services()
    poll_seconds = get_settings().jira_poll_seconds
    log.info("워커 시작 (Jira 상태 확인 %s초마다)", poll_seconds)
    run(services.pipeline, services.queue, poll_seconds=poll_seconds)


if __name__ == "__main__":
    main()
