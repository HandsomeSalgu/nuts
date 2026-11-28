"""HTTP 6.4 진동 요약·7.1 이상 이벤트 올리기 (urllib, 표준 라이브러리).

대기열(store.http_outbox)에 넣은 순서대로 하나씩 보낸다. **재전송 규칙은 임시 제안이다:**

- 2xx: 지운다.
- 연결 실패, 408, 429, 5xx: 남겨 두고 1초부터 두 배씩 최대 60초 간격으로 다시 보낸다.
  서버는 6.4 `(sensor_id, measured_at)`, 7.1 `external_id` 로 중복을 거르므로 다시 보내도 된다.
- 그 밖의 4xx(형식 오류, 없는 설비, 꺼진 설비, 인증 실패): 다시 보내도 같으므로
  로그를 남기고 버린다. 버릴 때 `on_drop(path, status)` 를 부른다
  (게이트웨이가 이상 판정을 다시 열 때 쓴다).
"""

from __future__ import annotations

import logging
import threading
import urllib.error
import urllib.request
from collections.abc import Callable

from .protocol import now_ms

log = logging.getLogger(__name__)

RETRY_MIN_S = 1.0
RETRY_MAX_S = 60.0
TIMEOUT_S = 10.0


def vibration_path(equipment_id: str) -> str:
    return f"/api/equipment/{equipment_id}/vibration-samples"


ANOMALY_PATH = "/api/anomaly-events"


class Uploader:
    def __init__(self, store, base_url: str, device_key: str | None = None):
        self.store = store
        self.base_url = base_url.rstrip("/")
        self.device_key = device_key
        # 4xx 로 버린 뒤 부른다. 업로더 스레드에서 불린다
        self.on_drop: Callable[[str, int], None] | None = None
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="uploader", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=TIMEOUT_S + 1)

    def enqueue(self, path: str, body: dict) -> None:
        self.store.push_http(path, body)
        self._wake.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            wait = self.send_once()
            self._wake.wait(timeout=wait)
            self._wake.clear()

    def send_once(self) -> float:
        """대기열 맨 앞 하나를 보낸다. 다음에 부를 때까지 기다릴 시간(s)을 돌려준다."""
        row = self.store.next_http()
        if row is None:
            return 5.0
        row_id, path, body, attempts, next_try = row
        now = now_ms()
        if next_try > now:
            return (next_try - now) / 1000
        status, text = self._post(path, body)
        if status is not None and 200 <= status < 300:
            log.info("POST %s → %s %s", path, status, text[:200])
            self.store.drop_http(row_id)
            return 0.0
        if status is not None and 400 <= status < 500 and status not in (408, 429):
            log.error("POST %s → %s, 버림: %s", path, status, text[:500])
            self.store.drop_http(row_id)
            if self.on_drop is not None:
                self.on_drop(path, status)
            return 0.0
        delay = min(RETRY_MAX_S, RETRY_MIN_S * 2**attempts)
        log.warning("POST %s 실패(%s) - %.0f s 뒤 다시: %s", path, status, delay, text[:200])
        self.store.retry_http(row_id, now + int(delay * 1000))
        return delay

    def _post(self, path: str, body: str) -> tuple[int | None, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.device_key:
            headers["Authorization"] = f"Bearer {self.device_key}"  # api.md 9.2
        req = urllib.request.Request(
            self.base_url + path, data=body.encode("utf-8"), headers=headers, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
                return resp.status, resp.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError) as e:
            return None, str(e)
