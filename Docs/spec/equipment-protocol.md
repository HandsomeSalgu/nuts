# 설비–서버 통신 규격

> **상태: 초안 v0.1** (2026-11-03, 박민영) 설비 게이트웨이, 관련  설비 데이터
>
> 설비 게이트웨이(관제 PC, NUCLEO #1이 USB로 붙음)와 백엔드 서버가 MQTT로 주고받는 메시지의 기준 문서다. 통신 규격 D-14의 답이다.
> 원문은 HW가 정리한 "설비 ↔ 서버 인터페이스 규약 1.0"(2026-10-29)이다. 원문의 연결·상태·이벤트·명령 부분을 [로봇–서버 통신 규격](robot-server-protocol.md)의 규칙에 맞춰 옮겼다. 원문과 다른 점은 [10장](#10-원문과-다른-점)에 모았다.
> 진동 요약과 이상 이벤트는 MQTT가 아니라 HTTP로 보낸다 ([API 명세](api.md) 6.4, 7.1).
> 구현과 이 문서가 다르면 코드를 임의로 맞추지 말고 이 문서를 고치는 MR을 먼저 올린다.
>
> 검토 요청: BE(-100, -102, -153) · HW(-61, 펌웨어) · AI(-89, -90)

## 목차

1. [범위](#1-범위)
2. [기본 원칙](#2-기본-원칙)
3. [토픽](#3-토픽)
4. [메시지](#4-메시지)
5. [값 목록](#5-값-목록)
6. [신뢰성](#6-신뢰성)
7. [브로커 연결](#7-브로커-연결)
8. [재가동 예시](#8-재가동-예시)
9. [결정 필요](#9-결정-필요)
10. [원문과 다른 점](#10-원문과-다른-점)
11. [변경 이력](#11-변경-이력)

---

## 1. 범위

| 포함 | 제외 (다른 곳에서 정한다) |
| --- | --- |
| 게이트웨이 ↔ 서버 MQTT 메시지: `connection`, `state`, `event`, `cmd` | 진동 요약·이상 이벤트 (HTTP, [API 명세](api.md) 6.4·7.1) |
| 설비 모드, 명령, 명령 결과·거절 이유, 고장 코드 | 게이트웨이 ↔ NUCLEO #1 시리얼 프레임 (`interfaces/mcu/messages.yaml`, 펌웨어 담당) |
| 게이트웨이 브로커 계정과 토픽 권한 | 서버가 언제 어떤 명령을 보내는지 ([task-state.md](task-state.md) 7장) |
| | 게이트웨이가 명령을 받고 설비를 움직이는 방식 (명령 중계, 사람이 작성. 아래 2장) |
| | 진동 분석 방법: 등속 구간, 스펙트럼, 특징값, 기준선 (`Docs/hardware_docs/docs/vibration-measurement.md`) |

## 2. 기본 원칙

- **이 문서는 메시지 형식과 서버·게이트웨이가 지킬 약속만 정한다.**
- **게이트웨이가 하는 일** (요구사항 NFR-06 ①, 아키텍처 7-1)
  - 시리얼로 받은 진동 블록에서 등속 구간만 골라 특징값·이상 점수를 계산한다. 원본 파형은 서버에 보내지 않는다 ([ERD](erd.md) E-2).
  - 진동 요약은 등속 구간마다 HTTP 6.4로, 이상 판정(점수가 임계값을 연속 3번 넘음)은 HTTP 7.1로 보낸다.
  - 설비 상태와 명령 결과는 이 문서의 MQTT로 보낸다. 서버의 명령을 형식·모드만 검사해 NUCLEO #1에 넘긴다. 판단하지 않는다.
- **명령 중계는 사람이 작성한다.** 설비 모터를 움직이는 부분이다 (CLAUDE.md "모터 제어"). 이 문서는 메시지와 결과 규칙만 정하고, 시리얼로 보내는 방법·시간 초과·연결이 끊겼을 때의 동작은 구현할 때 사람이 정한다.
- 나머지 규칙은 [로봇–서버 통신 규격](robot-server-protocol.md) 2장과 같다.
  - 단위는 SI다. 회전 속도만 `…Rps`(회전/초)다.
  - 시각은 UTC epoch 밀리초(정수)다. 받은 시각이 아니라 **일이 생긴 시각**이다. 관제 PC는 서버와 같은 시간 서버에 맞춘다.
  - 필드 이름은 camelCase, 값 목록은 대문자 스네이크다. HTTP API는 snake_case다.
  - 인코딩은 UTF-8 JSON이고, 메시지 하나가 JSON 객체 하나다.
  - 받는 쪽은 모르는 필드를 무시한다. 필드만 더하면 `schemaVersion`의 소수점 자리를, 하위 호환이 깨지면 토픽의 `v1`을 올린다.
  - `null`은 "알 수 없음·해당 없음"이다. 0과 다르다.
- 모든 메시지에 `schemaVersion`, `ts`, `equipmentId`를 넣는다. 이 문서의 `schemaVersion`은 `"1.0"`이다. 게이트웨이가 보내는 메시지에는 `source`도 넣는다 (5.1).
- **ID**
  - 설비 ID의 원본은 서버 등록부다 ([API 명세](api.md) 6.3). 형식은 영문 소문자·숫자·`-`·`_`, 50자 이하다 ([API 명세](api.md) 2.2). 모형 설비는 `eq-lin-01`이다.
  - 메시지의 `equipmentId`는 토픽의 `{equipmentId}`와 같아야 한다. 다르면 받는 쪽이 버린다 (명령이면 `CMD_REJECTED` `BAD_FORMAT`).
  - 명령 ID `cmdId`는 서버가 만든다. 형식은 `eqc-{작업 ID}-{순번}`이다 (예: `eqc-17-1`, [task-state.md](task-state.md) 7.2).
  - 이벤트 ID `eventId`는 게이트웨이가 만드는 UUID다.

## 3. 토픽

`{equipmentId}`는 설비 ID다.

| 토픽 | 방향 | QoS | retain | 언제 | 서버가 하는 일 |
| --- | --- | --- | --- | --- | --- |
| `mm/v1/equipment/{equipmentId}/connection` | 게이트웨이 → 서버 | 1 | O | 접속·종료, Last Will | 연결 기록, 관제 표시. 끊기면 설비 명령은 실패로 본다 ([4.1](#41-connection-게이트웨이-서버)) |
| `mm/v1/equipment/{equipmentId}/state` | 게이트웨이 → 서버 | 1 | O | 변화 시 + 움직이는 동안 1Hz + 다시 접속했을 때 | 최신값을 메모리에 두고 관제에 보낸다. 설비 정지 확인 ([4.2](#42-state-게이트웨이-서버)) |
| `mm/v1/equipment/{equipmentId}/event` | 게이트웨이 → 서버 | 1 | X | 발생 시 | 명령 결과를 반영하고 기록한다 ([4.3](#43-event-게이트웨이-서버)) |
| `mm/v1/equipment/{equipmentId}/cmd` | 서버 → 게이트웨이 | 1 | X | 명령 시 | [4.4](#44-cmd-서버-게이트웨이) |

- 서버는 `mm/v1/equipment/+/connection`, `mm/v1/equipment/+/state`, `mm/v1/equipment/+/event`를 세션을 유지하는 연결로 구독한다. 로봇 토픽 구독(`mm/v1/+/state` 등)은 한 단계만 맞으므로 설비 토픽과 섞이지 않는다.
- 로봇도 설비 `state`를 구독해 체결 전에 설비가 멈췄는지 확인한다 (통신 규격 3장, `NG_EQUIPMENT_RUNNING`).
- 원문의 `telemetry/vibration`(진동 특징값)은 MQTT로 보내지 않는다. 진동 요약은 HTTP 6.4로 보낸다 ([10장](#10-원문과-다른-점)).

## 4. 메시지

### 4.1 `connection` (게이트웨이 → 서버)

```json
{ "schemaVersion": "1.0", "ts": 1792022380000, "equipmentId": "eq-lin-01", "source": "REAL",
  "connectionState": "ONLINE", "gatewayVersion": "0.1.0" }
```

| `connectionState` | 누가 언제 | 서버 |
| --- | --- | --- |
| `ONLINE` | 게이트웨이가 접속한 직후 (retain) | 연결 기록, 관제 표시 |
| `OFFLINE` | 게이트웨이가 정상 종료하기 전 | 연결 기록, 관제 '연결 끊김'. 기다리던 명령은 실패 |
| `CONNECTIONBROKEN` | 비정상 종료 때 브로커가 Last Will로 | 위와 같음 |

- 값은 로봇 `connection`과 같다 (통신 규격 4.1, D-10).
- `gatewayVersion`은 `ONLINE`일 때만 넣는다.
- Last Will은 접속할 때 맡겨 둔 메시지라 `ts`가 접속한 때다. 서버는 `CONNECTIONBROKEN`의 시각을 받은 시각으로 기록한다.
- retain이라 서버가 다시 붙으면 같은 값을 또 받는다. 마지막 기록과 같으면 기록하지 않는다.
- 게이트웨이가 끊겨도 설비는 마지막 명령대로 계속 돌 수 있다. 끊김은 "설비가 멈췄다"가 아니다.

### 4.2 `state` (게이트웨이 → 서버)

바뀔 때, 움직이는 동안(`HOMING`·`RUNNING`·`PARKING`) 1Hz, 다시 접속했을 때 보낸다. retain이다.

```json
{
  "schemaVersion": "1.0",
  "ts": 1792022422000,
  "equipmentId": "eq-lin-01",
  "source": "REAL",
  "mode": "RUNNING",
  "homed": true,
  "position": 0.0412,
  "shaftRps": 2.0,
  "direction": "+",
  "targetRps": 2.0,
  "parked": false,
  "lastCmdId": "eqc-17-5",
  "fault": null,
  "links": { "mcu": "OK", "sA": "OK", "sB": "OK" },
  "firmwareVersion": "equip_fw 0.1.0"
}
```

| 필드 | 설명 |
| --- | --- |
| `mode` | 설비 모드 ([5.2](#52-설비-모드-mode)) |
| `homed` | 원점이 있음. `UNKNOWN`이면 `false` |
| `position` | 원점 기준 위치(m). 원점이 없거나 `UNKNOWN`이면 `null` |
| `shaftRps` | 지금 축 회전 속도(회전/초, 스텝 수로 계산). 멈춤 0, `UNKNOWN`이면 `null` |
| `direction` | `"+"`·`"-"`, 멈춤이면 `null` |
| `targetRps` | `RUN` 명령 속도. `RUN`이 아니면 `null` |
| `parked` | 주차 위치에 멈춰 있음 |
| `lastCmdId` | 마지막으로 받은 명령(거절 포함). 없으면 `null` |
| `fault` | `FAULT`일 때만 `{ "code", "ts", "detail" }` ([5.4](#54-고장-코드-faultcode)). 아니면 `null` |
| `links` | 연결 상태. `mcu`(게이트웨이–NUCLEO)는 `OK`·`LOST`, 센서 `sA`·`sB`는 `OK`·`LOST`·`UNKNOWN` |
| `firmwareVersion` | 모르면 `null` |

- **정비해도 되는 조건:** `connection`이 `ONLINE`이고 `mode`가 `DISABLED`, 또는 `IDLE`이면서 `parked = true`. 서버의 설비 정지는 `DISABLED`까지 확인한다 ([task-state.md](task-state.md) 7.2).
- 서버는 `ts`가 받은 값보다 오래된 `state`를 버린다.

### 4.3 `event` (게이트웨이 → 서버)

공통 필드

| 필드 | 설명 |
| --- | --- |
| `schemaVersion`, `ts`, `equipmentId`, `source` | 공통 |
| `eventId` | 게이트웨이가 만드는 UUID. 같은 이벤트를 다시 보내도 같은 값이다. 서버는 이것으로 중복을 거른다 |
| `type` | 이벤트 종류 (아래 표) |

| `type` | 언제 | 더하는 필드 |
| --- | --- | --- |
| `CMD_DONE` | 명령한 상태에 도달 ([5.3](#53-명령-action과-결과)) | `cmdId`, `action`, `workOrderId`, `mode`(도달한 모드) |
| `CMD_REJECTED` | 명령을 받지 않음. 설비는 그대로 | `cmdId`(해석할 수 없으면 `null`), `action`(`null` 가능), `workOrderId`, `reason`, `detail`, `mode` |
| `CMD_FAILED` | 받았지만 도달하지 못함 | `cmdId`, `action`, `workOrderId`, `reason`, `detail`, `mode` |
| `EQUIPMENT_FAULT` | NUCLEO가 고장을 래치함 | `fault: { "code", "detail" }` |
| `HOMED` | 원점 잡기 끝 | `homeErrorSteps`(켜진 뒤 처음이면 `null`), `homeError`(m, `null` 가능), `microstep` |
| `LINK_CHANGED` | 연결이 바뀜 | `link: { "target": "MCU"·"SA"·"SB", "status": "OK"·"LOST" }` |
| `VIBRATION_DATA_LOSS` | 진동 데이터를 잃음 (최대 10초에 1번) | `loss: { "sinceTs", "crcErrors", "sensors": { "sA": { "fifoOverruns", "lostBlocks" }, "sB": { … } } }` |

```json
{ "schemaVersion": "1.0", "ts": 1792022466200, "equipmentId": "eq-lin-01", "source": "REAL",
  "eventId": "0a7e9c41-2d3b-4c8e-8f1a-5b6c7d8e9f01", "type": "CMD_DONE",
  "cmdId": "eqc-17-5", "action": "RUN", "workOrderId": "wo-17", "mode": "RUNNING" }
```

- 다른 `type`의 필드는 넣지 않는다.
- 진동 이상·정상 판정은 이벤트로 보내지 않는다. 이상은 HTTP 7.1, 정상 복귀는 HTTP 6.4의 `level`로 안다 ([10장](#10-원문과-다른-점)).

### 4.4 `cmd` (서버 → 게이트웨이)

```json
{ "schemaVersion": "1.0", "ts": 1792022460000, "equipmentId": "eq-lin-01",
  "cmdId": "eqc-17-5", "workOrderId": "wo-17", "action": "RUN", "shaftRps": 2.0 }
```

| 필드 | 설명 |
| --- | --- |
| `cmdId` | 서버가 만드는 명령 ID. 결과 이벤트(`CMD_*`)가 이 값으로 정확히 하나 돌아온다 |
| `workOrderId` | 작업 지시 ID (`wo-{작업 ID}`, 통신 규격 2장). 작업과 상관없는 명령이면 `null` |
| `action` | `ENABLE`·`HOME`·`RUN`·`STOP`·`PARK`·`DISABLE`·`CLEAR_FAULT` ([5.3](#53-명령-action과-결과)) |
| `shaftRps` | `RUN`일 때만. 기준선이 있는 속도만 받는다 (없으면 `NO_BASELINE_SPEED`) |

- 서버는 명령을 하나씩 보낸다. 앞 명령의 결과 이벤트를 받은 뒤 다음 명령을 보낸다 ([task-state.md](task-state.md) 7.2).
- 서버는 `cmd`에 MQTT 5 메시지 만료(Message Expiry Interval) 3초를 건다. 게이트웨이가 끊겨 있다가 다시 붙었을 때, 서버가 이미 실패로 처리한 명령을 늦게 실행하는 일을 막는다 (로봇 `order`와 같다, 통신 규격 6.1).

## 5. 값 목록

### 5.1 출처 (`source`)

| 값 | 뜻 |
| --- | --- |
| `REAL` | 실제 설비에서 잰 값 |
| `MOCK` | 가짜 설비(기록 재생, 합성 신호) |
| `SIM` | 시뮬레이션 |

[API 명세](api.md) 6.4·7.1의 `source`와 같은 값이다 (NFR-04, A-7). 값 이름은 AI 확인이 필요하다.

### 5.2 설비 모드 (`mode`)

| `mode` | 뜻 | 받는 명령 |
| --- | --- | --- |
| `DISABLED` | 드라이버 꺼짐 | `ENABLE` |
| `NO_HOME` | 켜졌지만 원점 없음 | `HOME`, `DISABLE` |
| `HOMING` | 원점 잡는 중 | `STOP`, `DISABLE` |
| `IDLE` | 원점 있음, 멈춤 | `RUN`, `PARK`, `HOME`, `DISABLE` |
| `RUNNING` | 왕복 운전 중 | `STOP`, `PARK`, `RUN`(속도 변경), `DISABLE` |
| `PARKING` | 주차 위치로 가는 중 | `STOP`, `PARK`, `RUN`, `DISABLE` |
| `FAULT` | 고장 래치, 드라이버 꺼짐 | `CLEAR_FAULT` |
| `UNKNOWN` | 게이트웨이와 NUCLEO가 끊겨 모름 (`links.mcu = LOST`) | 없음 (`MCU_UNREACHABLE`로 거절) |

### 5.3 명령 (`action`)과 결과

```
cmd(cmdId) ─┬─ 형식·모드 검사 실패 ─────────────▶ CMD_REJECTED
            └─ 받음 → 진행 ─┬─ 목표 상태 도달 ─▶ CMD_DONE
                           └─ 고장·시간 초과·대체·끊김 ─▶ CMD_FAILED
```

| `action` | `CMD_DONE`이 나가는 때 | 도달 모드 |
| --- | --- | --- |
| `ENABLE` | 드라이버가 켜짐 | `NO_HOME` |
| `HOME` | 원점 확정 (`HOMED` 이벤트 뒤) | `IDLE` |
| `RUN` | 목표 속도의 등속에 들어감 | `RUNNING` |
| `STOP` | 감속이 끝나 멈춤 | `IDLE` (원점이 없으면 `NO_HOME`) |
| `PARK` | 주차 위치에 멈춤 | `IDLE` + `parked = true` |
| `DISABLE` | 드라이버가 꺼짐 | `DISABLED` |
| `CLEAR_FAULT` | 고장이 풀림 | `DISABLED` |

- 이미 그 상태면(멈춰 있는데 `STOP`, 켜져 있는데 `ENABLE`) 바로 `CMD_DONE`이다.

| 이벤트 | `reason` | 뜻 |
| --- | --- | --- |
| `CMD_REJECTED` | `BAD_FORMAT` | 형식이 틀림, 모르는 `action`, 토픽과 `equipmentId`가 다름 |
| | `INVALID_STATE` | 지금 모드에서 받을 수 없는 명령 (5.2 표) |
| | `NO_BASELINE_SPEED` | `RUN` 속도에 기준선이 없음 |
| | `MCU_UNREACHABLE` | 게이트웨이와 NUCLEO가 끊김 |
| `CMD_FAILED` | `FAULT` | 도중에 고장 (`detail` = 고장 코드) |
| | `TIMEOUT` | 정한 시간 안에 도달하지 못함. 시간은 게이트웨이 설정이고 실측으로 정한다 |
| | `SUPERSEDED` | 다른 명령이 대신함 (`detail` = 새 `cmdId`) |
| | `MCU_LINK_LOST` | 도중에 NUCLEO와 끊김 |

### 5.4 고장 코드 (`fault.code`)

| 값 | 뜻 |
| --- | --- |
| `HOMING_TIMEOUT` | 원점 잡기 제한 시간 초과 |
| `HOME_SWITCH_DURING_RUN` | 운전 중 원점 스위치가 눌림 |
| `TRAVEL_LIMIT` | 이동 한계 밖 명령 |
| `SERIAL_FRAME_ERRORS` | NUCLEO가 받은 프레임 오류가 이어짐 |

## 6. 신뢰성

| 보내는 것 | 확인하는 방법 | 확인이 없으면 |
| --- | --- | --- |
| 게이트웨이 → 서버 `event` | QoS 1과 서버의 세션 유지. 게이트웨이는 PUBACK을 받은 뒤 로컬 대기열에서 지운다. 끊긴 동안 생긴 이벤트는 쌓아 두었다가 순서대로 다시 보낸다 | — |
| 서버 → 게이트웨이 `cmd` | 그 `cmdId`의 `CMD_DONE`·`CMD_REJECTED`·`CMD_FAILED` | 명령별 대기 시간 뒤 실패로 본다 ([task-state.md](task-state.md) 7.2, 시간은 HW 실측) |

- **명령 완료는 `CMD_DONE`으로 본다.** `state`의 모드 변화는 관제 표시와 정비 전 확인(4.2)에 쓴다. 이벤트는 명령마다 하나이고 `cmdId`가 있어 어느 명령의 결과인지 분명하기 때문이다 ([task-state.md](task-state.md) 7.2의 질문).
- **같은 `cmdId`가 다시 오면 다시 실행하지 않는다.** 이미 낸 결과 이벤트를 같은 `eventId`로 다시 보낸다. 아직 진행 중이면 결과가 나올 때 한 번만 보낸다. 게이트웨이는 받은 `cmdId`와 결과를 재시작해도 남게 저장한다.
- 같은 토픽의 QoS 1 메시지는 브로커가 순서를 지킨다. `state`와 `event`는 토픽이 달라 순서가 바뀔 수 있다.
- 서버는 받은 `eventId`를 남겨 재시작한 뒤에도 거른다 (로봇 이벤트와 같은 방식, 통신 규격 6.2).

## 7. 브로커 연결

| | 게이트웨이 | 서버(백엔드) |
| --- | --- | --- |
| 접속 | MQTT over WebSocket. 운영 `wss://<서버>/mqtt`, dev `wss://<서버>/dev/mqtt` (관제 PC는 서버 밖이다) | 로봇과 같은 연결 (통신 규격 7장) |
| 계정 | 설비별 계정. 사용자 이름은 설비 ID(`eq-lin-01`). 브로커는 `eq-`로 시작하는 이름만 설비 계정으로 받는다 | 백엔드 계정 |
| 클라이언트 ID | 설비 ID | 통신 규격 7장 |
| 세션 | Clean Start=false. 끊긴 동안 온 `cmd`는 메시지 만료(3초)가 지나면 브로커가 버린다 | 통신 규격 7장 |
| keep-alive | 5초 (Last Will은 7.5초 뒤) | 통신 규격 7장 |
| Last Will | `connection` `CONNECTIONBROKEN` (retain) | |

토픽 권한 (브로커 ACL, 표에 없는 것은 모두 거부)

| 계정 | 발행 | 구독 |
| --- | --- | --- |
| 게이트웨이 (`eq-lin-01`) | `mm/v1/equipment/{자기 equipmentId}/connection`·`state`·`event` | `mm/v1/equipment/{자기 equipmentId}/cmd` |
| 백엔드 | `mm/v1/equipment/+/cmd` | `mm/v1/equipment/+/connection`·`state`·`event` |
| 로봇 | — | `mm/v1/equipment/+/state` (이미 있음) |

- 비밀번호는 설비별로 따로 두고 `.env`로 관리한다 (-29). 브로커 계정과 권한은 `infra/app/emqx`(`MQTT_EQUIPMENT_PASSWORDS`, `acl.conf`)에 있다 (-29).
- 게이트웨이는 같은 설비 ID로 HTTP 6.4·7.1도 보낸다. HTTP 인증은 장치 키다 ([API 명세](api.md) 9.2).

## 8. 재가동 예시

정비가 끝난 뒤 서버가 설비를 다시 돌리는 순서다 ([task-state.md](task-state.md) 7.1). 주기적인 `state`는 줄였다.

| 순서 | 서버가 보냄 | 서버가 받음 |
| --- | --- | --- |
| 1 | `cmd` `eqc-17-3` `ENABLE` | `state`(`NO_HOME`) → `CMD_DONE` |
| 2 | `cmd` `eqc-17-4` `HOME` | `state`(`HOMING`, 1Hz) → `HOMED` → `state`(`IDLE`) → `CMD_DONE` |
| 3 | `cmd` `eqc-17-5` `RUN` 2.0rps | `state`(`RUNNING`) → `CMD_DONE` → 첫 등속 구간 뒤 HTTP 6.4 진동 요약 |
| 4 | | 진동 요약 `level`이 `NORMAL`로 이어지면 기준선 복귀 (판단4, 기준은 통신 규격 D-4) |

## 9. 결정 필요

| # | 내용 | 정하는 곳 | 상태 |
| --- | --- | --- | --- |
| Q-1 | 게이트웨이 ↔ NUCLEO #1 시리얼 프레임 (`EQ_BLOCK`·`EQ_SAMPLE`·`EQ_STATUS`·`EQ_CMD` 바이트 배치, `interfaces/mcu/messages.yaml`) | 펌웨어 담당, HW | 없음. 게이트웨이의 시리얼 부분은 이것이 정해져야 시작한다 |
| Q-2 | 명령별 대기 시간 (`HOME`, `PARK`, `RUN` 목표 속도 도달) | HW 실측 | 게이트웨이 `TIMEOUT`과 서버 대기 시간에 함께 쓴다 |
| Q-3 | 원본 파형 스냅샷을 서버에 둘지, 어디에 둘지 | AI(-91), [ERD](erd.md) E-2 | 보류. 그때까지 게이트웨이는 보내지 않는다 (원문 E5) |
| Q-4 | 출처 값(`REAL`·`MOCK`·`SIM`)과 진동 단계(`NORMAL`·`WARNING`·`CRITICAL`) 이름 | AI(-89, -90) | 게이트웨이 제안 ([API 명세](api.md) 6.4) |
| Q-5 | 이상 판정을 게이트웨이가 하는 것 (점수 + 연속 3회 → HTTP 7.1) | AI(-89), BE(-102) | 게이트웨이 제안. 아키텍처 7-1과 같다 |
| Q-6 | 게이트웨이 브로커 계정·권한 (7장) | 인프라(-29) | 7장 표대로 넣음 (2026-11-04). 설비 ID는 `eq-`로 시작해야 한다 (로봇 `mm-`과 같은 이유: 다른 계정의 권한을 흉내 내지 못하게) |
| Q-7 | 기준선 형식과 이상 점수 계산 | AI(-89, -90), HW(-61) | 게이트웨이 임시안 (-127): 센서·속도·방향별 특징값 평균·표준편차, 점수 = \|z\| 최댓값(분모 하한 평균의 5%), 임계값 3. `equipment/gateway/README.md` |
| Q-8 | 이상 상태가 끝나는 때 (7.1을 다시 보내는 조건) | AI(-89), BE(-102) | 게이트웨이 임시안 (-127): 모든 센서가 `NORMAL`로 돌아오면 끝, 다음에 다시 연속 3번이면 또 보냄 |
| Q-9 | HTTP 6.4·7.1 실패 시 재전송 | BE(-100, -102) | 게이트웨이 임시안 (-127): 연결 실패·408·429·5xx는 최대 60초 간격으로 다시, 그 밖의 4xx는 버림. 서버 중복 거름(6.4 `(sensor_id, measured_at)`, 7.1 `external_id`)에 기댄다 |
| Q-10 | 게이트웨이 Session Expiry | 인프라(-29) | 게이트웨이 임시안 (-127): 1시간 (로봇 백엔드와 같음). `cmd`는 만료 3초라 길어도 늦은 명령은 안 온다 |

## 10. 원문과 다른 점

원문은 "설비 ↔ 서버 인터페이스 규약 1.0"(2026-10-29)이다.

| 원문 | 이 문서 | 이유 |
| --- | --- | --- |
| 설비 ID `EQ-LIN-01` | `eq-lin-01` | 서버 ID 규칙(소문자, API 명세 2.2). 토픽은 대소문자를 가린다 |
| 출처 필드 `dataSource`: `MEASURED`·`SIMULATED` | `source`: `REAL`·`MOCK`·`SIM` | API 명세 6.4·7.1, 요구사항 NFR-04의 세 가지 출처 |
| `connection`의 `status` `ONLINE`·`OFFLINE` + `reason` `SHUTDOWN`·`CONNECTION_LOST` | `connectionState` `ONLINE`·`OFFLINE`·`CONNECTIONBROKEN` | 로봇 `connection`과 같은 값 (통신 규격 4.1) |
| E3 `telemetry/vibration` (MQTT, 특징값) | HTTP 6.4 진동 요약 | API 명세가 HTTP로 받는다. 값은 E3를 그대로 쓴다 |
| E4 `VIBRATION_ANOMALY` | HTTP 7.1 이상 이벤트 | API 명세 7.1. 받으면 서버가 작업을 만든다 |
| E4 `VIBRATION_NORMAL` | 없음. 6.4의 `level`로 안다 | 정상 복귀를 서버가 진동 요약으로 판단한다 (API 명세 A-13) |
| E5 HTTP 스냅샷, E4 `VIBRATION_SNAPSHOT` | 보류 | 원본 파형을 둘 곳이 정해지지 않았다 (ERD E-2) |
| 모르는 필드는 스키마가 거부 | 받는 쪽이 무시 | 로봇 규격과 같은 호환 규칙 (통신 규격 2장) |
| 명령 ID `EQC-0019` | `eqc-{작업 ID}-{순번}` | 서버가 만드는 ID 형식 (task-state 7.2) |
| `cmd` 메시지 만료 없음 | 3초 | 늦게 닿은 명령을 실행하지 않게 (통신 규격 6.1) |

## 11. 변경 이력

| 버전 | 날짜 | 내용 | 작성 |
| --- | --- | --- | --- |
| v0.1 | 2026-11-03 | 초안. 원문 "설비 ↔ 서버 인터페이스 규약 1.0"의 연결·상태·이벤트·명령을 옮김. 진동 요약·이상 이벤트는 HTTP(API 명세 6.4·7.1), 명령 완료는 `CMD_DONE`, 브로커 계정·권한 제안 | 박민영 |
| v0.1.1 | 2026-11-04 | 게이트웨이 구현(`equipment/gateway`, 가짜 설비)에서 정한 임시값을 9장 Q-7~Q-10으로 올림. 메시지 형식은 그대로 | 박민영 |
