"""작업 큐 (명세 4장). API 는 넣기만 하고, 워커가 꺼내서 처리한다."""

import json
from collections import deque
from typing import Any, Protocol

import redis

QUEUE_KEY = "bot:jobs"
# pop 의 최대 대기 시간(초)보다 길어야 한다
SOCKET_TIMEOUT = 30


class JobQueue(Protocol):
    def push(self, job: dict[str, Any]) -> None: ...

    def pop(self, timeout: int = 5) -> dict[str, Any] | None: ...


class RedisQueue:
    def __init__(self, url: str):
        # redis-py 의 소켓 읽기 대기 기본값(5초)이 pop 의 대기 시간과 같으면, 큐가 비었을 때
        # Redis 가 답하기 전에 TimeoutError 가 나 워커가 죽는다. 대기 시간보다 넉넉히 둔다
        self._redis = redis.Redis.from_url(url, socket_timeout=SOCKET_TIMEOUT)

    def push(self, job: dict[str, Any]) -> None:
        self._redis.lpush(QUEUE_KEY, json.dumps(job))

    def pop(self, timeout: int = 5) -> dict[str, Any] | None:
        item = self._redis.brpop([QUEUE_KEY], timeout=timeout)
        return json.loads(item[1]) if item else None


class MemoryQueue:
    def __init__(self) -> None:
        self.jobs: deque[dict[str, Any]] = deque()

    def push(self, job: dict[str, Any]) -> None:
        self.jobs.append(job)

    def pop(self, timeout: int = 5) -> dict[str, Any] | None:
        return self.jobs.popleft() if self.jobs else None
