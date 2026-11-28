"""실물 mqtt_bridge 의 단계 실행 자리 (뼈대). 아무것도 움직이지 않고 기다렸다가 보고한다.

- 단계마다(체결·점검은 볼트마다) delay [s] 를 기다린다
- STEP_FINISHED detail 에 STUB 을 남겨 서버·관제에서 실제 실행이 아님을 알 수 있게 한다
- 결과 값은 MVP 시나리오(Docs/spec/mvp-scenario.md 3.1·3.2)를 따른다 (11/17 결정):
  - 마킹을 보지 않으므로 torqueMark 는 늘 NOT_VISIBLE
  - 점검 지시(INSPECTION)의 CHECK_BOLT 는 이상 이벤트를 믿고 LOOSE_SUSPECTED
    (서버가 정비 지시를 낸다)
  - 정비 지시(MAINTENANCE) 뒤의 CHECK_BOLT 는 OK
  - FASTEN 은 실물 체결이 아직 없어 첫 볼트에서 NG(회전 0) → 단계 FAILED(FASTEN_FAILED).
    하지 않은 체결을 성공으로 남기지 않는다. 서버는 작업을 HALTED 로 둔다
- 실제 실행(주행 Nav2, 팔, 툴체인)이 생기면 단계별로 바꿔 끼운다 (mqtt_bridge.py 의 handlers)
"""

import time
from collections.abc import Callable

from mission_core import Handler, StepOutcome

STUB = "STUB"
NOT_VISIBLE = "NOT_VISIBLE"  # 마킹을 읽지 않았다 (규격 5.7)
# CHECK_BOLT 의 robotVerdict: 지시 종류마다 (MVP 시나리오 3.1·3.2). 그 밖은 판정할 수 없음
CHECK_VERDICT = {"INSPECTION": "LOOSE_SUSPECTED", "MAINTENANCE": "OK"}


def stub_handlers(delay: float, sleep: Callable[[float], None] = time.sleep) -> dict[str, Handler]:
    """규격 5.2 의 단계 6개 → stub 처리기."""

    def wait() -> float:
        """기다린 시간 [ms]"""
        t0 = time.monotonic()
        if delay > 0.0:
            sleep(delay)
        return (time.monotonic() - t0) * 1000.0

    def params(step: dict) -> dict:
        return step.get("params") or {}

    def change_bit(step, order, emit):
        wait()
        bit = params(step).get("bitId") or order.get("bitId")
        emit("BIT_CHANGE_RESULT", {"bitId": bit, "result": "OK"})
        return StepOutcome(True, detail=f"{STUB}: 비트 교체 안 함 ({bit})")

    def navigate(step, order, emit):
        wait()
        return StepOutcome(True, detail=f"{STUB}: {params(step).get('target')} 이동 안 함")

    def dock(step, order, emit):
        wait()
        equipment = params(step).get("equipmentId") or order.get("equipmentId")
        return StepOutcome(True, detail=f"{STUB}: {equipment} 도킹 안 함")

    def undock(step, order, emit):
        wait()
        return StepOutcome(True, detail=f"{STUB}: 언도킹 안 함")

    def fasten(step, order, emit):
        # 체결 기능이 없으므로 첫 볼트에서 NG 로 끝낸다 (실물이라면 재시도 뒤 같은 결과).
        # 나머지 볼트는 시도하지 않는다
        bit = params(step).get("bitId") or order.get("bitId")
        bolts = params(step).get("boltIds") or []
        if not bolts:
            return StepOutcome(False, "FASTEN_FAILED", f"{STUB}: 체결할 볼트가 없음")
        ms = wait()
        emit(
            "FASTEN_RESULT",
            {
                "equipmentId": order.get("equipmentId"),
                "boltId": bolts[0],
                "bitId": bit,
                "revolutions": 0.0,
                "stopReason": STUB,
                "torqueLimit": None,
                "bitTableVersion": None,
                "durationMs": int(ms),
                "result": "NG",
            },
        )
        return StepOutcome(
            False, "FASTEN_FAILED", f"{STUB}: 체결 기능 없음, {bolts[0]} 돌리지 않음 (NG)"
        )

    def check_bolt(step, order, emit):
        bolts = params(step).get("boltIds") or []
        verdict = CHECK_VERDICT.get(order.get("orderType"), "UNKNOWN")
        for bolt in bolts:
            wait()
            emit(
                "INSPECTION_RESULT",
                {
                    "equipmentId": order.get("equipmentId"),
                    "boltId": bolt,
                    "torqueMark": NOT_VISIBLE,
                    "robotVerdict": verdict,
                    "evidence": [],
                },
            )
        return StepOutcome(
            True, detail=f"{STUB}: 볼트 {len(bolts)}개 마킹 안 봄 ({NOT_VISIBLE}·{verdict})"
        )

    return {
        "CHANGE_BIT": change_bit,
        "NAVIGATE": navigate,
        "DOCK": dock,
        "UNDOCK": undock,
        "FASTEN": fasten,
        "CHECK_BOLT": check_bolt,
    }
