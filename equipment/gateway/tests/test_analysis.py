"""특징값 계산 (vibration-measurement.md 2-4·2-6), 기준선·판정, 메시지 읽기."""

import json

import numpy as np
import pytest
from gateway import protocol as P
from gateway.analysis import MIN_SAMPLES, Segment, Segmenter, axis_features, segment_features
from gateway.baseline import Baseline, Judge, build_baseline, change_ratio_ab, score
from gateway.equipment import VibrationBlock

FS = 1600.0


def _sine(fr, amps, n=MIN_SAMPLES * 2, fs=FS, noise=0.0, seed=0):
    t = np.arange(n) / fs
    x = sum(
        a * np.sin(2 * np.pi * float(k) * fr * t + 0.3 * i) for i, (k, a) in enumerate(amps.items())
    )
    return x + np.random.default_rng(seed).normal(0, noise, n) if noise else x


def test_orders_and_rms_from_known_sine():
    fr = 2.0
    x = _sine(fr, {"1": 1.0, "2": 0.5, "5.5": 0.2})
    f = axis_features(x + 9.8, FS, fr)  # 평균(중력)은 빠진다
    assert f["orders"]["1"] == pytest.approx(1 / np.sqrt(2), rel=0.03)
    assert f["orders"]["2"] == pytest.approx(0.5 / np.sqrt(2), rel=0.03)
    # 0.5X 는 1X 와 2.56 bin 떨어져 큰 1X 의 Hann 누설이 섞인다 → 따로 확인
    half = axis_features(_sine(fr, {"0.5": 0.2}), FS, fr)
    assert half["orders"]["0.5"] == pytest.approx(0.2 / np.sqrt(2), rel=0.1)
    assert f["orders"]["8"] < 0.01
    expected = np.sqrt((1 + 0.25 + 0.04) / 2)  # 5.5X 도 RMS 에 들어간다
    assert f["acc_rms"] == pytest.approx(expected, rel=0.01)
    assert f["sideband_50_ratio"] is None  # 50X 가 없음


def test_vel_rms_band_and_kurtosis():
    fr, f0 = 2.0, 50.0  # 50Hz = 25X
    x = _sine(fr, {"25": 1.0})
    f = axis_features(x, FS, fr)
    assert f["vel_rms"] == pytest.approx(1 / np.sqrt(2) / (2 * np.pi * f0), rel=0.03)
    assert f["kurtosis"] == pytest.approx(1.5, rel=0.02)  # 사인파
    assert f["crest_factor"] == pytest.approx(np.sqrt(2), rel=0.02)
    assert f["sideband_50_ratio"] is None


def test_sideband_ratio():
    fr = 2.0
    m = 0.4  # 변조 깊이 → 측대역 각각 m/2
    t = np.arange(MIN_SAMPLES * 2) / FS
    th = 2 * np.pi * fr * t
    x = np.sin(50 * th) * (1 + m * np.sin(th))
    x = x + np.random.default_rng(1).normal(0, 0.01, len(t))
    f = axis_features(x, FS, fr)
    assert f["sideband_50_ratio"] == pytest.approx(m / np.sqrt(2), rel=0.05)


def test_segment_features_share_sums_to_one():
    fr = 2.0
    s = np.stack([_sine(fr, {"1": 1.0}), _sine(fr, {"1": 0.5}), 9.8 + _sine(fr, {"1": 0.1})], 1)
    seg = Segment("S_A", "+", 0, 1, FS, fr, s, 0)
    f = segment_features(seg)
    assert sum(f["axis_share"].values()) == pytest.approx(1, abs=0.002)
    assert f["axis_share"]["x"] > f["axis_share"]["y"] > f["axis_share"]["z"]
    assert f["quality"]["samples"] == len(s)


def _block(sensor, t0, motion="CONST", direction="+", n=160, rps=2.0):
    return VibrationBlock(
        sensor, t0, FS, motion, direction, int(rps * 3200 * n / FS), np.zeros((n, 3))
    )


def test_segmenter_const_only_and_min_length():
    sg = Segmenter(3200)
    t = 0
    for _ in range(40):  # 6400 샘플 < 8192 → 버림
        sg.feed(_block("S_A", t))
        t += 100
    sg.feed(_block("S_A", t, motion="DECEL"))
    assert sg.ready(t + 5000) == []

    for _ in range(60):  # 9600 샘플
        sg.feed(_block("S_A", t))
        sg.feed(_block("S_B", t))
        t += 100
    sg.feed(_block("S_A", t, direction="-"))  # 방향이 바뀌면 닫힌다
    sg.feed(_block("S_B", t, motion="DECEL"))
    groups = sg.ready(t)
    assert len(groups) == 1 and [s.sensor for s in groups[0]] == ["S_A", "S_B"]
    seg = groups[0][0]
    assert seg.shaft_rps == pytest.approx(2.0, rel=0.01) and seg.fs_est_hz == pytest.approx(FS)
    assert seg.t_end_ms == t and len(seg.samples) == 9600


