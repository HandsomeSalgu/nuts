# 로봇–서버 통신 규격

> **상태: 초안 v0.17** (2026-11-13, 박윤진) (v0.1), (v0.2)
>
> 로봇(Pi 5의 `mqtt_bridge`)과 백엔드 서버가 MQTT로 주고받는 메시지의 기준 문서다.
> v0.2는 하드웨어·소프트웨어 아키텍처 개정 E(2026-10-22)에 맞췄다. 개정 E가 정한 토픽·지시 방식·단계 이름은 그대로 옮기고, 개정 E가 비워 둔 필드(로봇 상태, 이벤트 종류, 즉시 명령 결과, 실패 코드)는 **BE 제안**으로 채웠다. BE 제안은 RS가 확인해야 확정이다.
> 구현과 이 문서가 다르면 코드를 임의로 맞추지 말고, 이 문서를 고치는 MR을 먼저 올린다. 인터페이스를 바꾸는 MR은 하드웨어 팀과 BE가 함께 승인한다 (하드웨어 아키텍처 9-8).
>
> 검토 요청: RS(-63, -72, -73) · HW(-15) · FE(-113) · 설비 데이터(-100, -102)
> 미결 사항은 [9. 결정 필요](#9-결정-필요)에, v0.1에서 바뀐 것은 [10장](#10-v01에서-바뀐-것)에 모았다.

## 목차

1. [범위](#1-범위)
2. [기본 원칙](#2-기본-원칙)
3. [토픽](#3-토픽)
4. [메시지](#4-메시지)
5. [값 목록](#5-값-목록)
6. [신뢰성과 시간 규칙](#6-신뢰성과-시간-규칙)
7. [브로커 연결](#7-브로커-연결)
8. [작업 1회 예시](#8-작업-1회-예시)
9. [결정 필요](#9-결정-필요)
10. [v0.1에서 바뀐 것](#10-v01에서-바뀐-것)
11. [변경 이력](#11-변경-이력)

---

## 1. 범위

| 포함 | 제외 (다른 곳에서 정한다) |
| --- | --- |
| 로봇 ↔ 서버 MQTT 메시지: `connection`, `state`, `event`, `order`, `instantActions` | 로봇이 메시지를 받고 움직이는 방식: 단계 실행, 재시도, 모드 전환, 통신 단절 때 동작 (RS -72, -73) |
| 서버 연결 알림 `mm/v1/server/connection` | 설비 게이트웨이 토픽 `mm/v1/equipment/...`의 메시지 형식 ([설비 통신 규격](equipment-protocol.md)). 설비 정지·재가동을 언제 하는지는 [task-state.md](task-state.md) 7장 |
| 단계·모드·지시 상태·실패 코드·비트 같은 공용 값 (관제 화면도 같은 값을 쓴다) | `telemetry/joints`·`base`·`bit`의 필드 (관제 3D·트윈용, HW -15가 정한다). 서버는 관제 화면에 전달만 한다 |
| 통신 단절과 재연결 때 서버 쪽 동작 | 영상·근거 이미지 (HTTP, [API 명세](api.md) 8.4·8.5) |
| | 서버 ↔ 관제 화면 메시지 ([API 명세](api.md) 10장) |
| | 로봇 내부 ROS 2 토픽·액션 (소프트웨어 아키텍처 6-3) |
| | 원격 조작 토픽 `teleop`, 즉시 명령 `teleopStart`·`teleopEnd`와 그때의 `state`·`event` 필드 ([원격 조작 규격](teleop-protocol.md), 초안) |

## 2. 기본 원칙

- **이 문서는 메시지 형식과 서버 동작만 정한다.** 로봇이 메시지를 받고 어떻게 움직이는지는 RS가 정한다.
- **지시 방식은 개정 E를 따른다 (VDA 5050 방식).** 서버는 단계 목록을 담은 지시(`order`)를 보내고, 로봇은 단계를 순서대로 실행하며 결과를 보고한다. 지시 안에는 조건 분기가 없다. 다음 할 일은 서버가 결과를 보고 새 지시로 보낸다 (소프트웨어 아키텍처 3-2).
- 작업 1건은 지시 여러 개로 진행된다: 점검 지시 → 판정 → 정비 지시 → 복귀 지시. 작업과 지시의 관계는 [task-state.md](task-state.md) 2장에 있다.
- 일시정지·재개·취소·정지·정지 해제는 즉시 명령(`instantActions`)으로 보낸다.
- **단위**는 SI(m, rad, N·m, s)다. 위치는 `map` 좌표계다.
- **시각**은 UTC epoch 밀리초(정수)다. 로봇과 서버는 같은 시간 서버에 맞춘다 (하드웨어 아키텍처 9-1). HTTP API와 관제 화면에는 서버가 KST로 바꿔 보여준다 ([API 명세](api.md) 2.2).
- **이름 규칙** (개정 E)
  - 필드 이름: camelCase (`orderId`)
  - 값 목록: 대문자 스네이크 (`CHECK_BOLT`). 즉시 명령 종류만 개정 E대로 camelCase(`clearStop`)다.
  - HTTP API는 snake_case 그대로다. 바꾸는 것은 서버가 한다.
- 모든 메시지에 `schemaVersion`, `ts`, `robotId`를 넣는다 (하드웨어 아키텍처 9-3). 이 문서의 `schemaVersion`은 `"1.0"`이다.
- **인코딩**은 UTF-8 JSON이고, 메시지 하나가 JSON 객체 하나다.
- **호환성**: 받는 쪽은 모르는 필드를 무시한다. 필드만 더하면 `schemaVersion`의 소수점 자리를, 하위 호환이 깨지면 토픽의 `v1`을 올린다 (하드웨어 아키텍처 9-8).
- **ID**
  - 로봇: `mm-01`, 시뮬레이션 로봇은 `sim-01` (개정 E). `equipment`와 `server`는 토픽이 겹치므로 로봇 ID로 쓰지 않는다.
  - 설비·볼트 ID의 원본은 서버 등록부다 (하드웨어 아키텍처 9-3). 형식은 영문 소문자·숫자·`-`·`_`, 50자 이하다 ([API 명세](api.md) 2.2). 개정 E 예시의 `EQ-LIN-01`은 이 문서에서 `eq-lin-01`로 쓴다. 서버는 받은 ID의 앞뒤 공백을 지우고 소문자로 바꿔 맞춘다.
  - 작업 지시 `workOrderId`, 지시 `orderId`, 즉시 명령 `actionId`는 서버가 만든다. 형식은 `wo-{작업 ID}`, `ord-{작업 ID}-{지시 순번}`, `ia-{번호}`다 (예: `wo-17`, `ord-17-2`, `ia-31`).

## 3. 토픽

개정 E(하드웨어 아키텍처 9-3) 표에서 로봇–서버 부분이다. `{robotId}`는 로봇 ID다.

| 토픽 | 방향 | QoS | retain | 주기 | 서버가 하는 일 |
| --- | --- | --- | --- | --- | --- |
| `mm/v1/{robotId}/connection` | 로봇 → 서버 | 1 | O | 변화 시, Last Will | 연결 기록, 관제 '연결 끊김' 표시 ([4.1](#41-connection-로봇-서버)) |
| `mm/v1/{robotId}/state` | 로봇 → 서버 | 1 | O | 1Hz + 변화 시 | 최신값을 메모리에 둔다. 지시 수락·거절과 즉시 명령 결과를 확인한다 ([4.2](#42-state-로봇-서버)) |
| `mm/v1/{robotId}/event` | 로봇 → 서버 | 1 | X | 발생 시 | 단계 결과를 작업에 반영한다 ([4.3](#43-event-로봇-서버)) |
| `mm/v1/{robotId}/order` | 서버 → 로봇 | 1 | X | 지시 시 | [4.4](#44-order-서버-로봇) |
| `mm/v1/{robotId}/instantActions` | 서버 → 로봇 | 1 | X | 지시 시 | [4.5](#45-instantactions-서버-로봇) |
| `mm/v1/server/connection` | 서버 → 로봇 | 1 | O | 변화 시, Last Will | 서버가 살아 있는지 로봇이 안다 ([4.6](#46-mmv1serverconnection-서버-로봇)) |
| `mm/v1/{robotId}/telemetry/joints`, `.../base`, `.../bit` | 로봇 → 서버 | 0 | X | 10Hz | 저장하지 않고 관제 화면에 전달만 한다. 필드는 HW(-15)가 정한다 (`joints`는 [원격 조작 규격](teleop-protocol.md) 4.5) |
| `mm/v1/{robotId}/teleop` | 서버 → 로봇 | 0 | X | 원격 조작 중 20Hz | 관제 웹의 원격 조작 명령을 중계한다 ([원격 조작 규격](teleop-protocol.md), 초안) |
| `mm/v1/{robotId}/teleop/locate` | 서버 → 로봇 | 0 | X | 영상을 누를 때 | 손목 영상 화소 → 점 요청 ([원격 조작 규격](teleop-protocol.md) 4.6) |
| `mm/v1/{robotId}/telemetry/teleop/locate`, `.../telemetry/teleop/aim` | 로봇 → 서버 | 0 | X | 요청마다, 5Hz | 위치 답과 공구 축 ([원격 조작 규격](teleop-protocol.md) 4.6·4.7) |

- 서버는 `mm/v1/+/connection`, `mm/v1/+/state`, `mm/v1/+/event`, `mm/v1/+/telemetry/#`을 구독한다.
  - `telemetry`는 세션을 유지하지 않는 연결로 따로 구독한다 ([7장](#7-브로커-연결)). 세션을 유지하는 연결로 구독하면, 서버가 꺼진 동안 브로커가 10Hz `telemetry`를 세션 대기열에 쌓는다(EMQX 기본값 `mqueue_store_qos0`). 대기열(기본 1000건)이 차면 오래된 것부터 버려서 같이 쌓인 `event`를 잃는다.
  - 서버는 `telemetry`를 저장하지 않고 관제 화면에 `robot.telemetry`로 보낸다 ([API 명세](api.md) 10.2). `joints`·`base`·`bit` 말고 다른 종류는 버린다.
  - `+`는 한 단계만 맞으므로 설비 토픽(`mm/v1/equipment/{equipmentId}/state`)과 섞이지 않는다.
  - `mm/v1/+/connection`에는 서버 자신의 `mm/v1/server/connection`도 걸린다. 서버는 이것을 무시한다.
- 설비 토픽 `mm/v1/equipment/{equipmentId}/...`(설비 연결·상태·이벤트, 운전 명령)은 [설비 통신 규격](equipment-protocol.md)이 정한다. 진동은 MQTT가 아니라 HTTP로 받는다 ([API 명세](api.md) 6.4·7.1). 로봇도 설비 `state`를 구독해 체결 전에 설비가 멈췄는지 확인한다 (하드웨어 아키텍처 9-3).

## 4. 메시지

### 4.1 `connection` (로봇 → 서버)

```json
{ "schemaVersion": "1.0", "ts": 1792022400123, "robotId": "mm-01", "connectionState": "ONLINE" }
```

| `connectionState` | 누가 언제 | 서버 |
| --- | --- | --- |
| `ONLINE` | 로봇이 접속한 직후 (retain) | `robot_event`에 `CONNECTED`, 관제에 `robot.link` |
| `OFFLINE` | 로봇이 정상 종료하기 전 | `robot_event`에 `DISCONNECTED`, 관제에 `robot.link` |
| `CONNECTIONBROKEN` | 비정상 종료 때 브로커가 Last Will로 | `robot_event`에 `DISCONNECTED`, 관제에 `robot.link` |

- 개정 E의 두 문서가 Last Will 값을 다르게 적었다 (하드웨어 9-3 `OFFLINE`, 소프트웨어 11-2 `CONNECTIONBROKEN`). 서버는 둘 다 끊김으로 받는다. VDA 5050대로 세 값을 모두 쓰자는 것이 BE 제안이다 ([D-10](#9-결정-필요)).
- Last Will은 브로커가 keep-alive의 1.5배 동안 아무것도 받지 못해야 나간다. keep-alive가 5초면 7.5초 뒤다.
- Last Will은 로봇이 접속할 때 미리 맡겨 둔 메시지라 `ts`가 접속한 때다. 서버는 `CONNECTIONBROKEN`의 시각을 받은 시각으로 기록한다.
- retain이라 서버가 다시 붙으면 같은 값을 또 받는다. 서버는 마지막 연결 기록과 같은 쪽(연결 `ONLINE`, 끊김 `OFFLINE`·`CONNECTIONBROKEN`)이면 기록하지 않는다 ([API 명세](api.md) 8.3).
- 끊김이 이어지면 서버가 작업을 멈춤(`HALTED`, `LINK_LOST`)으로 바꾸고 관제에 '로봇 끊김'으로 표시한다 (2026-11-13 PM, R-2 답. **구현 전**, [6.3](#63-통신-단절-fr-27-nfr-02)).

### 4.2 `state` (로봇 → 서버)

1Hz와 변화가 있을 때 보내고, retain이다. 개정 E는 담을 내용만 정했다: 모드, 지시 진행(단계), 위치, 달린 비트·비트 상태, 배터리, 오류 목록, 지시 수락·거절 (하드웨어 9-3, 소프트웨어 11-2). 아래는 **서버가 읽는 필드**의 BE 제안이다. 로봇이 다른 필드를 더해도 된다.

```json
{
  "schemaVersion": "1.0",
  "ts": 1792022400123,
  "robotId": "mm-01",
  "mode": "AUTO",
  "orderId": "ord-17-1",
  "orderState": "RUNNING",
  "rejectedOrder": null,
  "stepSeq": 2,
  "stepAction": "DOCK",
  "pose": { "x": 1.25, "y": -0.40, "theta": 1.571 },
  "bitId": "SKT8",
  "battery": [ { "pack": "base", "percent": 76 } ],
  "errors": [],
  "actionStates": [
    { "actionId": "ia-31", "actionType": "pause", "status": "FINISHED", "reason": null }
  ]
}
```

| 필드 | 설명 | 서버 |
| --- | --- | --- |
| `mode` | 로봇 모드 ([5.3](#53-로봇-모드-mode)) | 관제 표시 |
| `orderId` | 마지막으로 수락한 지시. 끝난 뒤에도 다음 지시를 수락할 때까지 남는다. 없으면 `null` | |
| `orderState` | 그 지시의 상태 ([5.4](#54-지시-상태-orderstate와-거절-이유)) | 지시 수락 확인 ([6.1](#61-전달-확인)), 작업과 로봇 맞추기 ([6.4](#64-작업과-로봇-상태-맞추기)) |
| `rejectedOrder` | 마지막으로 거절한 지시 `{ "orderId", "reason" }`. 없으면 `null`. 거절해도 `orderId`·`orderState`는 바뀌지 않는다 | 지시 거절 확인, 작업 기록 |
| `stepSeq`, `stepAction` | 실행 중인 단계. 없으면 `null` | 관제 표시 |
| `pose` | `map` 좌표 (m, rad) | 관제 위치 표시 (FR-21) |
| `bitId` | 지금 달린 비트. 없으면 `null` | 관제 표시 |
| `battery` | 팩별 잔량 | 관제 표시 |
| `errors` | 오류 목록. 항목은 `{ "code", "level", "message" }`, `level`은 `WARNING`·`FATAL` | 관제 표시 |
| `actionStates` | 최근 즉시 명령의 처리 상태 ([4.5](#45-instantactions-서버-로봇)) | 즉시 명령 결과 확인 ([6.1](#61-전달-확인)) |

- 서버는 `state`를 보고 작업 상태를 바꾸지 않는다. 지시 수락·거절, 즉시 명령 결과, 작업과 로봇이 어긋났을 때([6.4](#64-작업과-로봇-상태-맞추기))만 예외다. 단계 결과는 `event`로만 반영한다. 이벤트는 하나씩 오고 ID가 있어서 빠짐과 중복을 가리기 쉽기 때문이다.
- 거절을 `orderId`와 따로 두는 이유: 실행 중인 지시가 있는데 새 지시를 거절(`BUSY`)했을 때, 실행 중인 지시가 `state`에서 가려지지 않게 하기 위해서다.
- retain이라 서버가 다시 접속하면 마지막 `state`를 바로 받는다.

### 4.3 `event` (로봇 → 서버)

모든 이벤트에 아래 공통 필드가 있다.

| 필드 | 설명 |
| --- | --- |
| `schemaVersion`, `ts`, `robotId` | 공통 |
| `eventId` | 로봇이 만드는 고유 ID(UUID). 다시 보내도 같은 값이다. **BE 제안**: 로봇은 재연결 때 쌓인 이벤트를 다시 보내므로(소프트웨어 11-3) 서버가 중복을 거를 키가 필요하다 |
| `type` | 이벤트 종류 (아래 표) |
| `orderId`, `workOrderId` | 관련 지시. `FAULT`·`STOP_*`는 그때 실행 중이던 지시이고, 없으면 `null` |

| `type` | 언제 | 더하는 필드 | 출처 |
| --- | --- | --- | --- |
| `STEP_STARTED` | 단계를 시작할 때 | `stepSeq`, `action`, `startedAt` | 개정 E 3-3 "단계마다 시작·종료 이벤트" |
| `STEP_FINISHED` | 단계가 끝났을 때 | `stepSeq`, `action`, `result`(`SUCCEEDED`·`FAILED`), `retries`, `failureCode`, `detail`, `startedAt`, `finishedAt`, `bitId` | 개정 E 3-2 "시작·종료 시각, 결과 코드, 사용 비트" |
| `ORDER_FINISHED` | 지시가 끝났을 때 | `result`(`COMPLETED`·`FAILED`·`CANCELLED`), `failedStepSeq`, `failureCode`, `eventCount` | BE 제안 |
| `INSPECTION_RESULT` | `CHECK_BOLT`에서 볼트 하나를 확인했을 때 | `equipmentId`, `boltId`, `torqueMark`, `robotVerdict`, `evidence` | 개정 E 9-3 예시 |
| `BIT_CHANGE_RESULT` | `CHANGE_BIT`이 끝났을 때 | `bitId`, `result`(`OK`·`NG`) | 개정 E 9-3 "비트 교체 결과" |
| `FASTEN_RESULT` | `FASTEN`에서 볼트 하나를 체결했을 때 | `equipmentId`, `boltId`, `bitId`, `revolutions`, `stopReason`, `torqueLimit`, `bitTableVersion`, `durationMs`, `result`(`OK`·`NG`) | 개정 E 9-3 |
| `FAULT` | 장치 고장 | `code`, `level`(`WARNING`·`FATAL`), `detail` | 개정 E 9-3 "고장" |
| `STOP_ENTERED`, `STOP_CLEARED` | `STOP` 모드에 들어가거나 나올 때 | `source`(`SERVER`·`LOCAL`) | 개정 E 9-3 "정지(`STOP` 진입·해제)" |

- `retries`는 로봇이 그 단계 안에서 다시 시도한 횟수다 (판단3, NFR-01).
- `failureCode`는 `result`가 실패면 반드시 넣는다 ([5.8](#58-실패-코드-failurecode)). `detail`은 사람이 읽을 설명이다.
- `eventCount`는 그 지시에서 보낸 이벤트 수다 (`ORDER_FINISHED` 자신은 빼고). 서버는 이 수만큼 받았는지 보고 판정한다.
- 장치 고장으로 지시를 더 진행할 수 없으면(`level: FATAL`) 로봇은 `FAULT` 다음에 `ORDER_FINISHED` `FAILED`(`DEVICE_FAULT`)를 보낸다. `WARNING`은 기록만 한다.

`STEP_FINISHED` 실패 예:

```json
{
  "schemaVersion": "1.0", "ts": 1792022532400, "robotId": "mm-01",
  "eventId": "0b8e7f1c-5d2a-4c3b-9e6f-1a2b3c4d5e6f", "type": "STEP_FINISHED",
  "orderId": "ord-17-2", "workOrderId": "wo-17",
  "stepSeq": 1, "action": "CHANGE_BIT",
  "result": "FAILED", "retries": 3, "failureCode": "BIT_CHANGE_FAILED",
  "detail": "포켓 1에서 비트를 잡지 못함",
  "startedAt": 1792022521000, "finishedAt": 1792022532400, "bitId": null
}
```

`INSPECTION_RESULT` 예 (개정 E 9-3):

```json
{
  "schemaVersion": "1.0", "ts": 1792022400123, "robotId": "mm-01",
  "eventId": "5c1d2e3f-4a5b-4c6d-8e7f-9a0b1c2d3e4f", "type": "INSPECTION_RESULT",
  "orderId": "ord-17-1", "workOrderId": "wo-17",
  "equipmentId": "eq-lin-01", "boltId": "eq-lin-01-b01",
  "torqueMark": "MISALIGNED", "robotVerdict": "LOOSE_SUSPECTED",
  "evidence": [ { "kind": "IMAGE", "camera": "wrist", "url": "/evidence/ord-17-1/eq-lin-01-b01-wrist.jpg" } ]
}
```

서버 처리:

- `eventId`로 중복을 거른다. 이미 처리한 이벤트는 다시 반영하지 않는다.
- 이 작업의 지시에서 온 이벤트는 작업이 멈춰 있어도(HALTED) 단계·지시 기록에 남긴다. 다른 작업이나 모르는 지시의 이벤트는 로그만 남긴다.
- 작업의 다음 판단(판정, 다음 지시, 멈춤)은 `ORDER_FINISHED`를 받고 그 지시의 이벤트를 `eventCount`만큼 다 받았을 때 한다. 모자라면 10초까지 기다린 뒤 받은 것으로 판단한다. 그 전에 온 `STEP_*`·`*_RESULT`는 기록만 하고 작업 상태는 바꾸지 않는다.
- 작업이 HALTED인 동안 `ORDER_FINISHED`가 오면 지시 기록만 바꾸고 판단은 하지 않는다. 운영자가 재개할 때 이어서 판단한다 ([6.4](#64-작업과-로봇-상태-맞추기)).
- 근거 이미지는 HTTP로 따로 올라오고 이벤트에는 주소만 있다 (하드웨어 9-4).

### 4.4 `order` (서버 → 로봇)

개정 E 9-3의 지시 형식이다.

```json
{
  "schemaVersion": "1.0",
  "ts": 1792022460000,
  "robotId": "mm-01",
  "orderId": "ord-17-2",
  "workOrderId": "wo-17",
  "orderType": "MAINTENANCE",
  "equipmentId": "eq-lin-01",
  "bitId": "SKT8",
  "validationId": null,
  "steps": [
    { "seq": 1, "action": "CHANGE_BIT", "params": { "bitId": "SKT8" } },
    { "seq": 2, "action": "NAVIGATE", "params": { "target": "eq-lin-01.dock" } },
    { "seq": 3, "action": "DOCK", "params": { "equipmentId": "eq-lin-01" } },
    { "seq": 4, "action": "FASTEN", "params": { "boltIds": ["eq-lin-01-b01"], "bitId": "SKT8" } },
    { "seq": 5, "action": "CHECK_BOLT", "params": { "boltIds": ["eq-lin-01-b01"], "method": "TORQUE_MARK" } }
  ]
}
```

| 필드 | 설명 |
| --- | --- |
| `orderId` | 지시 ID. QoS 1이라 같은 지시가 두 번 갈 수 있다. 로봇은 이미 받은 `orderId`를 다시 받으면 무시한다 (RS 확인) |
| `workOrderId` | 작업 지시. 서버 작업 1건이다 |
| `orderType` | 지시 종류 ([5.1](#51-지시-종류-ordertype)) |
| `equipmentId` | 대상 설비. 복귀 지시는 `null` |
| `bitId` | 이 지시에 쓸 비트. 정비 지시에만 있고 점검·복귀 지시는 `null` |
| `validationId` | 사전 검증(FR-24) 결과 ID. 사전 검증이 붙기 전에는 `null` |
| `steps` | 단계 목록. `seq`는 1부터다. 단계별 `params`는 [5.2](#52-단계-action) |

- `bitId`는 서버가 체결 볼트 표에서 찾는다 ([5.6](#56-비트-bitid와-체결-볼트-표)). 정비 지시 하나에 비트 하나이고, 첫 단계는 늘 `CHANGE_BIT`이다 (개정 E 소프트웨어 11-2). 같은 비트가 이미 달려 있으면 로봇이 바로 성공으로 처리한다 (개정 E 3-2, FR-06).
- 풀린 볼트의 비트가 여럿이면 비트마다 정비 지시를 따로 보낸다.
- 로봇은 지시를 수락하거나 거절하고 `state`의 `orderState`로 알린다 (개정 E 3-3). 서버는 따로 ack를 받지 않는다 ([6.1](#61-전달-확인)).
- 서버는 한 로봇에 실행 중인 지시를 1개만 둔다. 로봇은 지시를 실행하는 중에 새 지시가 오면 거절한다 (`BUSY`).

### 4.5 `instantActions` (서버 → 로봇)

```json
{
  "schemaVersion": "1.0",
  "ts": 1792022470000,
  "robotId": "mm-01",
  "actions": [ { "actionId": "ia-31", "actionType": "pause" } ]
}
```

| `actionType` | 언제 | 로봇 (개정 E 6-4, 9-4) | 부르는 API |
| --- | --- | --- | --- |
| `pause` | 운영자가 작업을 중단할 때 (FR-23). 멈춘 작업인데 로봇이 움직일 때 서버가 보낼 때도 ([6.4](#64-작업과-로봇-상태-맞추기)) | 지금 단계를 멈추고 다음 단계를 실행하지 않는다. 모드 `PAUSED` | `POST /api/tasks/{taskId}/stop` |
| `resume` | 운영자가 재개할 때 | 멈춘 지시를 이어서 실행한다. 모드 `AUTO` | `POST /api/tasks/{taskId}/resume` (지시가 아직 살아 있을 때) |
| `cancel` | 운영자가 작업을 종료할 때 | 지시를 취소한다. 개정 E 6-4에는 `AUTO`에서 취소하면 `IDLE`이라고만 있다. `PAUSED`에서 취소한 뒤의 모드는 RS 확인 ([D-16](#9-결정-필요)) | `POST /api/tasks/{taskId}/abort` |
| `stop` | 관제 정지 버튼 | 모드 `STOP`: 차체 DISABLE, 팔 자세 유지, 주축 정지 | 없음. 관제 정지 버튼을 만들지 않아 서버는 보내지 않는다 (2026-11-13 PM, R-1) |
| `clearStop` | 정지 해제 | 복귀 절차를 거쳐 `IDLE` | 없음 (위와 같음) |
| `teleopStart`, `teleopEnd` | 운영자가 원격 조작을 시작·끝낼 때 | `IDLE` ↔ `TELEOP`. `params.sessionId`를 담는다 ([원격 조작 규격](teleop-protocol.md) 4.1, 초안) | 미정 (원격 조작 규격 7장 제안) |

- 로봇은 처리 결과를 `state`의 `actionStates`에 `actionId`별로 적는다 (BE 제안, VDA 5050 방식). `status`는 `RUNNING`·`FINISHED`·`FAILED`이고, `FAILED`면 `reason`에 이유를 적는다 (예: `NO_ORDER`, `NOT_PAUSED`).
- 서버는 운영자 조작 결과(`operator_action.result`, [API 명세](api.md) 4.5~4.7)를 `FINISHED`면 `ACCEPTED`, `FAILED`면 `REJECTED`로 남긴다. 정한 시간 안에 `actionStates`에 나오지 않으면 `NO_ACK`다 ([6.1](#61-전달-확인)) (구현).
- 서버가 보내는 `actionId`는 `ia-{operator_action_id}`이고, 즉시 명령 하나에 명령 하나만 담는다. 로봇은 서버가 만들지 않은 `actionId`를 `actionStates`에 넣어도 된다. 서버는 그것을 무시한다.
- 재개·종료 때 무엇을 보낼지는 서버의 마지막 지시 기록과 로봇 `state`로 정한다 ([6.4](#64-작업과-로봇-상태-맞추기), [API 명세](api.md) 4.6, 4.7, 구현 #98 2차).
- 관제 정지 버튼은 만들지 않는다 (2026-11-13 PM, R-1). 관제 화면은 중단·재개·종료(`pause`·`resume`·`cancel`)만 쓰고, `stop`·`clearStop`을 부르는 API는 두지 않는다. 메시지 정의는 개정 E대로 남겨 둔다. 로봇이 스스로 `STOP`에 들어가면(`STOP_ENTERED`) 관제 화면에 알리고, 운영자가 재개할지 종료할지 고른다 (**정함**, 2026-11-13 PM. 구현 전). 고를 때까지 작업을 HALTED(`ROBOT_STOP`)로 두자는 것은 제안이다 (BE 확인). 재개를 고르면 로봇이 `STOP`에서 나와야 하는데, 서버가 `clearStop`을 보낼지 현장에서 풀지는 정하지 않았다 (안전 항목, RS·HW, [9장](#9-결정-필요) R-1).

### 4.6 `mm/v1/server/connection` (서버 → 로봇)

개정 E 소프트웨어 11-3의 제안을 받는다. 브로커는 살아 있고 백엔드만 죽은 경우를 로봇이 알 수 있게 한다.

```json
{ "schemaVersion": "1.0", "ts": 1792022400000, "connectionState": "ONLINE" }
```

- 로봇 메시지가 아니어서 `robotId`가 없다.
- 서버는 브로커에 접속하면 `ONLINE`(retain)을 발행하고, Last Will로 `CONNECTIONBROKEN`(retain)을 걸어 둔다. 정상 종료 전에는 `OFFLINE`을 발행한다.
- 서버 연결이 5초 넘게 끊기면 로봇은 진행 중인 단계를 마치지 않고 바로 멈춘다 (요구사항 FR-27, 2026-11-10). 5초를 무엇으로 재는지는 RS가 정한다 ([6.3](#63-통신-단절-fr-27-nfr-02)).

## 5. 값 목록

### 5.1 지시 종류 (`orderType`)

| 값 | 단계 | 언제 보내나 |
| --- | --- | --- |
| `INSPECTION` | `NAVIGATE` → `DOCK` → `CHECK_BOLT` | 작업을 시작할 때 (판단1 출동) |
| `MAINTENANCE` | `CHANGE_BIT` → `NAVIGATE` → `DOCK` → `FASTEN` → `CHECK_BOLT` | 판정에서 풀린 볼트가 나왔을 때. 비트마다 1건 |
| `RETURN` | `UNDOCK` → `NAVIGATE`(`home`) | 작업을 마칠 때 (정비 마감, 오경보, 판정 불가) |

- `INSPECTION`은 개정 E 9-3 "이동·도킹·볼트 확인"을, `MAINTENANCE`는 9-3의 지시 예시를 따랐다.
- 정비 지시에서 바꾼 것 (BE 제안, [D-11](#9-결정-필요))
  - 예시 끝의 `UNDOCK`은 뺐다. 정비 뒤 설비를 다시 돌려 진동을 확인하는 동안 로봇은 도킹한 채 기다리고(소프트웨어 6-5), 언도킹은 복귀 지시에서 한다.
  - `NAVIGATE`·`DOCK`은 남겼다. 점검 지시 뒤라 이미 도킹해 있으면 로봇이 바로 성공으로 처리한다. `CHANGE_BIT`과 같은 방식이라 지시 안에 분기가 필요 없다.
- `RETURN`은 개정 E의 "복귀 지시"다. 단계 구성과 목표 이름 `home`은 BE 제안이다.
- 점검 지시의 `CHECK_BOLT`에는 그 설비의 볼트를 모두 넣는다. 진동의 S_A/S_B 변화 비로 볼트를 좁히는 것은 설비 데이터(-100)가 붙은 뒤 정한다.

### 5.2 단계 (`action`)

| 값 | 이름 | `params` | 결과 이벤트 | 관련 |
| --- | --- | --- | --- | --- |
| `CHANGE_BIT` | 비트 교체 | `bitId` | `BIT_CHANGE_RESULT` | FR-06, FR-13, FR-14. 차체 위 랙에서 하므로 이동이 없다 |
| `NAVIGATE` | 이동 | `target`: `{equipmentId}.dock` 또는 `home` | — | FR-10. 좌표는 로봇 지도에 있다 (D-3) |
| `DOCK` | 도킹 | `equipmentId`. 개정 E 예시는 마커 번호 `tagId`다 ([D-12](#9-결정-필요)) | — | FR-10, FR-12 |
| `CHECK_BOLT` | 볼트 확인 | `boltIds`, `method`(`TORQUE_MARK`) | 볼트마다 `INSPECTION_RESULT` | FR-03 현장 확인, 정비 뒤 확인 |
| `FASTEN` | 체결 | `boltIds`, `bitId` | 볼트마다 `FASTEN_RESULT` | FR-16, FR-18. 설비가 `DISABLED`가 아니면 시작하지 않는다 (`NG_EQUIPMENT_RUNNING`) |
| `UNDOCK` | 언도킹 | 없음 | — | |

- 모든 단계는 시작과 끝에 `STEP_STARTED`·`STEP_FINISHED`를 보낸다.
- 볼트 위치, 기대 회전수, 토크 한계는 지시에 넣지 않는다. 로봇이 체결 볼트 표 사본과 비트 표 파일에서 찾는다 (개정 E 9-3).

### 5.3 로봇 모드 (`mode`)

개정 E 소프트웨어 6-4다.

| 값 | 뜻 |
| --- | --- |
| `BOOT` | 켜지는 중 |
| `IDLE` | 지시가 없다 |
| `AUTO` | 지시를 실행하고 있다 |
| `PAUSED` | 일시정지. 즉시 명령 `pause`, 또는 통신 단절(지금 단계를 마친 뒤) |
| `TELEOP` | 원격 조작. 관제 웹에서 `teleopStart`로 들어간다 ([원격 조작 규격](teleop-protocol.md) 5장, 초안) |
| `FAULT` | 재시도 초과, 장치 이상 |
| `STOP` | 정지 명령(`stop`). 차체 DISABLE |

### 5.4 지시 상태 (`orderState`)와 거절 이유

개정 E 3-3의 로봇 지시 실행 상태(수신, 수락·거절, 실행 중, 단계 재시도, 일시정지, 완료, 실패, 취소) 중 서버가 구분해야 하는 것만 값으로 두었다 (BE 제안). 거절은 `orderState`가 아니라 `rejectedOrder`로 알린다 (4.2).

| 값 | 뜻 |
| --- | --- |
| `ACCEPTED` | 받았고 실행한다 |
| `RUNNING` | 실행 중 |
| `PAUSED` | 일시정지 |
| `COMPLETED` | 모든 단계 성공 |
| `FAILED` | 단계 실패(재시도 초과)로 멈췄다 |
| `CANCELLED` | `cancel`로 취소됐다 |

거절 이유 `rejectedOrder.reason` (BE 제안). 개정 E는 "모드·인터록·비트 표를 보고 결정"이라고만 적었다.

| 값 | 뜻 |
| --- | --- |
| `BUSY` | 다른 지시를 실행 중 |
| `MODE` | 지시를 받을 수 없는 모드 (`STOP`, `FAULT`, `TELEOP` 등) |
| `INTERLOCK` | 인터록 조건이 맞지 않음 |
| `UNKNOWN_BIT` | 비트 표에 없는 `bitId` |
| `INVALID_ORDER` | 형식이나 값이 틀림 |

### 5.5 작업 상태 (`task status`)

서버의 작업 FSM이 관리하고 관제 화면도 같은 값을 쓴다. 로봇에는 보내지 않는다. 전이는 [task-state.md](task-state.md)에 있다.

| 값 | 뜻 | 종료 상태 |
| --- | --- | --- |
| `PENDING` | 생성됐고 아직 지시하지 않았다 | |
| `RUNNING` | 진행 중이다. 지시 실행, 서버 판정, 설비 정지·재가동을 포함한다 | |
| `HALTED` | 멈춰서 운영자의 재개·종료를 기다린다 | |
| `COMPLETED` | 정비하고 복귀까지 마쳤다 | ✔ |
| `ABORTED` | 운영자가 종료했다 | ✔ |
| `DISMISSED` | 현장 확인 결과 이상이 없어(오경보) 복귀까지 마쳤다 (FR-03) | ✔ |
| `ESCALATED` | 현장 확인으로 판정할 수 없어 점검 요청으로 넘기고 복귀까지 마쳤다 (FR-04) | ✔ |

### 5.6 비트 (`bitId`)와 체결 볼트 표

MVP 시연의 체결부 1곳과 비트다 ([MVP 시나리오](mvp-scenario.md)). 체결 대상은 M5 너트이고, 8mm 렌치(소켓)로 돌린다 (2026-11-03 HW 합의).

| 값 | 비트 | 체결 대상 | 설비·볼트 ID |
| --- | --- | --- | --- |
| `SKT8` | 8mm 소켓 | M5 육각 너트 (폭 8mm) | `eq-lin-01` / `eq-lin-01-b01` |

- 너트도 볼트와 같은 필드(`boltId`, `FASTEN.boltIds`, `INSPECTION_RESULT.boltId`)와 같은 ID 규칙을 쓴다. 이 문서에서 "볼트"는 너트를 포함한다.
- v0.9까지의 표(체결부 3곳, M4: `HEX3` 모터 브래킷 렌치볼트, `SKT7` 필로우 블록 A 육각 머리 볼트, `PH2` 필로우 블록 B 십자 볼트, 하드웨어 아키텍처 4-3)는 MVP에서 뺐다. 범위를 다시 넓히면 되살린다.
- 서버 설정(`a201.bolts`)은 이 표다. 서버 테스트는 볼트·비트가 여러 개인 흐름을 보려고 v0.9까지의 표를 테스트 설정에 따로 둔다.
- **시뮬레이터·모의 서버(`known_bits`)는 아직 v0.7 표 그대로다.** 바꾸는 일은 RS가 따로 한다 ([MVP 시나리오](mvp-scenario.md) 6장).
- 비트 목록의 원본은 HW 비트 표 파일(`config/bits/<bit_id>.yaml`)이다. 서버는 문자열로만 다루고 값 목록 제약을 두지 않는다.
- 서버는 비트 ID를 20자까지 저장한다 ([ERD](erd.md) 3.4 `bit_id`). 체결 볼트 표의 비트가 이보다 길면 서버가 뜨지 않고, 로봇이 보고한 비트는 20자로 자른다 ([작업 상태](task-state.md) 6장).
- 체결 볼트 표(볼트 → 비트)는 서버 DB가 원본이고, 로봇은 사본(`equipment_cache.yaml`)을 쓴다 (개정 E 9-3). 설비 작업 부위 표([ERD](erd.md) 4.2 `equipment_target`)에 `bit_id`를 두는 것이 BE 안이다 ([D-13](#9-결정-필요)).
- 이 표가 v0.1의 이상 유형 → 작업 → 도구 표(-94 규칙표)를 대신한다.

### 5.7 현장 확인 값 (`torqueMark`, `robotVerdict`)

개정 E 예시에는 `MISALIGNED`와 `LOOSE_SUSPECTED`만 있다. 나머지는 BE 제안이다 (RS·AI 확인).

| `torqueMark` | 뜻 |
| --- | --- |
| `ALIGNED` | 마킹이 맞다 |
| `MISALIGNED` | 마킹이 어긋났다 (볼트가 돌았다) |
| `NOT_VISIBLE` | 마킹을 읽지 못했다 |

| `robotVerdict` | 뜻 |
| --- | --- |
| `OK` | 이상 없음 |
| `LOOSE_SUSPECTED` | 풀림 의심 |
| `UNKNOWN` | 판정할 수 없음 |

로봇은 1차 판정만 하고, 실제 문제인지는 서버가 정한다 (개정 E 판단2). 서버의 판정 규칙은 [task-state.md](task-state.md) 4장에 있다.

### 5.8 실패 코드 (`failureCode`)

`STEP_FINISHED`·`ORDER_FINISHED`의 `failureCode`와 작업의 멈춘 이유(`halt_reason`)에 쓴다 (FR-08). 개정 E에는 `NG_EQUIPMENT_RUNNING`만 있고, 나머지는 BE 제안이다 (RS 확인).

| 값 | 누가 | 언제 |
| --- | --- | --- |
| `NAV_FAILED` | 로봇 | 목표에 가지 못했다 (경로 없음, 시간 초과) |
| `DOCK_FAILED` | 로봇 | 도킹하지 못했다 (마커 미검출 등) |
| `UNDOCK_FAILED` | 로봇 | 언도킹하지 못했다 |
| `BIT_CHANGE_FAILED` | 로봇 | 비트를 내려놓거나 집지 못했다. 장착 확인 실패를 포함한다 (FR-13, FR-14) |
| `INSPECT_FAILED` | 로봇 | 볼트 확인 자체를 하지 못했다 (카메라·인식 실패). 마킹을 읽지 못한 것은 실패가 아니라 `NOT_VISIBLE`이다 |
| `FASTEN_FAILED` | 로봇 | 체결 결과가 NG다 (회전수 범위 밖, 시간 초과) |
| `NG_EQUIPMENT_RUNNING` | 로봇 | 설비가 `DISABLED`가 아니어서 정렬·체결을 시작하지 않았다 (개정 E) |
| `DEVICE_FAULT` | 로봇 | 장치 고장으로 지시를 더 진행할 수 없다 (`FAULT` `FATAL`) |
| `INTERNAL_ERROR` | 로봇·서버 | 그 밖의 오류. 서버는 형식이 틀린 실패 보고를 받으면 이 코드로 멈춘다 |
| `ORDER_REJECTED` | 서버 | 로봇이 지시를 거절했다 (`rejectedOrder.reason`) |
| `NO_RESPONSE` | 서버 | 지시를 보냈지만 정한 시간 안에 수락·거절이 없었다 ([6.1](#61-전달-확인)) |
| `BOLT_CHECK_FAILED` | 서버 | 정비 뒤 `CHECK_BOLT`에서 `OK`가 아닌 볼트가 있다 |
| `STOP_REQUESTED` | 서버 | 운영자가 중단했다 |
| `LINK_LOST` | 서버 | 로봇과 통신이 끊겼다. 서버가 끊김 신호를 받았을 때다. 마지막 통신 뒤 약 7.5초 ([6.3](#63-통신-단절-fr-27-nfr-02), 2026-11-13 PM. **구현 전**) |
| `ROBOT_STOP` | 서버 | 로봇이 `STOP` 모드에 들어갔다. 관제 화면에 알리고 운영자가 재개할지 종료할지 고른다 (2026-11-13 PM, 4.5. 구현 전). 하드웨어 비상정지는 두지 않는다 (요구사항 FR-26, 2026-11-10) |
| `EQUIPMENT_FAULT` | 서버 | 설비 정지·재가동에 실패했다: 명령 거절, 응답 시간 초과, 설비 `FAULT`, 게이트웨이 끊김. **#153에서 추가 (구현 전)**, [task-state.md](task-state.md) 7.2 |
| `BASELINE_NOT_RECOVERED` | 서버 | 재가동 뒤 진동이 기준선으로 돌아오지 않았다 (개정 E 판단4). 기준은 [D-4](#9-결정-필요). **#153에서 추가 (구현 전)** |

## 6. 신뢰성과 시간 규칙

### 6.1 전달 확인

개정 E대로 별도 ack 메시지를 두지 않는다 (2026-10-29 BE 결정). 아래 시간 값은 BE 제안이고 실측 후 조정한다.

| 보내는 것 | 확인하는 방법 | 시간 안에 확인이 없으면 |
| --- | --- | --- |
| 로봇 → 서버 `event` | QoS 1과 서버의 세션 유지([7장](#7-브로커-연결)). 로봇은 브로커가 받았다는 응답(PUBACK)을 받은 뒤 로컬 대기열에서 지운다 (소프트웨어 11-2) | — |
| 서버 → 로봇 `order` | `state`의 `orderId`가 그 지시면 수락, `rejectedOrder.orderId`가 그 지시면 거절. 그 지시의 `STEP_STARTED`·`STEP_FINISHED`·`ORDER_FINISHED`가 와도 수락으로 본다 (`state`와 `event`는 토픽이 달라 순서가 바뀔 수 있다) | 5초 안에 없으면 작업을 `HALTED`(`NO_RESPONSE`)로 둔다. 자동으로 다시 보내지 않는다 |
| 서버 → 로봇 `instantActions` | `state`의 `actionStates`에 그 `actionId`가 `FINISHED` 또는 `FAILED`로 나온다 | 5초 안에 없으면 `operator_action.result`를 `NO_ACK`로 둔다 |

- 서버는 `order`·`instantActions`를 보낼 때 MQTT 5 메시지 만료(Message Expiry Interval)를 3초로 건다. 로봇이 끊겨 있다가 다시 붙었을 때 서버가 이미 실패로 처리한 지시를 늦게 받아 실행하는 일을 막는다.
- 확인 대기 5초는 만료 3초에 `state` 발행 지연을 더한 값이다. 지시 수락은 상태 변화라 `state`가 바로 나간다 (1Hz 주기를 기다리지 않는다).
- 그래도 5초 뒤에 수락이 보일 수 있다 (지시는 3초 안에 닿았는데 `state`가 늦은 경우). 서버는 응답 없음으로 정리한 지시나 즉시 명령이 뒤늦게 수락된 것을 보면 기록을 수락으로 고친다 (구현). 그래서 작업은 멈춰 있는데 로봇이 움직이면 6.4대로 `pause`를 보낸다 (구현 2차).

### 6.2 순서와 중복

- 같은 토픽의 QoS 1 메시지는 브로커가 순서를 지킨다.
- 로봇은 이벤트를 대기열 하나로 보낸다. 새 이벤트도 쌓인 이벤트 뒤에 보낸다 (BE 제안. 개정 E 11-3 "쌓인 이벤트를 순서대로 다시 보냄"). 그래서 한 지시의 `ORDER_FINISHED`는 그 지시의 다른 이벤트보다 늦게 온다.
- 재연결 뒤 이벤트가 두 번 올 수 있다. 서버는 `eventId`로 거른다 ([4.3](#43-event-로봇-서버)).
- 서버는 받은 `eventId`를 DB에 남겨 서버가 재시작한 뒤에도 거른다 ([ERD](erd.md) 3.5 `received_robot_event`). 다른 이벤트를 기다리는 `ORDER_FINISHED`도 여기에 남겨, 기다리는 동안 서버가 재시작해도 이어서 넘긴다.

### 6.3 통신 단절 (FR-27, NFR-02)

> **안전 관련 항목**이다. 이 절을 바꾸는 MR은 리뷰어 2명이 확인한다 (Docs/AI_GUIDE.md).
> **R-2 답을 옮겼다**: 로봇 쪽은 2026-11-10 요구사항 FR-27·NFR-02, 서버 쪽은 2026-11-13 PM. 아래 "구현 전"과 "미정"은 사람이 설계해서 구현한다 (CLAUDE.md "통신 단절 시 정지 로직").

개정 E와 요구사항이 다르다. 요구사항을 따른다.

| | 개정 E | 요구사항 (FR-27, NFR-02, 2026-11-10) |
| --- | --- | --- |
| 단절 판정 | 로봇·서버의 Last Will (`CONNECTIONBROKEN`) | 5초 넘게 끊기면 단절 (10/14의 0.2초 하트비트·1초에서 바꿈) |
| 판정까지 걸리는 시간 | keep-alive × 1.5 (5초면 7.5초) | 5초 |
| 로봇 동작 | 지금 단계를 마친 뒤 `PAUSED` | 진행 중인 단계를 마치지 않고 바로 정지하고 다음 단계로 넘어가지 않음 |

서버 쪽 (2026-11-13 PM):

- 끊김(`OFFLINE`·`CONNECTIONBROKEN`)을 받으면 관제에 '연결 끊김'을 표시하고 `robot_event`에 남긴다 (구현).
- **정함, 구현 전**: 로봇 끊김이 5~10초 이어지면 서버가 그 로봇의 진행 중인 작업을 `HALTED`(`LINK_LOST`)로 바꾸고 관제에 '로봇 끊김'으로 표시한다. 구현은 #98에서 한다.
- 다시 연결돼도 서버는 스스로 재개하지 않는다. 운영자가 재개해야 한다 (D10, 소프트웨어 11-3 "서버의 재개 지시를 기다림", 2026-11-13 PM이 다시 확인).
- **정함 (2026-11-13 PM), 구현 전**: 서버는 끊김 신호(Last Will `CONNECTIONBROKEN`, 정상 종료 `OFFLINE`)를 받으면 따로 더 기다리지 않고 바로 작업을 멈춘다. 로봇의 MQTT keep-alive를 5초로 두면 Last Will은 마지막 통신 뒤 약 7.5초에 온다. 5~10초 범위 안이고, 로봇이 5초에 먼저 멈춘 뒤라 '로봇은 도는데 작업만 멈춘' 구간이 생기지 않는다. 서버에 타이머를 따로 두지 않아도 된다. 로봇 keep-alive 5초 설정은 RS가 맞춘다.
- **정함 (2026-11-13 PM), 구현 전**: 끊긴 뒤 로봇이 재연결을 5회 시도해도 붙지 않으면 관제 화면이 '재연결 시도 5회 초과. 재연결 시도를 더 하겠습니까?'를 O/X로 묻는다. O면 계속 재연결을 시도하고, X면 작업을 종료한다 (종료는 [API 명세](api.md) 4.7과 같다). 재연결에 성공해도 스스로 이어 가지 않고 운영자가 재개한다.
- 미정 (BE·RS·FE, API 명세 A-22): 로봇은 끊긴 동안 서버에 시도 횟수를 알릴 수 없다. 그래서 '5회'를 서버·화면이 무엇으로 셀지 정해야 한다. 제안: 로봇은 재접속을 멈추지 않고 정한 간격으로 계속 시도하고, 화면은 그 간격 5번만큼의 시간(예: 5초 간격이면 25초)이 지나도 `robot.link`가 연결로 돌아오지 않으면 묻는다. O를 누르면 같은 시간을 한 번 더 기다린 뒤 다시 묻는다. 로봇이 5회 뒤에 시도를 멈추게 하면, 끊긴 로봇에게 '더 시도하라'고 전할 방법이 없다.
- 미정: 로봇이 5초를 무엇으로 재는지 (MQTT keep-alive·Last Will 설정, 또는 별도 하트비트의 토픽·주기·방향). RS·HW가 정한다.

### 6.4 작업과 로봇 상태 맞추기

재연결, 서버 재시작, 늦게 온 수락 때문에 서버의 작업 상태와 로봇의 지시 상태가 어긋날 수 있다. 서버는 로봇 `state`의 `orderId`·`orderState`를 기준으로 맞춘다.

**재연결**

- 로봇: `connection` `ONLINE` → `state` 다시 발행 → 쌓인 이벤트를 순서대로 다시 보냄 → 서버의 재개 지시를 기다림 (소프트웨어 11-3).
- 서버가 재시작하면 retain된 `connection`·`state`를 바로 받고, 세션 유지 덕분에 꺼져 있던 동안의 `event`도 받는다 ([7장](#7-브로커-연결)). 그 뒤 수락을 기다리던 지시(`SENT`)와 결과를 기다리던 운영자 조작(`PENDING`)을 `state`로 다시 정리한다: `state`에 보이면 수락, 아니면 `NO_RESPONSE`·`NO_ACK`다. 대기 시간 타이머는 서버 메모리에 있어서 재시작하면 사라지기 때문이다.

**어긋났을 때**

> 멈춤과 관련된 규칙이라 사람이 확정한다 (CLAUDE.md "통신 단절 시 정지 로직"). 첫 줄은 2026-11-03 사용자가 정했고 #98 2차에서 구현했다. 둘째·셋째 줄은 2026-11-13 PM이 정했다. 둘째 줄은 구현 전이고, 셋째 줄은 구현했다. 로봇이 스스로 `STOP`에 들어간 경우(R-1, 4.5)는 구현 전이라 넣지 않았다.

| 서버 작업 | 로봇 `state` | 서버 |
| --- | --- | --- |
| HALTED | 이 작업의 지시가 `ACCEPTED`·`RUNNING` (늦은 수락, 응답 없음으로 정리한 `resume`이 늦게 실행됨, 끊겨서 `pause`가 닿지 않았던 로봇이 다시 붙음) | `pause`를 보내 멈춘다. 작업은 HALTED 그대로. 운영자가 다시 재개한다 (**정함·구현**, 2026-11-03 사용자 2차) |
| RUNNING | 이 작업의 지시가 `PAUSED` (통신 단절로 로봇이 멈춤 등) | 끊김이 서버 기준([6.3](#63-통신-단절-fr-27-nfr-02))을 넘었으면 작업은 이미 HALTED(`LINK_LOST`)이고 운영자가 재개한다 (**정함**, 2026-11-13 PM. 구현 전). 서버 기준보다 짧게 끊겨 작업은 RUNNING인데 로봇만 멈춘 경우는 미정이다. 관제에 표시한다 |
| RUNNING, HALTED | 이 작업의 지시가 끝났는데 `ORDER_FINISHED`가 오지 않음 | 이벤트가 쌓여 있다가 오기를 기다린다. 서버가 `state`에서 지시가 끝난 것을 처음 본 뒤 10초가 지나도록 오지 않으면 작업의 `order_result_overdue`를 켜서 관제에 알린다 (**정함**, 2026-11-13 PM. **구현**). 작업 상태는 바꾸지 않고 로봇에 명령도 보내지 않는다. 새 메시지 종류를 만들지 않고 `task.updated`와 작업 상세·목록에 싣는다. 끝 보고가 뒤에 오면 평소대로 처리하고 표시를 끈다. 멈춘 작업(HALTED)에도 켠다. 그 작업의 재개가 409 `ORDER_RESULT_PENDING`으로 거절되는 이유를 보여 준다 (아래 표). `ORDER_FINISHED`는 받았고 남은 이벤트를 기다리는 동안(4.3)에는 켜지 않는다 ([API 명세](api.md) 4.2, A-21) |

- 멈춘 작업의 `pause`는 `state`의 `orderId`나 `orderState`가 바뀔 때, 로봇이 `ONLINE`이 된 뒤 첫 `state`, 서버가 브로커에 다시 붙어 받은 retain `state`, 운영자 `pause`가 `NO_ACK`로 끝났을 때(한 번 더) 본다. 같은 `state`가 1Hz로 와도 다시 보내지 않는다. 로봇이 연결되어 있지 않거나, 재개 결과나 `pause` 결과를 기다리는 중이면 보내지 않는다. 서버가 보낸 `pause`의 `NO_ACK`·거부로는 다시 보내지 않는다. 서버 기록은 `operator_action`의 `source: SERVER`다 ([API 명세](api.md) 4.5).

**재개·종료 때 보낼 것** (구현 2차. 서버의 마지막 지시가 살아 있을 때 로봇 `state`로 정한다. 끝난 지시면 서버 기록대로 한다. [API 명세](api.md) 4.6, 4.7)

| 로봇 `state`의 이 작업 지시 | 재개 | 종료 |
| --- | --- | --- |
| `PAUSED` (`ACCEPTED`·`RUNNING`도) | `resume` | `cancel` |
| `COMPLETED` (중단과 지시 완료가 엇갈림) | 서버가 `ORDER_FINISHED`를 받았으면 그 지시가 끝난 뒤 하려던 판단(판정, 다음 지시)을 이어서 한다. 아직 못 받았으면 받지 않는다 (409 `ORDER_RESULT_PENDING`, 2026-11-03 결정) | 보내지 않음 |
| `FAILED`·`CANCELLED`, 또는 지시가 거절·응답 없음으로 끝남 | 실패한 단계(없으면 시작하지 않은 첫 단계)부터 남은 단계로 새 지시. `ORDER_FINISHED`를 아직 못 받았으면 위와 같이 409 | 보내지 않음 |
| 없음 (다른 지시이거나 `null`. 로봇 재시작 등) | 수락한 지시면 `LOST`로 끝내고 위 줄처럼 새 지시. 수락 전(`SENT`)이면 409 (5초 안에 수락·응답 없음이 정해진다) | 수락한 지시면 `LOST`로 끝내고 보내지 않음. 수락 전이면 `cancel` |
| 지시와 상관없이 서버가 멈춘 경우 (`BOLT_CHECK_FAILED`, 서버 단계 실패) | 멈춘 곳부터 다시 한다. `BOLT_CHECK_FAILED`면 그 볼트로 정비 지시를 다시 보낸다 | 보내지 않음 |

- 재개는 로봇이 연결돼 있고, 로봇이 `ONLINE`이 된 뒤의 새 `state`를 서버가 받았어야 한다 (아니면 409 `ROBOT_OFFLINE`). 재시작한 로봇은 지시를 잃었을 수 있어 그 전 `state`로 정하지 않는다. 종료는 로봇이 끊겨 있거나 `state`를 모르면 서버 기록대로 `cancel`을 보낸다.
- 단계가 실패한 로봇은 `FAULT` 모드에 있다. 개정 E 6-4에는 `FAULT`에서 `IDLE`로 돌아가는 MQTT 수단이 없어서, 새 지시를 보내도 `MODE`로 거절될 수 있다 ([D-16](#9-결정-필요)).

## 7. 브로커 연결

D-2(2026-10-21)로 MQTT + EMQX를 쓴다. v0.1 8장의 WebSocket 안은 지웠다.

| | 로봇 | 서버(백엔드) |
| --- | --- | --- |
| 접속 | MQTT over WebSocket. EC2 배포면 `wss://<서버>/mqtt` (443, Caddy → EMQX) | MQTT TCP. 같은 서버 안의 EMQX `:1883` (밖에 열지 않는다) |
| 인증 | 장치별 브로커 계정 ([API 명세](api.md) 9.3) | 백엔드 브로커 계정 |
| 클라이언트 ID | 로봇 ID | 환경마다 고정 (`backend-{환경}`). `telemetry`용 연결은 그 뒤에 `-telemetry`. 같은 ID로 두 곳이 붙으면 서로 끊으므로 로컬 개발은 각자 EMQX를 띄운다 |
| 세션 | RS가 정한다 | MQTT 5 Clean Start=false, Session Expiry 1시간. 서버가 재시작하는 동안 온 QoS 1 이벤트를 브로커가 보관한다. `telemetry`용 연결은 Clean Start=true, Session Expiry 0이라 꺼진 동안의 `telemetry`는 버린다 |
| keep-alive | RS가 정한다 (4.1 예시는 5초) | 5초. 서버가 비정상으로 끊기면 로봇이 7.5초 안에 Last Will을 받는다. 서버는 끊기면 1초부터 두 배씩, 최대 5초 간격으로 다시 붙는다 |
| 그 밖 | | `mm/v1/server/connection`에 Last Will ([4.6](#46-mmv1serverconnection-서버-로봇)). `order`·`instantActions`에 메시지 만료 3초 ([6.1](#61-전달-확인)) |

- 서버가 상대하는 로봇은 서버 설정 `ROBOT_ID`(기본 `mm-01`) 하나다. 로봇 등록(-95) 전까지 서버 하나는 로봇 하나만 받는다. 다른 로봇 ID의 메시지는 처음 한 번 경고를 남기고 버리고, 그 로봇에는 지시를 보내지 않는다. 그래서 서버 하나가 실기(`mm-01`)와 시뮬레이션 로봇(`sim-01`)을 함께 받지는 못한다.
- `ROBOT_ID`가 비었거나 토픽에 쓸 수 없는 값(`/`·`+`·`#`·공백이 들어감, `server`·`equipment`)이면 서버가 시작하지 않는다. 대소문자는 바꾸지 않고 토픽의 로봇 ID와 그대로 맞춘다.

- 개정 E(하드웨어 9-1)는 시연을 시연장 안 관제 PC의 로컬 서버로 하자고 한다. 배포 위치와 로봇이 붙을 브로커 주소는 인프라(-29)가 정한다 ([D-15](#9-결정-필요)).
- 영상은 MQTT로 보내지 않는다 (NFR-06). 개정 E는 머리·손목 카메라 영상을 `web_video_server`(HTTP MJPEG)로 따로 내보낸다. 화면이 보는 카메라를 바꿀 때는 영상 주소만 바꾸면 되므로 **카메라 전환 메시지는 두지 않는다** (BE 안, [API 명세](api.md) 8.5).

## 8. 작업 1회 예시

MVP 시연물(M5 너트 `eq-lin-01-b01`)의 풀림을 확인하고 `SKT8` 비트로 다시 체결하는 경우다. MVP에서 로봇이 실제로 하는 단계와 stub 단계는 [MVP 시나리오](mvp-scenario.md) 3장에 있다. `STEP_STARTED`·`STEP_FINISHED`와 주기적인 `state`는 줄였다. 괄호 안의 서버 단계는 아직 구현 전이다 ([task-state.md](task-state.md) 7장).

```mermaid
sequenceDiagram
    participant S as 서버
    participant R as 로봇
    Note over S: 이상 이벤트 → 작업 17 생성 (PENDING)
    S->>R: order ord-17-1 INSPECTION (NAVIGATE, DOCK, CHECK_BOLT b01)
    R-->>S: state ord-17-1 ACCEPTED
    R->>S: event INSPECTION_RESULT b01 LOOSE_SUSPECTED
    R->>S: event ORDER_FINISHED COMPLETED
    Note over S: 판정: 정비 (b01, 볼트 표 → SKT8)
    Note over S: (승인 R-3) (사전 검증 FR-24) (설비 정지 PARK → DISABLE)
    S->>R: order ord-17-2 MAINTENANCE (CHANGE_BIT SKT8, NAVIGATE, DOCK, FASTEN b01, CHECK_BOLT b01)
    R-->>S: state ord-17-2 ACCEPTED
    R->>S: event BIT_CHANGE_RESULT OK
    R->>S: event FASTEN_RESULT b01 OK
    R->>S: event INSPECTION_RESULT b01 OK
    R->>S: event ORDER_FINISHED COMPLETED
    Note over S: (설비 재가동 ENABLE → HOME → RUN) (진동 기준선 복귀 확인)
    S->>R: order ord-17-3 RETURN (UNDOCK, NAVIGATE home)
    R->>S: event ORDER_FINISHED COMPLETED
    Note over S: 작업 17 COMPLETED
```

중단하고 재개하는 경우:

1. 체결 중에 운영자가 중단한다 → 서버가 `pause`(`ia-31`)를 보내고 작업을 `HALTED`(`STOP_REQUESTED`)로 기록한다 ([task-state.md](task-state.md) 9장 4번의 BE 안)
2. 로봇이 멈추고 `state`에 `mode: PAUSED`, `actionStates`에 `ia-31` `FINISHED`를 적는다 → 서버가 조작 결과를 `ACCEPTED`로 남긴다
3. 운영자가 재개한다 → 서버가 `resume`(`ia-32`)을 보낸다 → `ia-32` `FINISHED`를 확인하면 작업을 `RUNNING`으로 되돌린다
4. 로봇은 같은 지시를 이어서 실행한다. 멈춘 단계를 처음부터 다시 할지는 RS가 정한다. 다시 하면 `STEP_STARTED`가 다시 오고 서버는 새 시도로 남긴다

단계가 실패한 경우:

1. `CHANGE_BIT`이 재시도 3번 뒤에도 실패한다 → `STEP_FINISHED` `FAILED`, `ORDER_FINISHED` `FAILED`(`BIT_CHANGE_FAILED`) → 작업 `HALTED`. 로봇은 `FAULT`
2. 운영자가 원인을 고친다. 로봇이 `FAULT`에서 `IDLE`로 돌아오는 방법은 RS가 정한다 ([D-16](#9-결정-필요))
3. 운영자가 재개한다 → 지시가 이미 끝났으므로 서버는 실패한 단계부터 남은 단계로 새 지시(`ord-17-3`)를 보낸다

## 9. 결정 필요

| # | 내용 | 정하는 곳 | 상태 |
| --- | --- | --- | --- |
| D-1 | 단계 진행 주체 | RS(-72) | **닫힘**: 개정 E. 서버는 단계 목록 지시를 보내고 로봇이 진행한다 |
| D-2 | 전송 방식 | 팀, 인프라(-29), RS(-63) | **닫힘** (2026-10-21): MQTT + EMQX |
| D-3 | 설비 앞 정차 좌표를 어디서 관리하나 | RS(-66) | **닫힘**: 개정 E. 서버는 목표 이름(`{equipmentId}.dock`)만 보내고 좌표는 로봇 지도에 둔다 |
| D-4 | 작업 결과 자동 판정 | AI, HW, 설비 데이터(-100) | 바뀜: 정비 뒤 `CHECK_BOLT`(마킹)와 진동 기준선 복귀(개정 E 판단4, 서버). 2026-11-13 PM: 기준선 복귀는 서버가 자동으로 판정하고, 판정이 안 될 때는 사람이 관제 화면에서 확인한다. 판정 기준은 아직 없다 |
| D-5 | 작업 뒤 홈 복귀 | 팀 | **닫힘**: 개정 E의 복귀 지시. `RETURN` 단계 구성과 목표 이름 `home`은 BE 제안 (5.1) |
| D-6 | 통신 단절 기준 | HW, RS(-73) | R-2로 이어짐 |
| D-7 | 이상 유형·작업 이름 | AI(-89), BE(-94) | 바뀜: 볼트만 다룬다. 볼트 → 비트 표 (5.6). `torqueMark`·`robotVerdict` 값은 RS·AI 확인 (5.7) |
| D-8 | 작업 생성 시점 | BE, PM | 유지: 이상 이벤트를 받으면 작업을 만들고 점검 지시부터 보낸다. 개정 E의 판단1(출동) → 점검 지시와 같다 |
| R-1 | 하드웨어 비상정지, 정지 버튼(`stop`)을 부르는 API, 정지가 작업에 주는 영향 | PM, HW | **일부 닫힘.** 하드웨어 비상정지는 두지 않는다 (2026-11-10, 요구사항 FR-26). 관제 정지 버튼과 `stop` API는 만들지 않는다 (2026-11-13 PM, 4.5). 로봇이 스스로 `STOP`에 들어가면 화면에 알리고 운영자가 재개·종료를 고른다 (2026-11-13 PM, 4.5. 구현 전). 남은 것: 재개를 골랐을 때 `STOP`을 푸는 방법 |
| R-2 | 단절 판정 기준과 하트비트 | HW, RS(-73), 팀 | **일부 닫힘.** 로봇은 5초 넘게 끊기면 바로 멈춘다 (2026-11-10, 요구사항 FR-27). 서버는 끊김이 5~10초 이어지면 작업을 멈추고 '로봇 끊김'으로 표시하며, 다시 연결돼도 운영자가 재개한다 (2026-11-13 PM, 6.3. 구현 전). 서버는 끊김 신호를 받으면 바로 멈추고(약 7.5초), 재연결 5회 뒤에도 붙지 않으면 화면이 계속할지 묻는다 (2026-11-13 PM, 6.3). 남은 것: 로봇이 5초를 재는 방법, 재연결 5회를 세는 방법 |
| R-3 | 작업마다 운영자 승인 | PM | #33 댓글에 답이 없다. **2026-11-10 BE(박윤진): 넣되 끌 수 있게 구현** ([task-state.md](task-state.md) 7.5). 판정이 풀림이면 정비 지시 전에 승인을 기다리고, 서버 설정 `OPERATOR_APPROVAL_REQUIRED`로 끈다. 로봇과 주고받는 메시지는 바뀌지 않는다. 기다리는 동안 살아 있는 지시가 없을 뿐이다. **2026-11-13 PM: 시연과 10회 측정은 승인을 끄고 한다.** 승인이 없으므로 NFR-01에서 사람 개입으로 볼지는 정하지 않는다 (시험해 보고 승인을 다시 켜면 그때 정한다) |
| D-9 | `state`·`event` 필드(`rejectedOrder`, `actionStates`, `eventId`, `ORDER_FINISHED`와 `eventCount`), 이벤트를 대기열 하나로 순서대로 보내기, 고장 때 `ORDER_FINISHED`, 거절 이유, 실패 코드 (4.2~4.5, 5.4, 5.8, 6.2의 BE 제안) | RS(-63, -72) | BE 제안 |
| D-10 | `connection` 값 (`OFFLINE`, `CONNECTIONBROKEN`) | RS(-63) | BE 제안: VDA 5050대로 세 값 (4.1) |
| D-11 | 정비 지시에 `NAVIGATE`·`DOCK`을 남기고 `UNDOCK`은 복귀 지시로 옮김 | RS(-72) | BE 제안 (5.1) |
| D-12 | `DOCK`의 마커 번호를 서버가 보낼지 | RS(-66), 설비 데이터(-100) | BE 제안: 서버는 `equipmentId`만 보내고 로봇이 사본에서 찾는다. 서버 등록부에 마커 정보를 두지 않는다 |
| D-13 | 체결 볼트 표를 어디에 둘지 | 설비 데이터(-100) | BE 제안: `equipment_target`에 `bit_id` (5.6) |
| D-14 | 진동·이상 이벤트를 설비 토픽(`mm/v1/equipment/...`)으로 받을지. [API 명세](api.md) 6.4·7.1은 HTTP로 받는 안이다 | 설비 데이터(-100), 이상 이벤트(-102), 게이트웨이(-127) | 게이트웨이 제안 (2026-11-03): 진동 요약·이상 이벤트는 HTTP(6.4·7.1), 설비 연결·상태·명령은 MQTT([설비 통신 규격](equipment-protocol.md)). 명령 완료는 `CMD_DONE`으로 본다 |
| D-15 | 배포 위치(시연장 관제 PC 로컬 서버 또는 EC2)와 브로커 주소 | 인프라(-29) | 그쪽에서 정한다 |
| D-16 | 로봇이 새 지시를 받을 수 있는 모드(`IDLE`)로 돌아가는 방법. 개정 E 6-4의 `FAULT` → `IDLE`("원인 해소 후 확인")에 MQTT 수단이 없고, `PAUSED`에서 `cancel`한 뒤의 모드도 없다. 그대로면 단계 실패 뒤 재개(새 지시)와, 종료 뒤 다음 작업이 거절된다 | RS(-72), HW | 질문만 한다. 서버는 로봇 `mode`가 `IDLE`일 때만 대기 작업을 시작한다 |

## 10. v0.1에서 바뀐 것

| v0.1 | v0.2 |
| --- | --- |
| 공통 바깥 형식 (`v`, `type`, `msg_id`, `robot_id`, `ts`, `payload`) | 토픽이 종류를 나눈다. 필드는 camelCase, 공통 필드는 `schemaVersion`·`ts`·`robotId` |
| 토픽 `a201/robot/{robot_id}/up/{type}`, `.../down/{type}` | `mm/v1/{robotId}/connection`, `state`, `event`, `order`, `instantActions` |
| `robot.status` (0.2초, 하트비트 겸) | `state` (1Hz + 변화 시, retain). 하트비트는 R-2 |
| `server.heartbeat` | `mm/v1/server/connection` (Last Will). 하트비트는 R-2 |
| `step.start` (단계 하나씩) | `order` (단계 목록) |
| `step.progress` | 없음. `STEP_STARTED`·`STEP_FINISHED`로 대신한다 |
| `step.result` | `event`의 `STEP_FINISHED`, `ORDER_FINISHED`, 단계별 결과 이벤트 |
| `task.stop`, `robot.resume`, `task.end` | `instantActions`의 `pause`, `resume`, `cancel`. 정상 종료는 따로 알리지 않는다 (복귀 지시가 마지막 지시) |
| `robot.estop` | 없음 (하드웨어 비상정지 없음, R-1). `stop`·`clearStop`, `STOP_ENTERED`·`STOP_CLEARED` |
| `ack`와 재전송 | 없음. `state`로 확인한다 (6.1) |
| 단계 `NAVIGATE`, `INSPECT`, `TOOL_SWAP`, `TOOL_CHECK`, `ALIGN`, `EXECUTE`, `VERIFY` | `NAVIGATE`, `DOCK`, `CHECK_BOLT`, `CHANGE_BIT`, `FASTEN`, `UNDOCK`. 정렬은 `FASTEN` 안에서, 결과 확인은 `CHECK_BOLT`와 진동 확인으로 한다 |
| 이상 유형 → 작업 → 도구 (`BOLT_LOOSE` → `BOLT_TIGHTEN` → `SCREWDRIVER` 등) | 볼트 → 비트 (`HEX3`, `SKT7`, `PH2`), 체결 볼트 표 |
| 로봇 모드 `IDLE`, `WAITING`, `RUNNING`, `HALTED`, `ESTOP` | `BOOT`, `IDLE`, `AUTO`, `PAUSED`, `TELEOP`, `FAULT`, `STOP` |
| 로봇 ID `amr-01` | `mm-01` |
| 시각 KST ISO-8601 | UTC epoch 밀리초 (HTTP API는 KST 그대로) |

서버 코드와 DB는 V3 마이그레이션에서 v0.2에 맞췄다 ([task-state.md](task-state.md) v0.4). MQTT로 주고받는 부분은 #137에서 붙였다 (`backend/.../robot` 패키지, V4).

## 11. 변경 이력

| 버전 | 날짜 | 내용 | 작성 |
| --- | --- | --- | --- |
| v0.1 | 2026-10-19 | 초안 | 박윤진 |
| v0.2 | 2026-10-29 | 아키텍처 개정 E(-15) 반영: MQTT만 남김(D-2), 토픽 `mm/v1/...`, 단계 목록 지시와 즉시 명령, 단계·모드·실패 코드, camelCase·UTC epoch ms, 앱 수준 ack 대신 `state`로 확인, 카메라 전환 메시지는 두지 않음. 단절·정지·승인은 R-1~R-3 답 대기 | 박윤진 |
| v0.3 | 2026-10-29 | -138 구현 리뷰 반영: 단계 이벤트도 지시 수락으로 봄(6.1), 서버가 받은 ID를 정규화함(2장), 비트 ID 길이 20자(5.6) | 박윤진 |
| v0.4 | 2026-10-29 | 연결 기록은 `connection` 토픽으로 정함(API 명세 A-17). 4.1에 Last Will 시각과 retain 중복을 서버가 다루는 방법 | 박윤진 |
| v0.5 | 2026-10-30 | -137 구현 반영: 받은 이벤트 테이블(6.2, ERD 3.5), 서버 keep-alive 5초·재접속 간격 최대 5초(7장), `telemetry` 구독은 -101에서(3장), 그 지시의 `ORDER_FINISHED`도 수락으로 봄(6.1, 남은 이벤트를 기다리는 동안 응답 없음으로 멈추지 않게). 메시지 형식은 그대로 | 박윤진 |
| v0.6 | 2026-11-02 | -101 구현 반영: `telemetry`는 세션을 유지하지 않는 두 번째 연결로 구독(3장, 7장). 메시지 형식은 그대로 | 박윤진 |
| v0.7 | 2026-11-02 | 5.8에 서버 실패 코드 `EQUIPMENT_FAULT`·`BASELINE_NOT_RECOVERED`(설계, 구현 전). 메시지 형식은 그대로 | 박윤진 |
| v0.8 | 2026-11-03 | D-14에 게이트웨이 제안(-127)과 [설비 통신 규격](equipment-protocol.md) 연결(1장, 3장). 메시지 형식은 그대로 | 박민영 |
| v0.9 | 2026-11-03 | -98 1차 구현 반영: `pause`·`resume`·`cancel` 발행과 `actionStates` 확인(4.5), `actionId`는 `ia-{operator_action_id}`, 재개·종료 때 보낼 것은 서버 지시 기록으로 정함(6.4 맞추기는 2차라고 4.2·6.1·6.4에 표시). 메시지 형식은 그대로 | 박윤진 |
| v0.10 | 2026-11-03 | MVP 범위 축소: 5.6 비트 표를 M5 너트 1곳·`SKT8` 하나로 바꿈, 4.4·8장 예시를 맞춤. 단계별 stub 규칙은 [MVP 시나리오](mvp-scenario.md). 메시지 형식은 그대로 | 권태혁 |
| v0.11 | 2026-11-04 | -98 2차 구현 반영: 멈춘 작업인데 로봇이 움직이면 `pause`(6.4, 보는 때와 보내지 않는 때, 4.5 `pause` 줄), 재개·종료 때 로봇 `state`로 정함(6.4 표: 결과를 못 받았으면 409, 로봇에 없는 지시는 `LOST`), 4.2·6.1의 "2차" 표시를 구현으로. MR 전 리뷰: 운영자 `pause` `NO_ACK` 뒤 한 번 더·끊긴 로봇 제외, 재연결 뒤 새 `state` 전에는 모름, 6.4 줄마다 상태 표시, 4.1 중복 기준. 메시지 형식은 그대로 | 박윤진 |
| v0.12 | 2026-11-04 | 5.6: 서버 체결 볼트 표를 MVP 한 줄로 맞춤, 서버 테스트는 v0.9까지의 표를 따로 씀. 시뮬레이터·모의 서버는 아직. 메시지 형식은 그대로 | 박윤진 |
| v0.13 | 2026-11-06 | 7장: 서버가 상대하는 로봇 ID를 설정 `ROBOT_ID`(기본 `mm-01`)로 둠. 서버 하나는 로봇 하나, 쓸 수 없는 값이면 시작하지 않음. 메시지 형식은 그대로 | 박윤진 |
| v0.14 | 2026-11-09 | 관제 웹 원격 조작: [원격 조작 규격](teleop-protocol.md) 초안 v0.1을 1장·3장·4.5·5.3에 연결. 토픽 `teleop`과 즉시 명령 `teleopStart`·`teleopEnd`를 더함. 기존 메시지 형식은 그대로 | 이승민 |
| v0.15 | 2026-11-10 | R-3: 운영자 승인을 서버에 넣고 설정으로 끌 수 있게 함. 메시지 형식은 그대로 | 박윤진 |
| v0.16 | 2026-11-13 | PM 답 반영, 문서만 바꿈: 관제 정지 버튼과 `stop` API를 만들지 않음(4.5, R-1), 로봇 끊김이 5~10초 이어지면 서버가 작업을 멈추고 운영자가 재개(4.1, 5.8, 6.3, 6.4, R-2. 구현 전), 끝 보고가 5~10초 안에 오지 않으면 작업 필드로 알림(6.4. 구현 전), 서버 끊김 기준은 끊김 신호를 받는 즉시(약 7.5초)·재연결 5회 뒤 계속할지 화면에서 물음(6.3), 로봇이 스스로 `STOP`에 들어가면 화면에 알리고 운영자가 재개·종료를 고름(4.5), 기준선 복귀는 서버 자동 판정(D-4), 시연·10회 측정은 승인 끔(R-3). 6.3 표를 요구사항 11/10 변경(5초, 바로 정지)에 맞춤. 메시지 형식은 그대로 | 권태혁 |
| v0.17 | 2026-11-13 | 6.4 셋째 줄 구현: 지시가 끝났다고 `state`에 보인 뒤 10초가 지나도록 `ORDER_FINISHED`가 없으면 작업의 `order_result_overdue`를 켠다. 멈춘 작업에도 켜고, 남은 이벤트를 기다리는 동안에는 켜지 않는다. 로봇과 주고받는 메시지는 그대로 | 박윤진 |
