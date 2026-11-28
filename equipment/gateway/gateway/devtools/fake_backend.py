"""백엔드 6.4·7.1 끝점 흉내 (로컬 시험용). 백엔드에 끝점이 생기기 전까지 쓴다.

  uv run python -m gateway.devtools.fake_backend --port 8080

- `POST /api/equipment/{id}/vibration-samples` → 202 `{"accepted": n}` (api.md 6.4)
- `POST /api/anomaly-events` → 201 `{"id", "task_id", "disposition": "TASK_CREATED"}`,
  같은 `external_id` 면 200 과 처음 응답 (api.md 7.1)
- 경로 앞에 붙은 것(`/dev`)은 무시한다. 형식이 틀리면 400 Problem Details.
- 환경 변수 `FAKE_BACKEND_DEVICE_KEY` 가 있으면 `Authorization: Bearer` 를 확인한다 (9.2).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("fake_backend")

ISO_KST = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?\+09:00$")
VIB = re.compile(r"/api/equipment/([a-z0-9_-]{1,50})/vibration-samples$")
ANOMALY = re.compile(r"/api/anomaly-events$")


class Recorder:
    """받은 것 (테스트가 들여다본다)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.samples: list[dict] = []  # 6.4 sample 에 equipment_id 를 붙인 것
        self.sample_keys: set[tuple] = set()
        self.anomalies: dict[str, dict] = {}  # external_id → 요청
        self.responses: dict[str, dict] = {}
        self.fail_next = 0  # 시험용: 다음 n 번은 503


def _check_sample(s: dict) -> str | None:
    if s.get("sensor_id") not in ("S_A", "S_B"):
        return "sensor_id"
    if not isinstance(s.get("measured_at"), str) or not ISO_KST.match(s["measured_at"]):
        return "measured_at"
    if s.get("source") not in ("REAL", "MOCK", "SIM"):
        return "source"
    if s.get("level") not in (None, "NORMAL", "WARNING", "CRITICAL"):
        return "level"
    op = s.get("operating") or {}
    if not isinstance(op.get("shaft_rps"), (int, float)) or op.get("direction") not in ("+", "-"):
        return "operating"
    f = s.get("features")
    if not isinstance(f, dict) or set(f.get("axes", {})) != {"x", "y", "z"}:
        return "features.axes"
    for ax in f["axes"].values():
        if set(ax.get("orders", {})) != {"0.5", *map(str, range(1, 11))}:
            return "features.axes.orders"
    return None


def make_handler(rec: Recorder, device_key: str | None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

        def _send(self, status: int, body: dict, problem: bool = False):
            data = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            ctype = "application/problem+json" if problem else "application/json"
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _problem(self, status: int, code: str, detail: str):
            title = {400: "Bad Request", 401: "Unauthorized", 404: "Not Found"}.get(status, "Error")
            body = {"title": title, "status": status, "detail": detail, "code": code}
            body["instance"] = self.path
            self._send(status, body, problem=True)

        def do_POST(self):  # noqa: N802 (http.server 이름)
            # 거절하더라도 본문을 먼저 다 읽는다. 읽지 않은 데이터가 남은 채 연결을 닫으면
            # Windows 는 RST 를 보내서, 클라이언트가 401·503 대신 연결 끊김(WinError 10053)을 받는다
            try:
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            except ValueError:
                raw = b""
            with rec.lock:
                if rec.fail_next > 0:
                    rec.fail_next -= 1
                    self._problem(503, "INTERNAL_ERROR", "시험용 실패")
                    return
            if device_key and self.headers.get("Authorization") != f"Bearer {device_key}":
                self._problem(401, "UNAUTHENTICATED", "장치 키가 없거나 틀림")
                return
            try:
                body = json.loads(raw)
            except ValueError:
                self._problem(400, "INVALID_REQUEST", "JSON 이 아님")
                return
            if m := VIB.search(self.path):
                self._vibration(m.group(1), body)
            elif ANOMALY.search(self.path):
                self._anomaly(body)
            else:
                self._problem(404, "NOT_FOUND", "없는 경로")

        def _vibration(self, eq_id: str, body: dict):
            samples = body.get("samples")
            if not isinstance(samples, list) or not samples:
                self._problem(400, "INVALID_REQUEST", "samples: 비어 있을 수 없습니다")
                return
            for s in samples:
                bad = _check_sample(s)
                if bad:
                    self._problem(400, "INVALID_REQUEST", f"samples.{bad}: 형식이 틀림")
                    return
            with rec.lock:
                for s in samples:
                    key = (eq_id, s["sensor_id"], s["measured_at"])
                    if key not in rec.sample_keys:
                        rec.sample_keys.add(key)
                        rec.samples.append({"equipment_id": eq_id, **s})
            for s in samples:
                f = s["features"]
                log.info(
                    "6.4 %s %s %s 단계=%s 점수=%s",
                    eq_id,
                    s["sensor_id"],
                    s["measured_at"],
                    s["level"],
                    f.get("anomaly_score"),
                )
            self._send(202, {"accepted": len(samples)})

        def _anomaly(self, body: dict):
            ext = body.get("external_id")
            need = ("external_id", "equipment_id", "detected_at", "level", "source", "detail")
            missing = [k for k in need if body.get(k) is None]
            if missing or not ISO_KST.match(str(body.get("detected_at"))):
                self._problem(
                    400, "INVALID_REQUEST", f"{(missing or ['detected_at'])[0]}: 형식이 틀림"
                )
                return
            with rec.lock:
                if ext in rec.responses:
                    resp, status = rec.responses[ext], 200
                else:
                    resp = {
                        "id": len(rec.responses) + 1,
                        "task_id": 100 + len(rec.responses),
                        "disposition": "TASK_CREATED",
                    }
                    rec.responses[ext] = resp
                    rec.anomalies[ext] = body
                    status = 201
            log.warning("7.1 이상 이벤트 %s → %s %s", ext, status, resp)
            self._send(status, resp)

    return Handler


def serve(port: int = 0, host: str = "127.0.0.1", device_key: str | None = None):
    """(server, recorder) 를 돌려준다. server.serve_forever() 는 부르는 쪽이."""
    rec = Recorder()
    server = ThreadingHTTPServer((host, port), make_handler(rec, device_key))
    return server, rec


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    server, _ = serve(args.port, args.host, os.environ.get("FAKE_BACKEND_DEVICE_KEY") or None)
    log.info("가짜 백엔드 http://%s:%d", args.host, server.server_address[1])
    server.serve_forever()


if __name__ == "__main__":
    main()
