"""재시작해도 남아야 하는 것 (SQLite, 표준 라이브러리).

- `event_outbox`: MQTT `event` 대기열. 브로커가 받았다(PUBACK)고 하면 지운다
  (equipment-protocol.md 6장).
- `http_outbox`: HTTP 6.4·7.1 대기열. 서버가 받으면 지운다 (임시 제안: 끊기거나 5xx 면 다시 보낸다).
- `commands`: 받은 `cmdId` 와 결과 이벤트. 같은 `cmdId` 가 다시 오면 다시 실행하지 않는다 (6장).
- `meta`: 마지막으로 받은 `cmdId` 등.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS event_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS http_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL,
    body TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_try_ms INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS commands (
    cmd_id TEXT PRIMARY KEY,
    action TEXT NOT NULL,
    work_order_id TEXT,
    shaft_rps REAL,
    received_ms INTEGER NOT NULL,
    result_event TEXT
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


class Store:
    def __init__(self, path: str | Path):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._lock = threading.Lock()
        with self._lock:
            self._db.executescript(SCHEMA)

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def _q(self, sql: str, args=()) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    # ---- MQTT event 대기열

    def push_event(self, msg: dict) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO event_outbox(payload) VALUES (?)",
                (json.dumps(msg, ensure_ascii=False),),
            )
            return cur.lastrowid

    def pending_events(self, limit: int = 100) -> list[tuple[int, str]]:
        return self._q("SELECT id, payload FROM event_outbox ORDER BY id LIMIT ?", (limit,))

    def drop_event(self, row_id: int) -> None:
        self._q("DELETE FROM event_outbox WHERE id = ?", (row_id,))

    # ---- HTTP 대기열

    def push_http(self, path: str, body: dict) -> int:
        with self._lock:
            cur = self._db.execute(
                "INSERT INTO http_outbox(path, body) VALUES (?, ?)",
                (path, json.dumps(body, ensure_ascii=False)),
            )
            return cur.lastrowid

    def next_http(self) -> tuple[int, str, str, int, int] | None:
        """가장 오래된 것 하나 (순서를 지킨다). (id, path, body, attempts, next_try_ms)"""
        rows = self._q(
            "SELECT id, path, body, attempts, next_try_ms FROM http_outbox ORDER BY id LIMIT 1"
        )
        return rows[0] if rows else None

    def retry_http(self, row_id: int, next_try_ms: int) -> None:
        self._q(
            "UPDATE http_outbox SET attempts = attempts + 1, next_try_ms = ? WHERE id = ?",
            (next_try_ms, row_id),
        )

    def drop_http(self, row_id: int) -> None:
        self._q("DELETE FROM http_outbox WHERE id = ?", (row_id,))

    def http_count(self) -> int:
        return self._q("SELECT COUNT(*) FROM http_outbox")[0][0]

    # ---- 명령

    def command(self, cmd_id: str) -> tuple | None:
        """(action, work_order_id, shaft_rps, received_ms, result_event 또는 None)"""
        rows = self._q(
            "SELECT action, work_order_id, shaft_rps, received_ms, result_event "
            "FROM commands WHERE cmd_id = ?",
            (cmd_id,),
        )
        return rows[0] if rows else None

    def add_command(self, cmd_id, action, work_order_id, shaft_rps, received_ms) -> None:
        self._q(
            "INSERT OR IGNORE INTO commands(cmd_id, action, work_order_id, shaft_rps, received_ms)"
            " VALUES (?, ?, ?, ?, ?)",
            (cmd_id, action, work_order_id, shaft_rps, received_ms),
        )

    def finish_command(self, cmd_id: str, event: dict) -> None:
        self._q(
            "UPDATE commands SET result_event = ? WHERE cmd_id = ?",
            (json.dumps(event, ensure_ascii=False), cmd_id),
        )

    def unfinished_commands(self) -> list[tuple[str, str, str | None, float | None, int]]:
        return self._q(
            "SELECT cmd_id, action, work_order_id, shaft_rps, received_ms FROM commands "
            "WHERE result_event IS NULL ORDER BY received_ms"
        )

    # ---- meta

    def get_meta(self, key: str) -> str | None:
        rows = self._q("SELECT value FROM meta WHERE key = ?", (key,))
        return rows[0][0] if rows else None

    def set_meta(self, key: str, value: str | None) -> None:
        self._q("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))
