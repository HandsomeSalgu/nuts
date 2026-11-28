"""명령 검사·결과 이벤트 (equipment-protocol.md 4.4, 5.2, 5.3, 6장)."""

from conftest import EQ, Harness
from gateway.store import Store


def test_restart_flow_done_events(harness):
    h = harness
    h.cmd("ENABLE", "eqc-17-3")
    done = h.result("eqc-17-3")
    assert done["type"] == "CMD_DONE" and done["mode"] == "NO_HOME"
    assert done["action"] == "ENABLE" and done["workOrderId"] == "wo-1"
    for k in ("schemaVersion", "ts", "equipmentId", "source", "eventId"):
        assert k in done
    assert done["source"] == "MOCK" and done["equipmentId"] == EQ
    assert "reason" not in done  # 다른 type 의 필드는 넣지 않는다

    h.cmd("HOME", "eqc-17-4")
    assert h.result("eqc-17-4") is None  # 진행 중
    h.run_until(lambda: h.result("eqc-17-4") is not None, 60_000)
    assert h.result("eqc-17-4")["mode"] == "IDLE"
    types = [e["type"] for e in h.events()]
    assert types.index("HOMED") < len(types) - 1  # HOMED 뒤에 CMD_DONE
    homed = h.events("HOMED")[0]
    assert homed["homeErrorSteps"] is None and homed["microstep"] == 16

    h.cmd("RUN", "eqc-17-5", shaftRps=2.0)
    h.run_until(lambda: h.result("eqc-17-5") is not None, 30_000)
    done = h.result("eqc-17-5")
    assert done["type"] == "CMD_DONE" and done["mode"] == "RUNNING"
    st = h.gw.state_msg()
    assert st["shaftRps"] == 2.0 and st["targetRps"] == 2.0 and st["lastCmdId"] == "eqc-17-5"


def test_invalid_state(harness):
    harness.cmd("HOME", "eqc-1-1")
    r = harness.result("eqc-1-1")
    assert r["type"] == "CMD_REJECTED" and r["reason"] == "INVALID_STATE"
    assert r["mode"] == "DISABLED" and r["detail"]


def test_no_baseline_speed(harness):
    harness.home()
    harness.cmd("RUN", "eqc-1-1", shaftRps=5.0)
    r = harness.result("eqc-1-1")
    assert r["type"] == "CMD_REJECTED" and r["reason"] == "NO_BASELINE_SPEED"


def test_no_baseline_rejects_every_run():
    h = Harness(baseline=None)
    h.home()
    h.cmd("RUN", "eqc-1-1", shaftRps=2.0)
    assert h.result("eqc-1-1")["reason"] == "NO_BASELINE_SPEED"


def test_bad_format(harness):
    harness.cmd(raw="not json")
    r = harness.events("CMD_REJECTED")[-1]
    assert r["reason"] == "BAD_FORMAT" and r["cmdId"] is None and r["action"] is None

    harness.cmd("ENABLE", "eqc-1-2", equipmentId="eq-other")
    r = harness.result("eqc-1-2")
    assert r["reason"] == "BAD_FORMAT" and r["action"] == "ENABLE"

    harness.cmd("JUMP", "eqc-1-3")
    assert harness.result("eqc-1-3")["reason"] == "BAD_FORMAT"

    harness.cmd("RUN", "eqc-1-4")  # shaftRps 없음
    assert harness.result("eqc-1-4")["reason"] == "BAD_FORMAT"
    assert harness.gw.state_msg()["lastCmdId"] == "eqc-1-4"  # 거절도 lastCmdId


def test_already_there_is_done(harness):
    harness.cmd("DISABLE", "eqc-1-1")
    assert harness.result("eqc-1-1")["type"] == "CMD_DONE"
    harness.home()
    harness.cmd("STOP", "eqc-1-2")
    r = harness.result("eqc-1-2")
    assert r["type"] == "CMD_DONE" and r["mode"] == "IDLE"
    harness.cmd("ENABLE", "eqc-1-3")
    assert harness.result("eqc-1-3")["type"] == "CMD_DONE"


