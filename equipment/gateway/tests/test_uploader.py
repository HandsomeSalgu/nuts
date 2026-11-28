"""HTTP 6.4·7.1 올리기와 재전송 (가짜 백엔드 상대)."""

import threading

import pytest
from gateway.devtools.fake_backend import serve
from gateway.store import Store
from gateway.uploader import ANOMALY_PATH, Uploader, vibration_path


@pytest.fixture
def backend():
    servers = []

    def start(device_key=None):
        server, rec = serve(0, device_key=device_key)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}/dev", rec

    yield start
    for s in servers:
        s.shutdown()
        s.server_close()


def _sample(at="2026-10-21T10:40:42.500+09:00", sensor="S_A"):
    axis = {
        "acc_rms": 0.4,
        "vel_rms": 0.0003,
        "orders": {k: 0.001 for k in ("0.5", *map(str, range(1, 11)))},
        "sideband_50_ratio": None,
        "kurtosis": 2.2,
        "crest_factor": 2.5,
    }
    return {
        "sensor_id": sensor,
        "measured_at": at,
        "source": "MOCK",
        "level": "NORMAL",
        "operating": {"shaft_rps": 2.0, "direction": "+"},
        "features": {"axes": {"x": axis, "y": axis, "z": axis}},
    }


ANOMALY = {
    "external_id": "0a7e9c41-2d3b-4c8e-8f1a-5b6c7d8e9f01",
    "equipment_id": "eq-lin-01",
    "detected_at": "2026-10-21T10:40:41.500+09:00",
    "level": "CRITICAL",
    "source": "MOCK",
    "detail": {"anomaly_score": 26.3},
}


def test_sends_in_order_and_drops_on_success(backend):
    url, rec = backend()
    store = Store(":memory:")
    up = Uploader(store, url)
    up.enqueue(vibration_path("eq-lin-01"), {"samples": [_sample(), _sample(sensor="S_B")]})
    up.enqueue(ANOMALY_PATH, ANOMALY)
    up.enqueue(ANOMALY_PATH, ANOMALY)  # 재전송 → 200, 같은 응답
    for _ in range(3):
        assert up.send_once() == 0.0
    assert store.http_count() == 0
    assert [s["sensor_id"] for s in rec.samples] == ["S_A", "S_B"]
    assert list(rec.anomalies) == [ANOMALY["external_id"]]


def test_retries_on_server_error(backend):
    url, rec = backend()
    rec.fail_next = 1
    store = Store(":memory:")
    up = Uploader(store, url)
    up.enqueue(ANOMALY_PATH, ANOMALY)
    assert up.send_once() == 1.0  # 1 s 뒤 다시
    assert store.http_count() == 1 and rec.anomalies == {}
    assert up.send_once() > 0  # 아직 기다리는 중
    store.retry_http(store.next_http()[0], 0)  # 기다림을 건너뛴다
    assert up.send_once() == 0.0
    assert store.http_count() == 0 and len(rec.anomalies) == 1


def test_connection_refused_is_retried():
    store = Store(":memory:")
    up = Uploader(store, "http://127.0.0.1:9")  # 닫힌 포트
    up.enqueue(ANOMALY_PATH, ANOMALY)
    assert up.send_once() >= 1.0
    assert store.http_count() == 1


def test_client_error_is_dropped(backend):
    url, rec = backend()
    store = Store(":memory:")
    up = Uploader(store, url)
    up.enqueue(vibration_path("eq-lin-01"), {"samples": [_sample(at="2026-10-21T01:40:42Z")]})
    assert up.send_once() == 0.0
    assert store.http_count() == 0 and rec.samples == []


def test_device_key_header(backend):
    url, rec = backend(device_key="test-key")
    store = Store(":memory:")
    Uploader(store, url, None).enqueue(ANOMALY_PATH, ANOMALY)
    Uploader(store, url, None).send_once()  # 키 없음 → 401 → 버림
    assert rec.anomalies == {}
    up = Uploader(store, url, "test-key")
    up.enqueue(ANOMALY_PATH, ANOMALY)
    up.send_once()
    assert len(rec.anomalies) == 1


def test_on_drop_called_for_dropped_requests(backend):
    url, rec = backend(device_key="test-key")
    store = Store(":memory:")
    dropped = []
    up = Uploader(store, url, None)
    up.on_drop = lambda path, status: dropped.append((path, status))
    up.enqueue(ANOMALY_PATH, ANOMALY)
    up.send_once()
    assert dropped == [(ANOMALY_PATH, 401)]

    ok = Uploader(store, url, "test-key")
    ok.on_drop = lambda path, status: dropped.append((path, status))
    ok.enqueue(ANOMALY_PATH, ANOMALY)
    ok.send_once()
    assert len(dropped) == 1  # 성공하면 부르지 않는다


def test_background_thread_delivers(backend):
    url, rec = backend()
    store = Store(":memory:")
    up = Uploader(store, url)
    up.start()
    try:
        up.enqueue(ANOMALY_PATH, ANOMALY)
        for _ in range(50):
            if rec.anomalies:
                break
            threading.Event().wait(0.05)
    finally:
        up.stop()
    assert len(rec.anomalies) == 1