def test_segmenter_lone_sensor_after_wait():
    sg = Segmenter(3200)
    for i in range(60):
        sg.feed(_block("S_A", i * 100))
    sg.feed(_block("S_A", 6000, motion="DECEL"))
    assert sg.ready(6000) == []  # 다른 센서를 기다린다
    assert len(sg.ready(8100)) == 1


def test_judge_levels_and_state():
    j = Judge(3.0)
    seq = [1.0, 4.0, 4.0, 4.0, 5.0, 1.0]
    levels = [j.judge("S_A", s).level for s in seq]
    assert levels == ["NORMAL", "WARNING", "WARNING", "CRITICAL", "CRITICAL", "NORMAL"]
    assert j.judge("S_A", None).level is None

    j = Judge(3.0)
    entered = []
    for s in [4, 4, 4, 4, 1, 4, 4, 4]:
        entered.append(j.update_state([j.judge("S_A", s), j.judge("S_B", 0.5)]))
    assert entered == [False, False, True, False, False, False, False, True]


def test_baseline_roundtrip_and_score(tmp_path):
    feats = {
        "axes": {
            ax: {"acc_rms": 1.0, "vel_rms": 0.01, "orders": {"1": 0.7}, "kurtosis": 1.5}
            for ax in "xyz"
        },
        "acc_rms_total": 1.7,
    }
    import copy

    a = copy.deepcopy(feats)
    a["axes"]["x"]["acc_rms"] = 1.02
    bl = build_baseline("eq-lin-01", [("S_A", 2.0, "+", feats), ("S_A", 2.0, "+", a)])
    path = tmp_path / "var" / "b.json"  # 없는 폴더에도 저장된다
    bl.save(path)
    bl2 = Baseline.load(path)
    assert bl2.has_speed(2.0) and bl2.has_speed(2.05) and not bl2.has_speed(3.0)
    e = bl2.find("S_A", 2.01, "+")
    assert e.baseline_id == "bl-eq-lin-01-2rps-p-001"
    assert bl2.find("S_A", 2.0, "-") is None
    sc, rel = score(e, feats)
    assert sc < 1 and rel == pytest.approx(0, abs=1e-9)
    big = copy.deepcopy(feats)
    big["axes"]["x"]["orders"]["1"] = 2.0
    assert score(e, big)[0] > 3
    assert change_ratio_ab(0.5, 0.01) == pytest.approx(10)
    assert change_ratio_ab(None, 0.1) is None
    assert json.loads(path.read_text())["schema"] == "a201-equipment-baseline/0.1"


def test_parse_cmd():
    ok = {"schemaVersion": "1.0", "ts": 1, "equipmentId": "eq-lin-01", "cmdId": "eqc-17-5"}
    c = P.parse_cmd(
        json.dumps({**ok, "action": "RUN", "shaftRps": 2, "workOrderId": "wo-17"}), "eq-lin-01"
    )
    assert c.shaft_rps == 2.0 and c.work_order_id == "wo-17"
    c = P.parse_cmd(json.dumps({**ok, "action": "STOP", "shaftRps": 2, "extra": 1}), "eq-lin-01")
    assert c.shaft_rps is None and c.work_order_id is None
    for bad in (
        {**ok, "action": "RUN", "shaftRps": -1},
        {**ok, "action": "RUN", "shaftRps": True},
        {**ok, "action": "FLY"},
        {**ok, "action": "STOP", "ts": "1"},
        {**ok, "action": "STOP", "workOrderId": 3},
        {"ts": 1, "equipmentId": "eq-lin-01", "action": "STOP"},
    ):
        with pytest.raises(P.CommandFormatError):
            P.parse_cmd(json.dumps(bad), "eq-lin-01")
    with pytest.raises(P.CommandFormatError):
        P.parse_cmd(b"\xff", "eq-lin-01")


def test_time_and_topics():
    assert P.iso_kst(0) == "1970-01-01T09:00:00.000+09:00"
    assert P.iso_kst(1792022422500).endswith(".500+09:00")
    assert P.topic("eq-lin-01", "cmd") == "mm/v1/equipment/eq-lin-01/cmd"
    m = P.connection_msg("eq-lin-01", "MOCK", "OFFLINE", "0.1.0", ts=5)
    assert m == {
        "schemaVersion": "1.0",
        "ts": 5,
        "equipmentId": "eq-lin-01",
        "source": "MOCK",
        "connectionState": "OFFLINE",
    }