def test_duplicate_cmd_id_is_not_rerun(harness):
    h = harness
    h.cmd("ENABLE", "eqc-1-1")
    first = h.result("eqc-1-1")
    h.cmd("DISABLE", "eqc-1-1")  # 같은 cmdId, 다른 내용이어도 다시 실행하지 않는다
    again = h.events("CMD_DONE")
    assert len(again) == 2 and again[1]["eventId"] == first["eventId"]
    assert h.eq.snapshot().mode == "NO_HOME"

    h.cmd("HOME", "eqc-1-2")
    h.cmd("HOME", "eqc-1-2")  # 진행 중 → 무시, 결과는 한 번
    h.run_until(lambda: h.result("eqc-1-2") is not None, 60_000)
    h.run(500)
    assert len([e for e in h.events() if e.get("cmdId") == "eqc-1-2"]) == 1


def test_superseded(harness):
    h = harness
    h.home()
    h.cmd("RUN", "eqc-1-1", shaftRps=2.0)
    h.run(100)
    h.cmd("PARK", "eqc-1-2")
    r = h.result("eqc-1-1")
    assert r["type"] == "CMD_FAILED" and r["reason"] == "SUPERSEDED" and r["detail"] == "eqc-1-2"
    h.run_until(lambda: h.result("eqc-1-2") is not None, 60_000)
    assert h.result("eqc-1-2")["type"] == "CMD_DONE"
    assert h.gw.state_msg()["parked"] is True


def test_fault_during_command(harness):
    h = harness
    h.home()
    h.cmd("RUN", "eqc-1-1", shaftRps=2.0)
    h.run(200)
    h.eq.inject_fault("HOME_SWITCH_DURING_RUN", "test")
    h.run(20)
    r = h.result("eqc-1-1")
    assert r["type"] == "CMD_FAILED" and r["reason"] == "FAULT"
    assert r["detail"] == "HOME_SWITCH_DURING_RUN" and r["mode"] == "FAULT"
    fault = h.events("EQUIPMENT_FAULT")[0]["fault"]
    assert fault == {"code": "HOME_SWITCH_DURING_RUN", "detail": "test"}
    st = h.gw.state_msg()
    assert st["mode"] == "FAULT" and st["fault"]["code"] == "HOME_SWITCH_DURING_RUN"

    h.cmd("ENABLE", "eqc-1-2")
    assert h.result("eqc-1-2")["reason"] == "INVALID_STATE"
    h.cmd("CLEAR_FAULT", "eqc-1-3")
    h.run(20)
    r = h.result("eqc-1-3")
    assert r["type"] == "CMD_DONE" and r["mode"] == "DISABLED"


def test_mcu_link(harness):
    h = harness
    h.cmd("ENABLE", "eqc-1-1")
    h.cmd("HOME", "eqc-1-2")
    h.run(100)
    h.eq.set_mcu_link(False)
    h.run(20)
    r = h.result("eqc-1-2")
    assert r["type"] == "CMD_FAILED" and r["reason"] == "MCU_LINK_LOST" and r["mode"] == "UNKNOWN"
    link = h.events("LINK_CHANGED")[0]["link"]
    assert link == {"target": "MCU", "status": "LOST"}
    st = h.gw.state_msg()
    assert st["mode"] == "UNKNOWN" and st["links"]["mcu"] == "LOST" and st["position"] is None

    h.cmd("DISABLE", "eqc-1-3")
    assert h.result("eqc-1-3")["reason"] == "MCU_UNREACHABLE"


def test_timeout_only_reports(baseline):
    h = Harness(baseline, timeouts_s={"HOME": 0.5})
    h.cmd("ENABLE", "eqc-1-1")
    h.cmd("HOME", "eqc-1-2")
    h.run(600)
    r = h.result("eqc-1-2")
    assert r["type"] == "CMD_FAILED" and r["reason"] == "TIMEOUT"
    assert h.eq.snapshot().mode == "HOMING"  # 설비는 건드리지 않는다


def test_results_survive_restart(tmp_path, baseline):
    db = tmp_path / "gw.sqlite3"
    h1 = Harness(baseline, store=Store(db))
    h1.cmd("ENABLE", "eqc-1-1")
    first = h1.result("eqc-1-1")
    h1.cmd("HOME", "eqc-1-2")  # 끝나기 전에 재시작
    h1.store.close()

    h2 = Harness(baseline, store=Store(db))
    h2.cmd("ENABLE", "eqc-1-1")
    assert h2.events("CMD_DONE")[-1]["eventId"] == first["eventId"]
    assert h2.gw.cmds.active is not None and h2.gw.cmds.active.cmd.cmd_id == "eqc-1-2"
    assert h2.gw.state_msg()["lastCmdId"] == "eqc-1-1"
