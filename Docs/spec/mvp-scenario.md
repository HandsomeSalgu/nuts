# MVP 시나리오와 stub 규칙

> **상태: 초안 v0.4** (2026-11-13, 권태혁) (에픽 )
>
> 일정 때문에 줄인 MVP 시연의 고정값과, 로봇이 아직 못 하는 단계를 어떻게 처리할지(stub) 정한다.
> 메시지 형식과 서버 동작은 [로봇–서버 통신 규격](robot-server-protocol.md)(v0.10)과 [작업 상태 전이도](task-state.md)를 그대로 따른다. 이 문서는 그 위에 "MVP에서는 무엇을 실제로 하고 무엇을 흉내 내는가"만 더한다.
>
> 쓰는 곳: 실기 로봇 에이전트 (이 규칙대로 구현), 실기 E2E 시험 (이 규칙으로 합격 판단)

## 목차

1. [범위](#1-범위)
2. [고정값](#2-고정값)
3. [단계별 처리 규칙](#3-단계별-처리-규칙)
4. [stub 공통 규칙](#4-stub-공통-규칙)
5. [결정 필요](#5-결정-필요)
6. [구현과 다른 것 (후속 작업)](#6-구현과-다른-것-후속-작업)
7. [변경 이력](#7-변경-이력)

---

## 1. 범위

| | 시나리오 |
| --- | --- |
| 원래 | 이상 감지 → 설비 앞 이동 → 이상 설비에 맞춰 도구 변경 → 볼트 체결 → 결과 기록 |
| **MVP** | **이상 감지 → 너트 체결 1종 → 결과 기록** |

- **서버와 통신 규격은 바꾸지 않는다.** 서버는 지금처럼 점검 → 정비 → 복귀 지시 3건을 보낸다 (통신 규격 5.1, 작업 상태 2장).
- 로봇은 `FASTEN`만 실제로 하고, 나머지 단계는 **stub**(움직이지 않고 정해 둔 결과를 보고)으로 처리한다.
- 이렇게 정한 이유: 서버 흐름을 "체결만"으로 바꾸려면 작업 상태 전이(안전 문서, AI 리뷰 2종 + 사람 리뷰 2인)를 고쳐야 한다. 로봇 쪽 stub이 가장 싸고, 범위를 다시 넓힐 때 stub을 실제 단계로 하나씩 바꾸면 된다.

## 2. 고정값

| 항목 | 값 | 비고 |
| --- | --- | --- |
| 로봇 | `mm-01` | 실기 1대 |
| 설비 | `eq-lin-01` | 1대 |
| 체결 대상 | M5 육각 너트 1개, ID `eq-lin-01-b01` | 너트도 `boltId` 필드를 쓴다 (통신 규격 5.6) |
| 비트 | `SKT8` (8mm 소켓) | 8mm 렌치(소켓) 1개. M5 너트 폭이 8mm다 (2026-11-03 HW 합의) |
| 체결 볼트 표 | `eq-lin-01` / `eq-lin-01-b01` / `SKT8` 한 줄 | 통신 규격 5.6 |

- 비트 교체가 없으므로 `SKT8`은 시연 내내 끼워 둔다. 로봇 `state.bitId`는 처음부터 `SKT8`이다.

### 2.1 시연 운영 조건 (2026-11-13 PM)

| 항목 | 정한 것 | 비고 |
| --- | --- | --- |
| 서버 | dev 환경에서 시연한다 | 10회 측정도 같다 |
| 운영자 승인 | 끈다 (`OPERATOR_APPROVAL_REQUIRED=false`) | 사람 개입 없이 한 번에 가는 흐름이다. 10회 측정도 승인 없이 한다. 시험해 보고 바뀔 수 있다 |
| 관제 화면 버튼 | 중단·재개·종료 | 승인·거절 버튼과 정지 버튼은 넣지 않는다 |
| 기준선 복귀 | 서버가 자동으로 판정한다. 판정이 안 될 때는 사람이 관제 화면에서 확인한다 | 판정 기준(통신 규격 D-4)이 없어 서버는 아직 확인을 건너뛴다 (작업 상태 7.3). 그때까지는 사람이 결과 확인으로 본다 |
| 로봇 끊김 | 서버가 끊김 신호를 받으면(마지막 통신 뒤 약 7.5초) 작업을 멈추고 '로봇 끊김'으로 표시한다. 다시 연결돼도 운영자가 재개를 눌러야 이어 간다. 재연결 5회에도 붙지 않으면 화면이 '재연결 시도를 더 하겠습니까?'를 O/X로 묻고, X면 작업을 종료한다 | 구현 전 (통신 규격 6.3) |
| 로봇이 스스로 정지 | 관제 화면에 알리고 운영자가 재개할지 종료할지 고른다 | 구현 전 (통신 규격 4.5) |
| 끝 보고 지연 | 지시는 끝났는데 끝 보고가 5~10초 안에 오지 않으면 작업의 표시 필드로 화면에 알린다 | 구현 전 (API 10.2, A-21) |
| 카메라 영상 | 관제 화면에서 라이브로 본다 | 로컬에서 임시 동작을 확인했고 dev 라이브는 작업 중이다 (API 8.4) |
| 실기 E2E 시험 | 11/13에 한다. 늦어도 11/16(월)에는 진행한다 | #166. 최종 제출은 11/17이다 |

- dev 서버의 `.env`가 `OPERATOR_APPROVAL_REQUIRED=true`(기본값)면 판정이 풀림인 작업이 승인 대기에서 멈춘다. 시연용 관제 화면에는 승인 버튼이 없으므로 시험 전에 `false`로 바꾸고 다시 배포한다 (인프라).

## 3. 단계별 처리 규칙

서버가 보내는 지시와 단계는 통신 규격 5.1·5.2 그대로다. 로봇은 단계마다 아래처럼 처리한다.

### 3.1 점검 지시 (`INSPECTION`)

| 단계 | MVP 처리 | 로봇이 보내는 것 |
| --- | --- | --- |
| `NAVIGATE` (`eq-lin-01.dock`) | stub | `STEP_STARTED` → `STEP_FINISHED` `SUCCEEDED` |
| `DOCK` | stub | `STEP_STARTED` → `STEP_FINISHED` `SUCCEEDED` |
| `CHECK_BOLT` (`eq-lin-01-b01`) | stub. 이상 이벤트를 믿고 풀림 의심으로 본다 | `INSPECTION_RESULT`: `torqueMark: NOT_VISIBLE`, `robotVerdict: LOOSE_SUSPECTED`, `evidence: []` → `STEP_FINISHED` `SUCCEEDED` |

- `torqueMark`는 `NOT_VISIBLE`로 둔다. 실제로 마킹을 보지 않았는데 `MISALIGNED`라고 적으면 기록이 거짓이 된다.
- 서버는 `LOOSE_SUSPECTED`를 보고 판정 `LOOSE` → 정비 지시를 보낸다 (작업 상태 4장 2번). 시연과 10회 측정은 운영자 승인을 끄고 하므로(2.1) 판정 직후 정비 지시가 나간다. 승인을 켠 서버(설정 기본값)는 관제 화면에서 승인한 뒤에 보내고, 그동안 로봇은 지시 없이 기다린다 (작업 상태 7.5).

### 3.2 정비 지시 (`MAINTENANCE`)

| 단계 | MVP 처리 | 로봇이 보내는 것 |
| --- | --- | --- |
| `CHANGE_BIT` (`SKT8`) | stub. 같은 비트가 이미 달려 있으면 바로 성공하는 규격 동작(4.4)과 같다 | `BIT_CHANGE_RESULT` `OK` → `STEP_FINISHED` `SUCCEEDED`, `bitId: SKT8` |
| `NAVIGATE`, `DOCK` | stub | 점검 지시와 같다 |
| **`FASTEN`** (`eq-lin-01-b01`, `SKT8`) | **실제로 한다** | `FASTEN_RESULT` (실제 `revolutions`, `stopReason`, `durationMs`, `result`) → `STEP_FINISHED` |
| `CHECK_BOLT` (`eq-lin-01-b01`) | stub. 이 지시의 `FASTEN_RESULT`가 `OK`일 때만 실행된다 | `INSPECTION_RESULT`: `torqueMark: NOT_VISIBLE`, `robotVerdict: OK`, `evidence: []` → `STEP_FINISHED` `SUCCEEDED` |

- `FASTEN`이 NG면 로봇은 규격대로 재시도한 뒤 `STEP_FINISHED` `FAILED`(`FASTEN_FAILED`) → `ORDER_FINISHED` `FAILED`로 끝낸다. `CHECK_BOLT` stub까지 가지 않는다. 서버는 작업을 `HALTED`로 둔다 (작업 상태 3장).
- **MVP의 체결 성공 판단은 `FASTEN_RESULT` 하나다.** 정비 뒤 `CHECK_BOLT`의 `OK`는 그 결과를 옮긴 것일 뿐이다.
- `FASTEN`을 시작하는 조건(설비 정지 확인, `NG_EQUIPMENT_RUNNING`)은 [5장](#5-결정-필요) D-M1에서 정한다. 이 문서는 정하지 않는다.

### 3.3 복귀 지시 (`RETURN`)

| 단계 | MVP 처리 | 로봇이 보내는 것 |
| --- | --- | --- |
| `UNDOCK` | stub | `STEP_STARTED` → `STEP_FINISHED` `SUCCEEDED` |
| `NAVIGATE` (`home`) | stub | `STEP_STARTED` → `STEP_FINISHED` `SUCCEEDED` |

- 복귀 지시가 끝나면 서버가 작업을 `COMPLETED`로 닫는다. 화면의 "결과 기록"은 이 작업의 단계·시도·체결 결과다 ([API 명세](api.md)).

### 3.4 정상 흐름 요약

```mermaid
sequenceDiagram
    participant S as 서버
    participant R as 로봇 (mm-01)
    Note over S: 이상 이벤트 → 작업 생성
    S->>R: INSPECTION (NAVIGATE·DOCK stub, CHECK_BOLT stub)
    R->>S: INSPECTION_RESULT b01 NOT_VISIBLE / LOOSE_SUSPECTED
    R->>S: ORDER_FINISHED COMPLETED
    Note over S: 판정 LOOSE → 정비 (시연은 승인 끔)
    S->>R: MAINTENANCE (CHANGE_BIT·NAVIGATE·DOCK stub, FASTEN 실제, CHECK_BOLT stub)
    R->>S: FASTEN_RESULT b01 OK (실측)
    R->>S: INSPECTION_RESULT b01 NOT_VISIBLE / OK
    R->>S: ORDER_FINISHED COMPLETED
    S->>R: RETURN (UNDOCK·NAVIGATE stub)
    R->>S: ORDER_FINISHED COMPLETED
    Note over S: 작업 COMPLETED
```

## 4. stub 공통 규칙

1. **stub 단계는 어떤 장치도 움직이지 않는다.** 차체, 팔, 주축 모두 그대로 둔다. 실제로 움직이는 것은 `FASTEN`뿐이다.
2. **stub이라고 표시한다.** stub 단계의 `STEP_FINISHED.detail`은 `"STUB"`으로 시작한다 (예: `"STUB: 이동 생략"`). 서버는 `detail`을 단계 시도 기록에 남기므로 관제 화면과 기록에서 실제 동작과 구분된다. stub `INSPECTION_RESULT`는 `torqueMark: NOT_VISIBLE`, `evidence: []`로 구분한다.
3. **메시지 규칙은 실제 단계와 똑같이 지킨다.** `STEP_STARTED`·`STEP_FINISHED`를 모두 보내고, `eventId`는 이벤트마다 새 UUID, `retries: 0`, `startedAt`·`finishedAt`은 실제 시각이다. `ORDER_FINISHED.eventCount`에 stub 이벤트도 센다. 빠뜨리면 서버가 남은 이벤트를 10초 기다리거나 판정 불가로 끝낸다 (통신 규격 4.3, 작업 상태 4장 1번).
4. **stub은 실패하지 않는다.** stub 단계는 늘 `SUCCEEDED`다. 실패 시험이 필요하면 `FASTEN`의 실제 실패나 즉시 명령(`pause`·`cancel`)으로 한다.
5. **지시 수락·거절, 즉시 명령, `state` 보고는 stub이 아니다.** `BUSY`·`MODE`·`UNKNOWN_BIT` 거절, `pause`·`resume`·`cancel` 처리, 1Hz `state`는 규격대로 한다. 서버 쪽 정지·재개 흐름을 시연에서 그대로 쓰기 때문이다.
6. **어느 단계가 stub인지는 로봇 설정 한 곳에 둔다** (예: 단계별 `stub: true`). 범위를 넓힐 때 설정만 바꿔 실제 단계로 돌린다. 설정 파일 위치와 이름은 RS(-167)가 정한다.

## 5. 결정 필요

| # | 내용 | 정하는 곳 | 상태 |
| --- | --- | --- | --- |
| D-M1 | `FASTEN` 시작 조건. 규격은 설비가 `DISABLED`가 아니면 시작하지 않는다(`NG_EQUIPMENT_RUNNING`). 그런데 설비 정지·재가동 서버 단계(작업 상태 7장)는 구현 전이라, 로봇이 이 확인을 그대로 하면 MVP에서 체결이 시작되지 않는다. 운용(시연 때 사람이 설비 전원을 끔)으로 풀지, 다른 방법을 둘지 정해야 한다. 참고: [설비 통신 규격](equipment-protocol.md) 4.2의 "정비해도 되는 조건"은 `mode`가 `DISABLED`, 또는 `IDLE`이면서 `parked = true`다. **안전 항목이라 AI가 정하지 않는다** | RS, HW, PM | **서버 쪽은 정함** (2026-11-04 권태혁, 11-06 박윤진 확정): 설비를 멈추지 않고 돌아가는 채로 체결하고, 서버는 설비에 명령하지 않는다 (작업 상태 7장). **로봇 쪽은 남음**: 로봇이 `NG_EQUIPMENT_RUNNING` 확인을 규격대로 하면 설비가 도는 동안 체결이 시작되지 않는다. 시연하면서 확인한다 (2026-11-13 PM. 안전 항목) |

## 6. 구현과 다른 것 (후속 작업)

이 문서와 통신 규격 v0.10에 맞추려면 아래를 바꿔야 한다. 이 MR에서는 문서만 바꿨고, 코드는 각 파트가 따로 바꾼다.

| 파트 | 지금 | 바꿀 것 |
| --- | --- | --- |
| BE | `backend/src/main/resources/application.yml` `a201.bolts`가 3줄(`HEX3`·`SKT7`·`PH2`) | **끝남.** `eq-lin-01` / `eq-lin-01-b01` / `SKT8` 한 줄. 통합 테스트(`RobotMqttTestBase` 등)가 이 설정의 3줄에 기대고 있어, 테스트용 볼트 표를 따로 두었다(`src/test/resources/config/application.yml`) |
| RS | 시뮬레이터 `sim_mission.yaml`의 `known_bits`·`initial_bit`, `mission_core.py`의 `DEFAULT_BITS`, `tools/mock_server/checks.py`가 `HEX3` 기준 | `SKT8`을 알도록. 안 바꾸면 정비 지시를 `UNKNOWN_BIT`로 거절한다 |
| RS | 실기 에이전트(-167) | 3장·4장의 stub 규칙 구현 |
| HW | `Docs/hardware_docs/docs/hardware-architecture.md`가 설비 볼트를 M4로 정한 근거를 적어 둠, `Docs/END_EFFECTOR_PLAN.md`의 시연 대상이 "M5 육각 볼트 + 열 인서트" | M5 너트·8mm로 맞춤 (2026-11-03 합의 반영) |
| BE | [API 명세](api.md) 예시의 `HEX3`·`b02` | **끝남 (API v1.6).** 예시라 동작에는 영향이 없다. BE 설정을 바꿀 때 같이 맞춘다 |

## 7. 변경 이력

| 버전 | 날짜 | 내용 | 작성 |
| --- | --- | --- | --- |
| v0.1 | 2026-11-03 | 초안: MVP 범위(이상 감지 → 너트 체결 1종 → 결과 기록), 고정값(M5 너트·`SKT8`), 단계별 stub 규칙, D-M1, 후속 작업 | 권태혁 |
| v0.2 | 2026-11-04 | 6장 BE 두 줄 끝남 표시(#94: 서버 볼트 표 한 줄, 테스트 표 분리, API 예시) | 박윤진 |
| v0.3 | 2026-11-10 | 3.1·3.4: 운영자 승인을 켠 서버는 승인 뒤에 정비 지시를 보냄. 로봇 쪽 규칙은 그대로 | 박윤진 |
| v0.4 | 2026-11-13 | PM 답 반영: 2.1 시연 운영 조건(dev 환경, 승인 끔, 관제 버튼은 중단·재개·종료, 기준선 자동 판정, 로봇 끊김, 끝 보고 지연, 카메라, -166 일정), 3.1·3.4를 승인 끈 흐름으로. D-M1 상태를 작업 상태 v0.10과 맞춤(서버 쪽 정함, 로봇 쪽 남음). 로봇 쪽 규칙은 그대로 | 권태혁 |
