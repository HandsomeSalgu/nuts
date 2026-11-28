# mock_server

로봇 단독 시험용 가짜 서버 (software-architecture.md 8장의 `tools/mock_server`).
MQTT로 지시(`order`)를 보내고 로봇의 `state`·`event`를 받아 [통신 규격](../../../Docs/spec/robot-server-protocol.md) v0.4대로 검사한다.
백엔드 MQTT 연동이 붙기 전에 시뮬 로봇(`sim-01`, [robot_isaac/sim_mission.py](../../src/robot_isaac/README.md#mqtt-지시-실행-이번-주-mvp))과 명령 → 결과 반환을 확인하는 데 쓴다.

| 파일 | 내용 |
| --- | --- |
| `run.py` | 지시 보내기·응답 모으기·검사 결과 출력. 통과하고 지시가 `COMPLETED`면 종료 코드 0 |
| `checks.py` | 지시 만들기(규격 4.4·5.1), 응답 검사(`OrderWatch`), 판정(task-state.md 4장). MQTT 없음 |
| `test_checks.py` | `checks.py` 단위 테스트 (저장소 루트 `pytest -q`) |
| `broker_up.sh` | 시험용 EMQX 브로커(규격 7장 D-2)를 도커로 띄운다. 익명 허용, 기본 `127.0.0.1:1883` |

필요한 것: Python 3.10+, `paho-mqtt` (Ubuntu 24.04는 `sudo apt install python3-paho-mqtt`, 1.6·2.x 모두 동작).

## 사용

```bash
./broker_up.sh                                   # 브로커 (한 번)
python3 run.py --broker localhost maintenance    # 정비 지시 1건 (eq-lin-01-b01, HEX3)
python3 run.py --broker localhost inspection     # 점검 지시 (그 설비 볼트 전부)
python3 run.py --broker localhost return         # 복귀 지시
python3 run.py --broker localhost flow           # 점검 → 판정 → 비트마다 정비 → 복귀
python3 run.py --broker localhost --robot-id mm-01 teleop          # 원격 조작 (명령은 모두 0)
python3 run.py --broker localhost --robot-id mm-01 teleop --move   # ⚠️ shoulder_pan 을 1초 움직인다
```

`teleop` ([원격 조작 규격](../../../Docs/spec/teleop-protocol.md) v0.7, 실물 `mqtt_bridge`):
`teleopStart` → `actionStates` `FINISHED`·`TELEOP_STARTED`·`state.teleop` → JOINT 명령 `--commands`개(기본 20, 50 ms, 기본 모두 0)
→ `state.teleop.lastSeq` → `teleop/locate` (320, 240) 답 → `telemetry/teleop/aim`·`telemetry/joints` 모양 → `teleopEnd` → `TELEOP_ENDED`.
규격 검사가 통과하면 종료 코드 0. `telemetry/#` 도 구독한다 (QoS 0).

- 체결 볼트 표는 백엔드 `application.yml`의 `a201.bolts`와 같은 임시 값(`checks.DEFAULT_BOLTS`)이다.
- 클라이언트 ID는 `mock-server`다. 백엔드(`backend-{환경}`)와 겹치지 않는다.
- `order`에 MQTT 5 메시지 만료 3초를 건다. 연결할 때 `mm/v1/server/connection`에 `ONLINE`(retain)을 내고, Last Will로 `CONNECTIONBROKEN`을 걸어 둔다.

검사하는 것:

| 항목 | 기준 |
| --- | --- |
| 수락 | 5초 안에 `state.orderId`가 그 지시이거나 그 지시의 `STEP_*`가 온다. 거절이면 `rejectedOrder.reason`을 출력한다 (규격 6.1) |
| 이벤트 공통 필드 | `schemaVersion`, 정수 ms `ts`, `robotId`, `eventId`, `workOrderId` (4.3) |
| `eventCount` | `ORDER_FINISHED`의 값이 받은 이벤트 수(`ORDER_FINISHED` 제외, `eventId` 중복 제거)와 같다. 모자라면 10초 기다린다 |
| 단계 | 실패한 단계까지 모든 단계에 `STEP_STARTED`·`STEP_FINISHED`가 있고 `action`이 맞다. 실패면 `failureCode`가 있다 |
| 결과 이벤트 | 성공한 `CHANGE_BIT`에 `BIT_CHANGE_RESULT`, `FASTEN`·`CHECK_BOLT`에 볼트마다 `FASTEN_RESULT`·`INSPECTION_RESULT` |

`flow`는 서버를 흉내만 낸다. 서버 단계(승인, 사전 검증, 설비 정지·재가동)는 없고, 응답 없음이나 정비 뒤 확인 실패가 나면 "서버라면 HALTED"라고 출력하고 멈춘다.

## 11/02 확인 (GCP VM, Isaac 6.2, 로봇 station_2 앞 스폰)

| 명령 | 결과 |
| --- | --- |
| `maintenance` | `COMPLETED`, 규격 검사 통과. 수락 0.05 s, 이벤트 13개. FASTEN 팔 동작 17.9 s (접근·닿기·물러나기, 끝 오차 0.3 mm), 전체 34.5 s |
| `flow` (풀림 없음) | 점검 `COMPLETED` → 판정 `NO_ISSUE` → 복귀 → 작업 `DISMISSED` |
| `flow` (`loose_bolts: [eq-lin-01-b01]`) | 판정 `LOOSE` (HEX3: b01) → 정비 `COMPLETED`, 정비 뒤 확인 OK → 복귀 → 작업 `COMPLETED` |
