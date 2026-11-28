# 백엔드 ERD

> **상태: 초안 v0.24** (2026-11-13, 박윤진) · 관련 에픽: 작업 관리 서버, 설비 데이터·관제 연동
>
> 백엔드 DB(PostgreSQL)의 전체 테이블 구조다. 이미 적용된 것은 작업 테이블(V2 #96, V3 #138, V5 #125), 받은 로봇 이벤트(V4 #137), 운영자 조작(V6·V7 #98), 로봇 연결·정지 기록(V7 #98), 설비·진동·이상 이벤트(V9 #100·#102), 서버 밖 개입 기록(V10 #154), 작업의 설비·이상 이벤트 외래키(V11 #100), 누가 했는지(V12 #178)이고, 나머지는 각 이슈에서 Flyway 새 버전으로 추가한다.
> 1장 그림과 3.1은 V2 때 모양이다. V3(통신 규격 v0.2, 아키텍처 개정 E)에서 바뀐 작업 테이블은 [3.4](#34-통신-규격-v02-반영-적용-v3)가 기준이다.
> 다른 파트가 정할 값은 칸만 잡고 **확정 필요**로, 팀·BE가 고를 것은 **선택지**로 적었다.
> 상태 전이 규칙은 [작업 상태 전이도](task-state.md), API는 [API 명세](api.md), 로봇과 주고받는 값은 [로봇–서버 통신 규격](robot-server-protocol.md)을 따른다.

## 목차

1. [전체 ERD](#1-전체-erd)
2. [테이블 목록](#2-테이블-목록)
3. [작업](#3-작업)
4. [설비·이상](#4-설비이상)
5. [로봇·사용자·조작](#5-로봇사용자조작)
6. [기록에서 계산하는 것](#6-기록에서-계산하는-것)
7. [DB에 두지 않는 것](#7-db에-두지-않는-것)
8. [공통 규칙](#8-공통-규칙)
9. [추가 순서](#9-추가-순서)
10. [결정 필요](#10-결정-필요)
11. [선택지](#11-선택지)
12. [변경 이력](#12-변경-이력)

---

## 1. 전체 ERD

테이블 12개의 칼럼과 관계를 한 장에 그렸다. 칼럼 설명과 제약은 3~5장 표에 있다.

```mermaid
erDiagram
    equipment ||--o{ equipment_target : "작업 대상 부위"
    equipment ||--o{ vibration_sample : "진동 측정"
    equipment ||--o{ anomaly_event : "이상 발생"
    equipment ||--o{ task : "작업 대상"
    anomaly_event |o--o| task : "원인 이벤트 (FR-05)"
    robot ||--o{ task : "수행"
    robot ||--o{ robot_event : "연결·정지"
    task |o--o{ robot_event : "진행 중이던 작업"
    task ||--|{ task_step : "단계"
    task_step ||--o{ task_step_attempt : "시도"
    task ||--o{ operator_action : "운영자 조작"
    task ||--o{ task_intervention : "서버 밖 개입 (NFR-01)"
    app_user |o--o{ operator_action : "요청자"
    app_user |o--o{ task : "결과 확인·점검 처리"
    task {
        bigint id PK
        varchar robot_id FK "robot 생기면 FK (-95)"
        varchar equipment_id FK
        bigint anomaly_event_id FK "원인 이벤트(UK), 직접 만들면 비어 있음"
        varchar status "PENDING ~ ESCALATED"
        varchar anomaly_type "INSPECT 결과"
        varchar target_id "INSPECT 결과"
        varchar action "규칙표로 정한 작업"
        varchar halt_reason "HALTED 일 때만"
        timestamptz created_at
        timestamptz started_at
        timestamptz finished_at
        bigint version "낙관적 잠금"
        boolean review_passed "결과 확인 (FR-19), COMPLETED 만"
        varchar review_note
        bigint reviewed_by FK "확인한 운영자 (V12)"
        timestamptz reviewed_at
        timestamptz inspection_resolved_at "점검 처리 (FR-04), ESCALATED 만"
        bigint inspection_resolved_by FK "처리한 운영자 (V12)"
        varchar inspection_note
        boolean approval_required "운영자 승인을 거치는 작업 (V13)"
        varchar server_stage "진행 중인 서버 단계 (V13)"
        timestamptz server_stage_started_at
        boolean approval_approved "정비 승인·거절 (V13)"
        varchar approval_note
        bigint approval_decided_by FK "승인·거절한 운영자"
        timestamptz approval_decided_at
    }
    task_step {
        bigint id PK
        bigint task_id FK
        int seq "1부터, task 안에서 unique"
        varchar step "NAVIGATE ~ VERIFY"
        varchar tool "TOOL_SWAP, TOOL_CHECK, EXECUTE"
        varchar status
        int attempt "지시한 횟수"
    }
    task_step_attempt {
        bigint id PK
        bigint task_step_id FK
        int attempt "step 안에서 unique"
        varchar outcome "로봇 보고 전에는 비어 있음"
        int retries "로봇 자동 재시도"
        varchar failure_code
        varchar detail
        varchar halt_reason "결과 보고 없이 멈춘 이유"
        timestamptz dispatched_at "서버가 지시한 시각"
        timestamptz started_at "로봇 보고"
        timestamptz finished_at "로봇 보고"
        timestamptz received_at "서버가 결과를 받은 시각"
        timestamptz halted_at "결과 보고 없이 멈춘 시각"
    }
    equipment {
        varchar id PK "eq-01 형식 (EquipmentIds)"
        varchar name
        varchar location "설치 위치 설명"
        boolean active
        double stop_x "D-3: 서버가 정차 좌표를 관리할 때만"
        double stop_y "D-3"
        double stop_yaw "D-3"
        timestamptz created_at
    }
    equipment_target {
        varchar equipment_id PK, FK
        varchar target_id PK "bolt-1, sw-1"
        varchar target_type "BOLT, NUT, SWITCH"
        varchar description
    }
    vibration_sample {
        varchar equipment_id PK, FK
        timestamptz measured_at PK "분석 구간 끝 시각"
        varchar sensor_id PK "S_A, S_B (이름 확정 필요)"
        varchar source "실측·모의·시뮬레이션 (NFR-04)"
        varchar level "주의·경고·정상 (값 확정 필요)"
        jsonb features "그래프·판정용 값만 (확정 필요)"
        timestamptz received_at
    }
    anomaly_event {
        bigint id PK
        varchar equipment_id FK
        varchar external_id UK "AI 쪽 이벤트 ID, 있으면"
        varchar level "주의·경고 (값 확정 필요)"
        varchar source "실측·모의·시뮬레이션 (NFR-04)"
        jsonb detail "판정 근거 (확정 필요)"
        varchar disposition "TASK_CREATED ~ SUPPRESSED"
        timestamptz detected_at
        timestamptz received_at
        timestamptz cleared_at "이상 구간이 끝난 시각 (확정 필요)"
    }
    robot {
        varchar id PK "amr-01"
        varchar name
        timestamptz created_at
    }
    robot_event {
        bigint id PK
        varchar robot_id FK
        bigint task_id FK "그때 진행 중이던 작업"
        varchar type "CONNECTED ~ FAULT"
        varchar detail
        timestamptz occurred_at
        timestamptz received_at
    }
    app_user {
        bigint id PK
        varchar gitlab_username UK
        bigint gitlab_user_id UK "첫 로그인 때 채움"
        varchar display_name
        varchar role "OPERATOR 또는 ADMIN"
        boolean enabled
        timestamptz created_at
    }
    operator_action {
        bigint id PK
        bigint task_id FK
        varchar action "STOP, RESUME, ABORT"
        varchar source "OPERATOR, SERVER"
        varchar result "PENDING ~ NOT_SENT"
        varchar order_id FK "새 지시로 재개한 지시"
        varchar reject_reason "로봇 거부 이유"
        timestamptz requested_at
        timestamptz responded_at
    }
    task_intervention {
        bigint id PK
        bigint task_id FK
        varchar phase "BEFORE, STEP, AFTER"
        int step_seq "STEP 일 때 task_step.seq"
        varchar type "ROBOT_MOVED ~ OTHER"
        varchar note
        timestamptz recorded_at "기록한 시각"
    }
```

## 2. 테이블 목록

상태: **적용** = 이미 마이그레이션에 있음 · **BE 제안** = 백엔드가 정할 수 있어 칼럼까지 제안함 · **확정 필요** = 다른 파트가 형식을 정해야 칼럼이 확정됨

| 테이블 | 내용 | 근거 | 추가할 이슈 | 상태 |
| --- | --- | --- | --- | --- |
| `task` | 작업 1건. 사람 결과 확인·점검 요청 처리도 이 테이블 칼럼으로 둔다 | FR-04, FR-05, FR-07, FR-08, FR-19 | -96, -138, -125 (3.2) | 적용 (V2, V3, V5) |
| `task_step` | 작업의 단계. 어느 지시에 들어가는지와 로봇에 보낼 params | FR-06, FR-07 | -96, -138 | 적용 (V2, V3) |
| `task_step_attempt` | 로봇이 단계를 실행한 시도와 결과·시각 | FR-07, FR-20, NFR-01, NFR-02 | -96, -138 | 적용 (V2, V3) |
| `task_order` | 로봇에 보낸 지시 | FR-07, NFR-01 | -138 | 적용 (V3) |
| `task_bolt` | 작업에서 확인·체결한 볼트 | FR-03, FR-06, FR-16, FR-20 | -138 | 적용 (V3) |
| `task_status_change` | 작업 상태가 바뀐 기록 (타임라인) | FR-20, NFR-01 | -138 | 적용 (V3) |
| `received_robot_event` | 받은 로봇 이벤트. 중복 거르기와 지시별 이벤트 수 | NFR-01 | -137 | 적용 (V4) |
| `operator_action` | 중단·재개·종료 요청, 서버가 보낸 `pause`와 로봇 응답 | FR-23, NFR-01 ② | -98 | 적용 (V6, V7) |
| `task_intervention` | 서버가 모르는 사람 개입을 작업이 끝난 뒤 남긴 기록 | NFR-01 ② | -154 | 적용 (V10) |
| `robot` | 로봇 등록 | FR-21 | -95 | BE 제안 |
| `robot_event` | 로봇 연결·끊김·정지·고장 기록 | FR-26, FR-27, NFR-02 | -98 | 적용 (V7) |
| `app_user` | 운영자·관리자 계정 | FR-23 | -95 | BE 제안 |
| `equipment` | 설비 등록 | FR-01, FR-21 | -100 | BE 제안 (정차 좌표는 D-3) |
| `equipment_target` | 설비의 작업 대상 부위 (볼트·너트·스위치) | FR-06, FR-16 | -100 | BE 제안 (값은 HW·AI) |
| `vibration_sample` | 설비·센서별 진동 요약값 | FR-01, NFR-04, NFR-06 | -100 | 확정 필요 (-61, -90) |
| `anomaly_event` | AI 이상 이벤트 | FR-02, FR-05 | -102 | 확정 필요 (-89) |

v0.1에서 뺀 테이블과 이유

| 테이블 | 어디로 | 이유 |
| --- | --- | --- |
| `task_status_change` | 없앴다가 V3에서 다시 둠 (3.4) | v0.2에서는 작업·시도의 시각으로 상태 흐름을 계산할 수 있었다. 지시 단위로 진행하면서 다른 기록에 시각이 남지 않는 전이(같은 지시를 이어 가는 재개 등)가 생겨 다시 남긴다 |
| `task_review` | `task` 칼럼 (3.2) | 작업과 1:1이다 |
| `inspection_request` | `task` 칼럼 (3.2) | ESCALATED 작업과 1:1이다. "열린 점검 요청" = ESCALATED이고 처리 시각이 비어 있는 작업 |
| `trial_run` | 두지 않음 (11장 C-4 가 안, 2026-11-04) | 이름·메모·기간뿐이라 테이블까지 둘 이유가 약하다 |

## 3. 작업

### 3.1 `task` · `task_step` · `task_step_attempt` (적용, V2. V3에서 바뀐 것은 3.4)

칼럼과 제약은 `backend/src/main/resources/db/migration/V2__create_task_tables.sql`이 기준이다. 요점만 적는다.

- 작업을 만들 때 단계는 `NAVIGATE`·`INSPECT` 2개만 두고, 이상이 확인되면 규칙표로 나머지를 붙인다 ([task-state.md](task-state.md) 3장). EXECUTE 단계에는 작업에 쓴 도구를 남긴다 (FR-20).
- 단계를 지시할 때마다 `task_step_attempt`에 1행이 생긴다. 재개해도 앞선 시도의 결과·실패 코드·멈춘 이유·시각이 남는다.
- 시각: 서버 기준(`dispatched_at`, `received_at`, `halted_at`)과 로봇 보고(`started_at`, `finished_at`)를 함께 둔다.
- 중복 방지
  - 같은 설비에 끝나지 않은 작업은 1건 (`task_unfinished_equipment_uk`)
  - 로봇 1대가 맡는 작업은 1건 (`task_in_progress_robot_uk`)
  - 이상 이벤트 1건에 작업 1건 (`task_anomaly_event_uk`)
- 값 목록 칼럼은 모두 CHECK 제약이 있고, Java enum과 같은지 `TaskSchemaTests`가 확인한다.
- 외래키 (V11, 2026-11-09): `equipment_id` → `equipment.id` (`task_equipment_fk`), `anomaly_event_id` → `anomaly_event.id` (`task_anomaly_event_fk`). 등록되지 않은 설비면 작업 직접 생성(API 4.1)이 DB 전에 404로 거절한다. dev DB에 어긋난 행이 없음을 확인하고 걸었다.
- 나중에 걸 외래키: `robot_id` → `robot.id` (-95).
- **`target_id`에는 외래키를 걸지 않는다.** INSPECT 결과의 부위 이름은 AI가 보내는 값이라, 목록에 없으면 DB 오류로 작업이 RUNNING에 멈춘다. 서비스에서 `equipment_target`과 대조한다. 목록에 없는 부위면 정의되지 않은 이상과 같게 ESCALATED로 보내는 것이 BE 안이다.
- 그대로 두는 중복: `task.action`(이상 유형에서 계산 가능, 그때의 규칙표 결과를 남긴 것), `task_step.attempt`(시도 수 카운터), `task.version`(행 잠금과 함께 쓰는 낙관적 잠금).

### 3.2 `task`의 결과 확인·점검 처리 칼럼 (적용 V5·V12, -125·-178)

1:1 테이블 대신 칼럼 묶음으로 둔다. 코드에서는 `@Embedded` 값 객체(`TaskReview`, `InspectionResolution`)로 나눠 상태 머신 코드와 섞지 않는다.

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `review_passed` | BOOLEAN | `task_review_check`: 값이 있으면 `status = 'COMPLETED'` | FR-19 사람 판정 결과. 비어 있으면 확인 전 |
| `review_note` | VARCHAR(500) | | 비어 있을 수 있음 |
| `reviewed_by` | BIGINT | FK → app_user, `task_reviewed_by_check`: `reviewed_at`이 있을 때만 | 확인한 운영자 (V12, -178). V12 전에 남긴 확인은 비어 있다 |
| `reviewed_at` | TIMESTAMPTZ | `task_review_check`: `review_passed`와 함께 채운다 | |
| `inspection_resolved_at` | TIMESTAMPTZ | `task_inspection_resolution_check`: 값이 있으면 `status = 'ESCALATED'` | FR-04 점검 요청을 처리한 시각. 비어 있으면 열린 요청 |
| `inspection_resolved_by` | BIGINT | FK → app_user, `task_inspection_resolved_by_check`: `inspection_resolved_at`이 있을 때만 | 처리한 운영자 (V12, -178). `reviewed_by`와 같다 |
| `inspection_note` | VARCHAR(500) | `task_inspection_resolution_check`: 처리 전에는 비어 있다 | 처리 내용. 비어 있을 수 있음 |

- 열린 점검 요청 = `status = 'ESCALATED' AND inspection_resolved_at IS NULL`. 작업 수가 적어 인덱스를 따로 두지 않는다.
- 두 상태 모두 종료 상태라 기록한 뒤 상태가 바뀌지 않는다. 한 번만 남기는 것은 서비스가 작업 행을 잠그고 확인한다.

**운영자 승인 칼럼 (적용 V13, -183):** 승인 서버 단계([task-state.md](task-state.md) 7.5)다. 코드에서 `approval_*`는 `@Embedded` 값 객체(`TaskApproval`)다.

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `approval_required` | BOOLEAN | NOT NULL, 기본 `false` | 판정이 풀림이면 정비 지시 전에 운영자 승인을 거치는 작업. 작업을 만들 때 설정(`a201.approval.required`)에서 옮기고 바꾸지 않는다. V13 전에 만든 작업은 `false` |
| `server_stage` | VARCHAR(20) | `task_server_stage_check`: `APPROVAL`. `task_server_stage_status_check`: 값이 있으면 `status`가 RUNNING·HALTED | 진행 중인 서버 단계. 없으면 비어 있다. 기준선 확인(-153)을 구현하면 `BASELINE_CHECK`를 더한다 |
| `server_stage_started_at` | TIMESTAMPTZ | `task_server_stage_started_check`: `server_stage`와 함께 채우고 함께 비운다 | 그 단계에 들어간 시각 |
| `approval_approved` | BOOLEAN | `task_approval_check`: 값이 있으면 `approval_decided_at`이 있고, `approval_required`이고, `server_stage`가 비어 있다 | 승인이면 `true`, 거절이면 `false`. 비어 있으면 승인·거절 전이거나 승인을 거치지 않는 작업 |
| `approval_note` | VARCHAR(500) | `task_approval_check`: 승인·거절 전에는 비어 있다 | 메모. 비어 있을 수 있음 |
| `approval_decided_by` | BIGINT | FK → app_user. `task_approval_check`: 승인·거절 전에는 비어 있다 | 승인·거절한 운영자 |
| `approval_decided_at` | TIMESTAMPTZ | `task_approval_check`: `approval_approved`와 함께 채운다 | 승인·거절한 시각 |

- 승인 대기 = `server_stage = 'APPROVAL'`. 진행 중인 작업은 로봇당 1건이라 인덱스를 두지 않는다.
- 승인·거절은 운영자 조작(`operator_action`, 5.4)에 넣지 않는다. 로봇에 보내는 즉시 명령이 아니고 결과(수락·거절·응답 없음)가 없어서다.

### 3.3 `task_step_attempt`에 더할 칼럼 (두지 않음, V3)

| 칼럼 | 타입 | 설명 |
| --- | --- | --- |
| `confidence` | REAL | INSPECT 결과의 확신도 (통신 규격 v0.1 5.5 `data.confidence`). **두지 않는다** |

통신 규격 v0.2의 `INSPECTION_RESULT`에는 확신도가 없어, 3.4(V3)부터 서버가 받을 값이 없다. AI 평가(-86)에 확신도가 필요하면 통신 규격에 필드를 더하는 것부터 한다 (E-13).

### 3.4 통신 규격 v0.2 반영 (적용, V3)

칼럼과 제약은 `backend/src/main/resources/db/migration/V3__protocol_v02_task_tables.sql`이 기준이다. 통신 규격 v0.2와 [task-state.md](task-state.md) 2·3장에 맞췄다. 2026-10-29 BE 결정: 작업 1건에 지시 여러 개.

- V2의 작업 기록은 개정 E 전의 시험 데이터뿐이고(배포된 DB 없음) 새 단계로 이어 갈 수 없어 V3가 지운다 (사용자 결정).

**`task`**

| 칼럼 | 바꿈 | 설명 |
| --- | --- | --- |
| `anomaly_type`, `target_id`, `action` | 뺐다 | 이상 유형 → 작업 → 도구 규칙표가 없어졌다. 볼트별 결과는 `task_bolt` |
| `inspection_verdict` | 더했다. VARCHAR(20), CHECK (`LOOSE`, `NO_ISSUE`, `UNDETERMINED`) | 서버 판정(판단2). 판정 전에는 비어 있다. 복귀 뒤 종료 상태를 이 값으로 정한다 |
| `halt_reason` | CHECK 값 교체 | 통신 규격 5.8 |

**`task_step`**

| 칼럼 | 바꿈 | 설명 |
| --- | --- | --- |
| `step` | CHECK 값 교체 | `NAVIGATE`, `DOCK`, `CHECK_BOLT`, `CHANGE_BIT`, `FASTEN`, `UNDOCK` |
| `order_type` | 더했다. VARCHAR(20), NOT NULL, CHECK (`INSPECTION`, `MAINTENANCE`, `RETURN`) | 어느 지시에 들어가는 단계인지 |
| `params` | 더했다. JSONB, NOT NULL | 로봇에 보낼 `params` 그대로 (`bitId`, `boltIds`, `target` 등, 키는 camelCase) |
| `tool` | 뺐다 | 비트는 `params`와 시도의 `bit_id`에 있다 |
| `attempt` | 뜻이 바뀜 | 로봇이 이 단계를 시작한 횟수 |

**`task_step_attempt`**

| 칼럼 | 바꿈 | 설명 |
| --- | --- | --- |
| `task_order_id` | 더했다. BIGINT, NOT NULL, FK → `task_order` | 이 시도가 들어 있던 지시 |
| `bit_id` | 더했다. VARCHAR(20) | 로봇이 보고한 사용 비트 (`STEP_FINISHED`의 `bitId`, FR-20) |
| `dispatched_at` | 뺐다 | 보낸 시각은 `task_order.sent_at` |
| `outcome`, `failure_code`, `halt_reason` | CHECK 값 교체 | `outcome`은 `SUCCEEDED`, `FAILED`. 코드는 통신 규격 5.8 |

- 시도는 로봇이 단계를 시작했을 때(`STEP_STARTED`) 생긴다. 시작하지 않은 단계에는 시도가 없다. 시작 보고를 놓치고 결과가 먼저 오면 그때 연다.
- 인덱스: `(task_order_id)`. PostgreSQL은 외래키 칼럼에 인덱스를 만들지 않는다.
- `task_step.status`는 그 단계를 마지막으로 보낸 지시의 진행이다. 지시를 보내면 PENDING으로 되돌리고, 지난 지시의 늦은 보고는 시도에만 남는다 ([task-state.md](task-state.md) 6장).

**`task_order`**: 로봇에 보낸 지시 1건

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | BIGINT | PK, identity | |
| `task_id` | BIGINT | NOT NULL, FK → task | |
| `order_id` | VARCHAR(30) | NOT NULL, UNIQUE | `ord-{작업 ID}-{순번}` |
| `order_type` | VARCHAR(20) | NOT NULL, CHECK (`INSPECTION`, `MAINTENANCE`, `RETURN`) | |
| `first_step_seq`, `last_step_seq` | INT | NOT NULL | 이 지시에 담은 `task_step.seq` 범위 |
| `status` | VARCHAR(20) | NOT NULL, CHECK (`SENT`, `ACCEPTED`, `REJECTED`, `NO_RESPONSE`, `COMPLETED`, `FAILED`, `CANCELLED`, `LOST`) | `LOST`는 V7(-98 2차): 수락한 지시가 로봇 `state`에 없어 재개·종료할 때 끝낸 지시. 늦은 보고로 고치지 않는다 |
| `reject_reason` | VARCHAR(30) | | 통신 규격 4.2 `rejectedOrder.reason`. 값은 RS가 정하므로 CHECK를 두지 않는다 |
| `failure_code` | VARCHAR(30) | CHECK (통신 규격 5.8) | `ORDER_FINISHED`의 실패 코드 |
| `sent_at` | TIMESTAMPTZ | NOT NULL | |
| `accepted_at`, `finished_at` | TIMESTAMPTZ | | |
| `finish_seen_at` | TIMESTAMPTZ | | V14(-192): 로봇 `state`에 이 지시가 끝났다고(`COMPLETED`·`FAILED`·`CANCELLED`) 처음 보인 서버 시각. 끝 보고(`ORDER_FINISHED`)를 기다리는 10초를 여기서부터 센다 (통신 규격 6.4). 끝 보고가 먼저 왔으면 비어 있다 |
| `result_overdue_at` | TIMESTAMPTZ | CHECK (값이 있으면 `finish_seen_at`도 있음) | V14(-192): 끝 보고가 늦다고 작업에 표시한 시각 (API 4.2 `order_result_overdue`). 끝 보고가 뒤에 와도 지우지 않는다. 표시가 켜져 있는지는 이 값, 지시가 살아 있는지(`SENT`·`ACCEPTED`), 작업 상태(RUNNING·HALTED)로 계산한다 |

- 인덱스: `(task_id, sent_at)`
- 작업당 살아 있는 지시(`SENT`, `ACCEPTED`)가 1건이 되도록 도메인이 보낸다. DB 제약은 두지 않는다. 응답 없음(`NO_RESPONSE`)으로 정리한 지시가 새 지시 뒤에 늦게 수락되면 실제로 둘이 되고, 그것을 그대로 남겨야 맞출 수 있기 때문이다 (통신 규격 6.1, 6.4).
- 일시정지는 지시 상태로 두지 않는다. `pause`가 응답 없음으로 끝났거나 로봇이 다시 켜졌을 수 있어서, 로봇이 멈춰 있는지는 이 표가 아니라 로봇 `state`로 판단한다 (통신 규격 6.4).

**`task_bolt`**: 작업에서 확인·체결한 볼트

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | BIGINT | PK, identity | |
| `task_id` | BIGINT | NOT NULL, FK → task | |
| `bolt_id` | VARCHAR(50) | NOT NULL, UNIQUE (`task_id`, `bolt_id`) | 외래키를 걸지 않는다 |
| `registered` | BOOLEAN | NOT NULL | 체결 볼트 표에 있는 볼트인지. 로봇이 표에 없는 볼트를 보고하면 false로 남기고 판정 불가로 본다 |
| `bit_id` | VARCHAR(20) | | 체결 볼트 표에서 찾은 비트. 표에 없으면 비어 있다 |
| `torque_mark`, `robot_verdict` | VARCHAR(20) | CHECK (통신 규격 5.7) | 점검 지시의 `INSPECTION_RESULT` |
| `evidence_url` | VARCHAR(300) | | 근거 이미지 주소 |
| `inspected_at` | TIMESTAMPTZ | | |
| `fasten_result` | VARCHAR(10) | CHECK (`OK`, `NG`) | `FASTEN_RESULT` |
| `revolutions` | REAL | | 누적 회전수 |
| `stop_reason` | VARCHAR(30) | | 체결이 멈춘 이유 (부하 포화, 시간 초과) |
| `fastened_at` | TIMESTAMPTZ | | |
| `recheck_verdict` | VARCHAR(20) | CHECK (통신 규격 5.7) | 정비 뒤 `CHECK_BOLT` 결과. 정비 지시를 다시 보내면 지운다 |

- 작업을 만들 때 체결 볼트 표에서 그 설비의 볼트와 비트를 옮겨 둔다. 그 뒤 표가 바뀌어도 이 작업은 그때 값을 쓴다.
- 체결 볼트 표는 지금 설정(`application.yml`의 `a201.bolts`, 설비·볼트·비트 항목 목록)에 있다. ID를 맵 키로 두면 Spring이 `_` 같은 글자를 지우므로 값으로 적는다. 4.2의 `equipment_target`에 비트가 생기면 그쪽에서 읽는다 (통신 규격 D-13).
- 정비 뒤 다시 확인한 결과는 `recheck_verdict`에 따로 둔다. 점검 때 결과를 덮지 않는다.
- 제안(v0.6)에서 바뀐 것: 복합 PK 대신 대리 키 + unique(JPA 매핑을 단순하게), `registered` 칼럼(표에 없는 볼트 보고를 판정에 쓰려고).

**`task_status_change`**: 작업 상태가 바뀐 기록 (API 4.4 타임라인)

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | BIGINT | PK, identity | |
| `task_id` | BIGINT | NOT NULL, FK → task | |
| `changed_at` | TIMESTAMPTZ | NOT NULL | |
| `from_status` | VARCHAR(20) | CHECK (작업 상태) | 작업이 만들어질 때는 비어 있다 |
| `to_status` | VARCHAR(20) | NOT NULL, CHECK (작업 상태) | |
| `reason` | VARCHAR(30) | CHECK (통신 규격 5.8) | HALTED로 바뀐 이유. 다른 변화는 비어 있다 |

- 인덱스: `(task_id, changed_at)`
- v0.2에서 계산으로 대신했던 기록을 다시 둔다 (2장). 지시 단위로 진행하면 같은 지시를 이어 가는 재개처럼 다른 기록에 시각이 남지 않는 전이가 있다.

### 3.5 `received_robot_event` (적용, V4)

로봇이 보낸 이벤트(통신 규격 4.3)를 받은 기록이다. `backend/src/main/resources/db/migration/V4__received_robot_event.sql`이 기준이다.

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `event_id` | VARCHAR(64) | PK | 로봇이 만드는 UUID. 같은 이벤트를 두 번 반영하지 않는다 (통신 규격 6.2) |
| `robot_id` | VARCHAR(30) | NOT NULL | |
| `order_id` | VARCHAR(30) | | 관련 지시. 길이는 `task_order.order_id`와 같다. `FAULT`·`STOP_*`는 실행 중인 지시가 없으면 비어 있다 |
| `type` | VARCHAR(30) | NOT NULL, CHECK (통신 규격 4.3 이벤트 종류 9개) | |
| `received_at` | TIMESTAMPTZ | NOT NULL | 서버가 받은 시각 |
| `held_payload` | TEXT | | 그 지시의 다른 이벤트를 아직 다 받지 못해 넘기지 않은 `ORDER_FINISHED`의 원문. 넘기면 비운다 |

- 인덱스: `(order_id)`, `held_payload`가 있는 행만 `(received_at)`
- 서버가 재시작해도 중복을 거르고, 기다리던 `ORDER_FINISHED`를 이어서 넘길 수 있게 DB에 둔다.
- `ORDER_FINISHED`의 `eventCount`는 같은 `order_id`에서 받은 다른 이벤트 수와 비교한다. 모자라면 `held_payload`에 두고, 남은 이벤트가 오거나 10초가 지나면 넘긴다 (통신 규격 4.3).
- 지우지 않는다 (로봇 1대, 작업당 수십 행). 많아지면 보관 기간을 정한다.
- 연결·고장·정지 기록(`robot_event`, 5.2)과는 따로다. 이 테이블은 받은 사실만 남긴다.

### 3.6 `task_intervention` (적용, V10·V12, #154·#178)

서버가 모르는 사람 개입(로봇을 손으로 옮김, 비트를 끼워 줌 등)을 작업이 끝난 뒤 사람이 남긴 기록이다 ([API 명세](api.md) 4.9). 운영자 조작(`operator_action`, 5.4)과 함께 NFR-01 사람 개입으로 센다 (6장). `backend/src/main/resources/db/migration/V10__task_intervention.sql`이 기준이다.

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | BIGINT | PK | |
| `task_id` | BIGINT | NOT NULL, FK → `task` | |
| `phase` | VARCHAR(10) | NOT NULL, CHECK (`BEFORE`, `STEP`, `AFTER`) | 작업 시작 전, 단계 안, 작업 끝난 뒤 |
| `step_seq` | INT | `phase = 'STEP'`일 때만 있음 (CHECK) | `task_step.seq`. 외래키 없이 서버가 그 작업의 단계인지 확인한다 |
| `type` | VARCHAR(30) | NOT NULL, CHECK | `ROBOT_MOVED`, `TOOL_FITTED`, `EQUIPMENT_OPERATED`, `FASTENER_TOUCHED`, `OTHER` (API 4.9) |
| `note` | VARCHAR(500) | | 메모 |
| `recorded_at` | TIMESTAMPTZ | NOT NULL | 기록을 남긴 시각. 개입이 일어난 시각이 아니다 |
| `recorded_by` | BIGINT | FK → app_user | 기록을 남긴 운영자 (V12, -178). V12 전에 남긴 기록은 비어 있다 |

- 인덱스: `(task_id)`
- 끝난 작업에만 남기고, 잘못 남긴 기록은 행을 지운다. 판정(6장)은 저장하지 않으므로 나중에 남기거나 지운 기록도 다음 계산에 반영된다.

## 4. 설비·이상

### 4.1 `equipment` (적용, V9, -100)

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | VARCHAR(50) | PK | `eq-01` 형식. 작업 API와 같은 규칙(`EquipmentIds`: 소문자·숫자·`-`·`_`) |
| `name` | VARCHAR(100) | NOT NULL | 관제 표시 이름 |
| `location` | VARCHAR(100) | | 설치 위치 설명 |
| `active` | BOOLEAN | NOT NULL, 기본 true | 끈 설비는 이벤트·작업을 받지 않는다. -61의 설비 정지·수리 중에 알림을 막는 데도 쓸 수 있다 |
| `stop_x`, `stop_y`, `stop_yaw` | DOUBLE PRECISION | | `map` 프레임 정차 좌표 (m, rad). **D-3에서 서버가 관리하기로 할 때만 둔다** |
| `created_at` | TIMESTAMPTZ | NOT NULL | |

- 자연키(`eq-01`)를 PK로 쓴다. 통신 규격의 `equipment_id`가 이 문자열이다.
- 설비와 작업 부위(4.2)는 관리 API([API 명세](api.md) 6.3)로 등록·수정한다 (C-2 나 안). 설비 목록은 모형 설비(HW -60, -61)가 정한다.
- 시뮬레이션 쪽 프레임 이름(`station_<id>_link`, SIM -109 제안)과 맞추는 것은 SIM·RS 확인 필요 (E-8).

### 4.2 `equipment_target` (적용, V9, -100)

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `equipment_id` | VARCHAR(50) | PK, FK → equipment | |
| `target_id` | VARCHAR(50) | PK | `bolt-1`, `sw-1` 등 |
| `target_type` | VARCHAR(20) | NOT NULL, CHECK (`BOLT`, `NUT`, `SWITCH`) | |
| `description` | VARCHAR(100) | | |

- 부위 목록은 모형 설비(HW -60)가, `target_id` 이름은 이미지 detection(AI)이 정한다. 이 테이블은 그 값을 담는 자리만 잡는다.
- **개정 E 반영 제안 (설비 데이터 -100과 합의 필요):** 개정 E는 볼트만 다루고, 체결 볼트 표(볼트 → 비트)를 서버 설비 등록부의 일부로 둔다 (통신 규격 5.6, D-13). 이 테이블에 `bit_id VARCHAR(20)`을 더하고 `target_type`은 `BOLT`만 남기자는 것이 BE 안이다. 작업 쪽은 정비 지시를 만들 때 이 표에서 비트를 찾는다. 모형 설비의 체결부는 3곳이다 (하드웨어 아키텍처 4-3: 모터 브래킷 `HEX3`, 필로우 블록 A `SKT7`, 필로우 블록 B `PH2`). 곳마다 볼트가 몇 개인지는 아직 정해지지 않았다 (하드웨어 아키텍처 12장).
- 관리자가 관리 API(API 6.3 `PUT .../targets`)로 설비별 목록을 통째로 바꾼다. 목록에서 빠진 부위는 지운다. `task.target_id`가 외래키가 아니므로 지난 작업 기록은 그대로 남는다 (3.1).
- `task.target_id`에서 외래키로 묶지 않는다 (3.1). 관제 표시(API 6.2)와 서비스 대조에 쓴다.

### 4.3 `vibration_sample` (적용, V9, -100)

V9는 게이트웨이 제안(-127) 값으로 만들었다: `sensor_id`는 CHECK 없이 20자, `source`는 `REAL`·`MOCK`·`SIM`, `level`은 `NORMAL`·`WARNING`·`CRITICAL`(기준선이 없으면 NULL), 칼럼 `shaft_rps`(NOT NULL)·`direction`(`+`·`-`). `stop_*` 칼럼은 두지 않았다 (E-5 닫힘). 정상 샘플 솎기는 센서별 마지막 저장 시각을 서버 메모리에 둔다 (7장).

설비 센서별 진동 요약값 (FR-01). 출처를 실측·모의·시뮬레이션으로 나눈다 (NFR-04).

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `equipment_id` | VARCHAR(50) | PK, FK → equipment | |
| `measured_at` | TIMESTAMPTZ | PK | 분석 구간 끝 시각 |
| `sensor_id` | VARCHAR(20) | PK | -61: 설비당 2개(`S_A` 브래킷, `S_B` 필로우 블록 기준). **이름 확정 필요 (HW)** |
| `source` | VARCHAR(10) | NOT NULL, CHECK | 실측·모의·시뮬레이션. **값 이름은 데이터셋 이름 규칙과 맞춘다 (E-11)** |
| `level` | VARCHAR(10) | CHECK | 그 시점 판정 단계. 정상도 포함한다. **값 이름 확정 필요 (AI -89, -90)** |
| `features` | JSONB | NOT NULL | 그래프·판정에 쓰는 값만 담는다. 전체 스펙트럼은 담지 않는다. **키 목록 확정 필요 (HW -61, AI -90)** |
| `received_at` | TIMESTAMPTZ | NOT NULL | 서버 수신 시각 |

- **PK가 곧 조회 인덱스다.** 순서를 `(equipment_id, measured_at, sensor_id)`로 둬서 "설비의 시간 범위"(그래프, 최신값)와 "같은 측정이 다시 오면 무시"(API 6.4)를 인덱스 하나로 처리한다. 따로 두던 id와 인덱스를 뺐다.
- 센서끼리 비교한 값(S_A/S_B 비, 설비 이상 점수)과 설비 단계를 어느 행에 둘지는 AI 출력 모양에 따른다. 설비 전체 값용 센서 이름(예: `EQ`)을 하나 두거나, 행을 `(equipment_id, measured_at)` 하나로 하고 `features`를 센서별로 나누는 방법이 있다 (E-1).
- -61은 기준선을 속도·방향별로 만들고 등속 구간만 분석한다. 운전 조건(속도·방향·운전 여부)이 없으면 설비가 멈춘 동안의 값과 이상을 구분할 수 없다. 게이트웨이 제안(-127): API 6.4가 `operating`(`shaft_rps`, `direction`)을 `features` 밖에 보내므로 칼럼 `shaft_rps`·`direction`으로 둔다. 등속 구간에만 보내므로 운전 여부 칼럼은 두지 않는다 (E-12).
- 최신값은 서버 메모리에도 둔다. 관제 설비 카드와 실시간 전송(API 6.1, 10장)은 DB를 매초 읽지 않는다.
- 정비 뒤 기준선 복귀 확인(-153)은 마지막 정비 지시가 끝난 뒤의 `measured_at`만 읽는다 ([task-state.md](task-state.md) 7.3). PK 순서가 `(equipment_id, measured_at, …)`라 인덱스를 더하지 않는다.
- 저장: 같은 센서의 정상 단계 샘플은 직전에 저장한 정상 샘플에서 10초가 지난 것만 저장하고, 주의·경고 단계 샘플은 모두 저장한다. 지우지 않는다 (C-1 나 안). 단계 이름(AI -89·-90)이 정해지기 전에는 거를 기준이 없어 모두 저장한다.
- 양: 게이트웨이는 등속 구간마다(5~10초에 1번) 보낸다(API 6.4). 쉬지 않고 돌면 센서 2개로 설비당 하루 약 1만 7천~3만 5천 행이다. 아래는 초당 1회로 계산했던 값이다. 그대로 저장하면 센서 2개 × 초당 1회로 설비당 하루 약 17만 행이다. 정상 구간만이면 하루 약 1만 7천 행이고, 주의·경고 구간 길이만큼 늘어난다. 행 크기는 `features`에 넣는 값 수에 달렸다.
- 원본 파형(1,600Hz × 3축 × 센서 2개 = 초당 약 9,600개 값)은 DB에 두지 않는다. 필요하면 어디에 둘지 AI가 정한다 (E-2).

### 4.4 `anomaly_event` (적용, V9, -102)

V9는 게이트웨이 제안대로 만들었다: `external_id`는 NOT NULL·UNIQUE(UUID), `level`은 진동과 같은 값 목록, `cleared_at`은 그 설비의 진동 요약이 모두 `NORMAL`로 온 측정 시각을 서버가 채운다 (E-3). 작업은 `CRITICAL`에서만 만든다 (E-4). 결과를 정하기 전 같은 트랜잭션 안에서는 `NO_TASK`로 저장했다가 바꾼다.

AI가 판정한 이상 이벤트 (FR-02). 작업의 원인으로 연결된다 (FR-05, `task.anomaly_event_id`).

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | BIGINT | PK, identity | |
| `equipment_id` | VARCHAR(50) | NOT NULL, FK → equipment | |
| `external_id` | VARCHAR(64) | UNIQUE | AI 쪽 이벤트 ID. 있으면 중복 수신을 이것으로 거른다. **둘지 AI 확인 필요 (E-3)** |
| `level` | VARCHAR(10) | NOT NULL, CHECK | 주의·경고 2단계(-90). **값 이름 확정 필요 (AI -89)** |
| `source` | VARCHAR(10) | NOT NULL, CHECK | 실측·모의·시뮬레이션 (NFR-04). 이 이벤트로 만든 작업의 출처도 이것으로 안다 (6장) |
| `detail` | JSONB | | 판정 근거. **형식 확정 필요 (AI -89)** |
| `disposition` | VARCHAR(20) | NOT NULL, CHECK | 받았을 때 처리 결과. 같은 `external_id`가 다시 오면 이 값을 그대로 돌려준다 (API 7.1) |
| `detected_at` | TIMESTAMPTZ | NOT NULL | AI 판정 시각 |
| `received_at` | TIMESTAMPTZ | NOT NULL | 서버 수신 시각 |
| `cleared_at` | TIMESTAMPTZ | | 이상 구간이 끝난 시각 (기준선 복귀). **AI가 해제를 알려줄지, 서버가 정상 단계 샘플로 판단할지 확정 필요 (E-3)** |

`disposition` 값

| 값 | 뜻 | 정하는 곳 |
| --- | --- | --- |
| `TASK_CREATED` | 작업을 만들었다 | BE |
| `EQUIPMENT_BUSY` | 그 설비에 끝나지 않은 작업이 있어 만들지 않았다 | BE |
| `NO_TASK` | 작업을 만들지 않는 단계다 | 어느 단계에서 만들지 AI(-89)·BE(-102) (E-4) |
| `SUPPRESSED` | 같은 이상 구간에서 이미 출동했다 (오탐으로 끝났거나 점검 요청이 열려 있음) | 재출동 대기 규칙 BE(-102), 이벤트를 구간 단위로 보낼지 AI (E-3, E-4) |

- 인덱스: `(equipment_id, detected_at DESC)`
- **같은 이상의 반복 출동을 막는 규칙이 필요하다.** 끝나지 않은 작업 중복 방지는 작업이 끝나면 풀린다. 그래서 오탐(DISMISSED) 뒤에도 이상 신호가 계속 오면 로봇이 다시 출동하고, 점검 요청도 계속 쌓인다. 이벤트를 이상 구간 단위로 다루고(`cleared_at`) 같은 구간이면 `SUPPRESSED`로 받는 것이 BE 안이다.
- 이벤트에서 작업으로 가는 방향은 `task.anomaly_event_id` 하나로만 잇는다.

## 5. 로봇·사용자·조작

### 5.1 `robot` (BE 제안, -95)

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | VARCHAR(30) | PK | `amr-01`. 통신 규격 v0.2에서 `mm-01`로 바뀐다 (개정 E) |
| `name` | VARCHAR(100) | NOT NULL | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |

- 만드는 마이그레이션에서 로봇 행(`mm-01`)을 넣고 `task.robot_id` 외래키를 건다.
- 로봇은 EMQX 브로커 계정으로 접속하고, 인증은 브로커가 한다 (통신 규격 D-2 MQTT + EMQX, [API 명세](api.md) 9.3). 계정은 EMQX에 두고 이 테이블에는 두지 않는다 (E-6, 인프라 -29 확인 필요).
- 로봇의 실시간 상태(0.2초)와 마지막 수신 시각은 서버 메모리에만 둔다 (7장).

### 5.2 `robot_event` (적용, V7)

`backend/src/main/resources/db/migration/V7__robot_event_and_order_sync.sql`이 기준이다. 조회는 [API 명세](api.md) 8.3.

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | BIGINT | PK, identity | |
| `robot_id` | VARCHAR(30) | NOT NULL | FK → robot은 로봇 등록(-95) 뒤에 건다 (`task.robot_id`와 같다) |
| `task_id` | BIGINT | FK → task | 이벤트에 지시(`orderId`)가 있으면 그 지시의 작업, 없으면 서버가 받은 때 그 로봇이 맡고 있던 작업(RUNNING·HALTED). 없으면 NULL |
| `type` | VARCHAR(20) | NOT NULL, CHECK (`CONNECTED`, `DISCONNECTED`, `STOP_ENTERED`, `STOP_CLEARED`, `FAULT`) | `LINK_LOST`는 통신 단절로 작업을 멈추는 것을 구현할 때 더한다 (2026-11-13 PM이 정함, 통신 규격 6.3) |
| `detail` | VARCHAR(500) | | 받은 연결 상태, 정지 `source`, 고장 `{level} {code}: {detail}`. 500자에서 자른다 |
| `occurred_at` | TIMESTAMPTZ | NOT NULL | 로봇 `connection`·`event`의 `ts`. Last Will(`CONNECTIONBROKEN`)이거나 `ts`가 없으면 서버가 받은 시각. `LINK_LOST`를 더하면 서버가 감지한 시각 |
| `received_at` | TIMESTAMPTZ | NOT NULL | |

- 인덱스: `(robot_id, occurred_at DESC)`
- `CONNECTED`·`DISCONNECTED`는 로봇의 `connection` 토픽(`ONLINE` → `CONNECTED`, `OFFLINE`·`CONNECTIONBROKEN` → `DISCONNECTED`)으로 남기고, 받은 값을 `detail`에 둔다 (통신 규격 4.1, [API 명세](api.md) 8.3, A-17 2026-10-29 정함). 백엔드 계정에 EMQX 시스템 토픽 구독 권한이 필요 없다.
- `connection`은 retain이라 서버가 다시 붙으면 같은 값을 또 받는다. 그 로봇의 마지막 `CONNECTED`·`DISCONNECTED` 행과 같으면 남기지 않는다.
- 작업이 없을 때 들어온 정지, 이미 멈춘 작업에 들어온 정지(task-state.md 9장 3번)도 여기에는 남는다. 같은 이벤트가 다시 오면 `received_robot_event`(3.5)가 걸러 한 번만 남는다.
- 기록만 한다. 단절 감지(watchdog)와 비상정지 동작은 사람이 설계한다.
- **통신 규격 v0.2 반영 (적용, V7):**
  - 개정 E에는 하드웨어 비상정지가 없다. `ESTOP_PRESSED`·`ESTOP_RELEASED` 대신 `STOP_ENTERED`·`STOP_CLEARED`(로봇 `STOP` 모드)와 `FAULT`(장치 고장)를 둔다. R-1에서 비상정지를 다시 두면 `ESTOP_*`을 되살린다.
  - `LINK_LOST`는 로봇 끊김이 5~10초 이어져 서버가 작업을 멈출 때 남긴다 (2026-11-13 PM, 통신 규격 6.3. 구현 전).

### 5.3 `app_user` (적용 V8, -95)

PostgreSQL에서 `user`는 예약어라 `app_user`로 쓴다. 운영자는 GitLab으로 로그인하므로 비밀번호를 두지 않는다 (E-15, [API 명세](api.md) 9.1·A-20).

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | BIGINT | PK, identity | |
| `gitlab_username` | VARCHAR(255) | NOT NULL, UNIQUE | 소문자로 저장. 관리자가 등록할 때 넣고, GitLab에서 username이 바뀌면 로그인할 때 따라 바꾼다 |
| `gitlab_user_id` | BIGINT | UNIQUE | GitLab 사용자 번호. 첫 로그인 때 채우고, 그 뒤로는 이 값으로 계정을 찾는다 |
| `display_name` | VARCHAR(50) | NOT NULL | |
| `role` | VARCHAR(20) | NOT NULL, CHECK (`OPERATOR`, `ADMIN`) | `ADMIN`은 운영자 권한에 설비 관리(API 6.3)와 계정 관리(API 9.4)를 더한다 |
| `enabled` | BOOLEAN | NOT NULL, 기본 true | |
| `created_at` | TIMESTAMPTZ | NOT NULL | |

- 처음 쓸 관리자: 서버가 뜰 때 활성 `ADMIN`이 없으면 `.env`의 `INITIAL_ADMIN_GITLAB_USERNAME`으로 1명을 만든다. 마이그레이션에 계정을 넣지 않는다 (환경마다 관리자가 다르다).
- 운영자는 관리자가 계정 관리 API(API 9.4)로 GitLab username을 등록해 만든다 (E-14, E-15).
- 계정은 지우지 않고 `enabled = false`로 끈다. `operator_action.user_id`, `task.reviewed_by` 등이 가리키기 때문이다. 마지막 활성 `ADMIN`은 끌 수 없다 (서비스에서 막는다).

### 5.4 `operator_action` (적용, V6·V7·V12, #98·#178)

운영자의 중단·재개·종료 요청과 로봇의 응답. NFR-01 ② "사람이 개입하면 어떤 형태든 실패로 집계"의 근거다. 멈춘 작업인데 로봇이 움직여 서버가 보낸 `pause`(`source = SERVER`, V7)도 여기 남는다. 그것은 사람 개입이 아니다 (6장).

| 칼럼 | 타입 | 제약 | 설명 |
| --- | --- | --- | --- |
| `id` | BIGINT | PK, identity | |
| `task_id` | BIGINT | NOT NULL, FK → task | |
| `user_id` | BIGINT | FK → app_user, `operator_action_user_check`: `source = 'OPERATOR'`일 때만 | 조작한 운영자 (V12, -178). 서버가 보낸 `pause`와 V12 전에 남긴 조작은 비어 있다 |
| `action` | VARCHAR(20) | NOT NULL, CHECK (`STOP`, `RESUME`, `ABORT`) | |
| `source` | VARCHAR(20) | NOT NULL, CHECK (`OPERATOR`, `SERVER`) | V7(-98 2차). `SERVER`는 멈춘 작업인데 로봇이 움직여 서버가 보낸 `pause`(`STOP`)다 ([API 명세](api.md) 4.5). V6 때 행은 `OPERATOR` |
| `result` | VARCHAR(20) | NOT NULL, CHECK | 아래 표 |
| `order_id` | VARCHAR(30) | FK → task_order(order_id), 커밋 때 확인(DEFERRABLE) | 끝난 지시를 새 지시로 재개했을 때 그 지시. 같은 트랜잭션에서 지시보다 먼저 들어갈 수 있어 FK 검사를 커밋 때 한다. 결과가 그 지시의 수락·거절·응답 없음을 따른다. 비어 있으면 즉시 명령을 보냈거나 보내지 않은 조작이다 (V6에서 더함) |
| `reject_reason` | VARCHAR(30) | | 로봇의 거부 이유. `actionStates`의 `reason`이나 새 지시의 `rejectedOrder.reason` 그대로다. 값은 RS가 정하므로 CHECK를 두지 않는다 (v0.1의 CHECK 목록은 없앴다) |
| `requested_at` | TIMESTAMPTZ | NOT NULL | |
| `responded_at` | TIMESTAMPTZ | | 로봇 응답 시각, 응답 없음으로 정리한 시각, 또는 보내지 않아 바로 끝낸 시각 |

| `result` | 뜻 |
| --- | --- |
| `PENDING` | 로봇에 보냈고 결과를 기다린다 |
| `ACCEPTED` | 로봇이 받아들였다 (`actionStates`의 `FINISHED`, 또는 새 지시 수락) |
| `REJECTED` | 로봇이 거부했다 (`actionStates`의 `FAILED`, 또는 새 지시 거절. `reject_reason`) |
| `NO_ACK` | 5초 안에 결과가 없었다 (통신 규격 6.1). 늦게 오면 `ACCEPTED`·`REJECTED`로 고친다 |
| `NOT_SENT` | 로봇에 보낼 필요가 없었다 (예: 시작 전 작업 종료) |

- 인덱스: `(task_id, requested_at)`
- 즉시 명령 ID(통신 규격 4.5 `actionId`)는 `ia-{id}`다. 따로 칼럼을 두지 않고 `actionStates`의 ID로 조작을 찾는다.
- **대기 중인 재개는 작업당 1건** (`operator_action_pending_resume_uk`): `UNIQUE (task_id) WHERE action = 'RESUME' AND result = 'PENDING'`. 재개 버튼을 두 번 눌러도 재개 명령이 두 번 나가지 않는다. 중단(STOP)이 PENDING인 채 종료가 올 수 있어 재개에만 건다.
- 즉시 명령 `resume`으로 재개하면 로봇이 `FINISHED`로 알린 뒤에 작업을 RUNNING으로 바꾼다 ([task-state.md](task-state.md) 9장 1번). 새 지시로 재개하면 보내는 즉시 RUNNING이다 (2026-11-03 결정, task-state.md 5장).
- **통신 규격 v0.2 반영 (적용, V6):** 로봇의 ack가 없어지고 `state`의 `actionStates`로 결과를 확인한다 (통신 규격 4.5, 6.1).
  - `reject_reason`은 `actionStates`의 `reason`을 그대로 담는다. 값은 RS가 정하므로 CHECK를 두지 않고 VARCHAR(30)으로 둔다.
  - `NO_ACK`는 "5초 안에 `actionStates`에 나오지 않음"이 된다.
  - 지시가 이미 끝난 작업의 재개는 즉시 명령이 아니라 새 지시다. 그 결과는 `task_order`(3.4)에 남고, 조작 기록의 `result`는 새 지시가 수락되면 `ACCEPTED`, 거절·무응답이면 `REJECTED`·`NO_ACK`다.

## 6. 기록에서 계산하는 것

따로 저장하지 않고 다른 테이블에서 계산한다. v0.1의 `task_status_change`를 뺀 이유다.

**작업 타임라인 (API 4.4)**

| 상태 변화 | 시각 | 이유·누가 |
| --- | --- | --- |
| 생성 → PENDING | `task.created_at` | |
| PENDING → RUNNING | `task.started_at` | |
| RUNNING → HALTED (단계 실패·중단 결과) | 그 시도의 `received_at` | 그 시도의 `failure_code` |
| RUNNING → HALTED (비상정지·단절·중단 요청) | 그 시도의 `halted_at` | 그 시도의 `halt_reason` |
| HALTED → RUNNING (재개) | 다음 시도의 `dispatched_at` | `operator_action` (RESUME). 즉시 명령 `resume`이면 `ACCEPTED`가 된 뒤, 새 지시면 보낸 즉시라 결과가 아직 `PENDING`이거나 뒤에 `REJECTED`·`NO_ACK`가 될 수 있다 (5.4) |
| → ABORTED | `task.finished_at` | `operator_action` (ABORT) |
| → COMPLETED·DISMISSED·ESCALATED | `task.finished_at` | 마지막 시도 결과. 복귀 지시만 남은 멈춘 작업을 운영자가 종료한 것이면 `operator_action` (ABORT) ([작업 상태 전이도](task-state.md) 9장 9번) |

**NFR-01 측정 (-154, 2026-11-04 측정 주관 답)**

- 1회차 = 작업 1건. 측정 시작~끝 사이에 만든 작업을 고른다 (11장 C-4 가 안). 판정은 저장하지 않고 내려받을 때 계산한다 ([API 명세](api.md) 4.10~4.12).
- 사람 개입 = 운영자 조작(`operator_action.source = 'OPERATOR'`, 로봇이 받지 않은 조작 포함) + 서버 밖 개입 기록(`task_intervention`, 3.6). 서버가 보낸 `pause`(`SERVER`)와 결과 확인(FR-19)은 개입이 아니다.
- 정비 승인·거절(3.2, -183)은 운영자 조작이 아니라서 위 집계에 들지 않는다. 승인을 기다린 시간은 작업 소요 시간에 들어간다. 시연과 10회 측정은 승인을 끄고 하므로 승인을 사람 개입으로 볼지는 정하지 않는다 (2026-11-13 PM, [task-state.md](task-state.md) 7.5).
- 판정은 위에서부터 적용한다.

| 판정 | 조건 |
| --- | --- |
| 실패 | `status`가 `DISMISSED`·`ESCALATED`·`ABORTED`, `review_passed = false`, 또는 어느 단계든 자동 재시도(그 단계 시도들의 `retries` 합)가 3회 초과 |
| 판정 대기 | `COMPLETED`인데 `review_passed`가 비어 있음. 끝나지 않은 작업(PENDING·RUNNING·HALTED)도 여기다 |
| 부분성공 | `COMPLETED`, 결과 확인 통과, 재시도 단계당 3회 이하, 사람 개입 1번 이상 |
| 성공 | 위와 같고 사람 개입 0번 |

- NFR-01 성공률(10회 중 8회 이상)에는 성공만 센다. 부분성공은 "사람이 도우면 끝까지 해내는가"를 따로 보는 지표다.
- 데이터 출처(`task.anomaly_event_id` → `anomaly_event.source`)는 판정에 넣지 않고 회차 표에 칸으로 둔다. 직접 만든 작업은 출처가 없어 빈칸이다.
- 단계별 성공률·재시도 횟수·소요 시간: `task_step_attempt`. `detail`이 `"STUB"`으로 시작하는 시도는 성공률·시간에서 빼고 stub으로 센다 ([MVP 시나리오](mvp-scenario.md) 3장). 단계 종류가 아니라 시도마다 보므로 로봇이 stub을 끄면 그 시도부터 실측이 된다.

**그 밖에**

- 열린 점검 요청: `task.status = 'ESCALATED' AND inspection_resolved_at IS NULL`
- 진행 중인 단계(API 4.3 `current_step`): 마지막으로 보낸 지시(`task_order`)의 단계 중 아직 성공하지 않은 첫 `task_step`. 지시 전이면 첫 단계 ([작업 상태](task-state.md) 2장)

## 7. DB에 두지 않는 것

| 데이터 | 두는 곳 | 이유 |
| --- | --- | --- |
| 로봇 실시간 상태 (`state`, 1Hz + 변화 시)와 마지막 수신 시각 | 서버 메모리 (최신값만) | 쌓아도 쓸 데가 없다. 사건은 `robot_event`·`task_step_attempt`에 남는다 |
| 설비 최신 진동값·단계 | 서버 메모리 | 관제 카드·실시간 전송이 매초 DB를 읽지 않게 한다. 기록은 `vibration_sample` |
| 로봇 telemetry (`joints`·`base`·`bit`, 10Hz) | 중계만 | 관제 3D 표시용 (통신 규격 v0.2 3장). v0.1의 단계 진행률(`step.progress`)은 v0.2에서 없어졌다 |
| 지금 보고 있는 카메라 | 서버 메모리 | API 8.5 |
| 카메라 영상 | 저장 안 함 (중계만) | NFR-06, -29 |
| 원본 진동 파형 | DB에 두지 않음 | 4.3. 필요하면 AI가 위치를 정한다 (E-2) |
| AI 기준선·임계값 | AI 쪽 | -61. 기준선은 AI가 속도·방향별로 만든다 |
| 장치 키 (설비 데이터 쪽, 배포 파이프라인) | `.env` | API 9.2 |
| 초기 관리자 GitLab username | `.env` | 서버가 뜰 때 활성 관리자가 없을 때만 쓴다 (5.3) |
| GitLab OAuth 앱 client id·secret | `.env` | API 9.1. GitLab 토큰은 저장하지 않는다 |
| 진동 솎기용 센서별 마지막 저장 시각 | 서버 메모리 | 재시작하면 사라지고, 그 뒤 첫 정상 샘플을 저장하는 것뿐이다 (4.3) |
| 로그인 세션 | 서버 메모리 (C-3 가 안) | 배포로 서버가 재시작되면 다시 로그인한다 |
| 로봇·백엔드 브로커 계정 | EMQX (비밀번호는 `.env`) | API 9.3, E-6 |
| 수정 요청 봇의 데이터 (pgvector, Redis) | 봇 서비스 | 같은 PostgreSQL이어도 구조는 봇 쪽이 정한다 |
| 학습 데이터·모델 | Hugging Face Hub | -29 |
| 이상 → 작업 → 도구 규칙표 | 코드 (`AnomalyType`, `TaskAction`) | 3줄이고 값이 enum이라 바꾸면 어차피 코드가 바뀐다. 운영 중 바꿔야 하면 -94에서 테이블로 옮긴다 |

## 8. 공통 규칙

- **이름:** 테이블·칼럼은 소문자 snake_case, 테이블 이름은 단수 (`task`, `equipment`). 제약 이름은 `<테이블>_<칼럼 또는 뜻>_<uk|check>`.
- **PK:** BIGINT identity. 단, 통신 규격에서 문자열 ID로 오가는 설비·로봇은 그 문자열을 PK로 쓴다. 시계열(`vibration_sample`)은 조회 순서에 맞춘 복합 PK를 쓴다.
- **시각:** TIMESTAMPTZ로 저장하고, API 응답은 KST(`+09:00`)로 낸다. 로봇·AI가 보고한 시각과 서버가 받은 시각(`received_at`)을 나눠 둔다.
- **값 목록:** VARCHAR + CHECK 제약. Java enum과 같은지 테스트로 확인한다 (`TaskSchemaTests` 방식).
- **아직 형식이 없는 값:** JSONB로 받고, 형식이 정해지면 칼럼으로 옮긴다. 검색·집계에 쓰는 값(단계 등)은 JSONB에 두지 않는다.
- **1:1 정보:** 별도 테이블 대신 칼럼 묶음으로 두고 코드에서 값 객체로 나눈다.
- **중복 저장:** 다른 테이블에서 계산할 수 있으면 저장하지 않는다 (6장). 지금 상태를 빨리 읽기 위한 칼럼(`task.status`, `task.halt_reason`, `task_step.status`)만 예외다.
- **삭제:** 작업·조작·로봇 기록은 지우지 않는다. 설비는 `active = false`로, 계정은 `enabled = false`로 끈다. 작업 부위는 관리 API에서 목록을 바꿀 때 지운다 (4.2). 진동 기록도 지우지 않고, 정상 구간만 솎아서 저장한다 (C-1).
- **스키마 변경:** Flyway 새 버전 파일로만 한다. 적용된 파일은 고치지 않는다 (`backend/CLAUDE.md`).

## 9. 추가 순서

Flyway 버전 번호는 머지 순서대로 붙이므로 여기서는 정하지 않는다.

| 순서 | 이슈 | 추가 내용 | 먼저 필요한 것 |
| --- | --- | --- | --- |
| 1 | -96 | `task`, `task_step`, `task_step_attempt` | (적용, V2) |
| 1-1 | -138 | (적용, V3) 3.4: 작업 테이블 칼럼 바꾸기, `task_order`, `task_bolt`, `task_status_change` | -96 머지 |
| 1-2 | -137 | (적용, V4) 3.5 `received_robot_event` | 1-1 |
| 2 | -97 | 테이블 없음. 타임라인·목록은 계산(6장). `confidence` 칼럼은 두지 않음 (3.3) | — |
| 3 | -95 | (적용, V8) `app_user`. `robot`(+`mm-01`, 통신 규격 v0.2)과 `task.robot_id` 외래키는 아직 | 인프라(-29)의 E-6 확인 |
| 4 | -98 | (적용, V6) `operator_action`. (적용, V7) `robot_event`, `operator_action.source`, `task_order.status`에 `LOST`. `user_id`는 V12(순서 10), `robot_event.robot_id` FK는 로봇 등록 뒤 | -95는 `robot_event.robot_id` FK에만 |
| 5 | -100 | (적용, V9) `equipment`, `equipment_target`, `vibration_sample`. (적용, V11) `task.equipment_id` 외래키, 작업 직접 생성은 등록된 설비만 | E-1, E-7, E-12, D-3 |
| 6 | -102 | (적용, V9) `anomaly_event`. (적용, V11) `task.anomaly_event_id` 외래키 | E-3, E-4 |
| 7 | -125 | (적용, V5) `task`의 결과 확인·점검 처리 칼럼 (3.2). `*_by`는 V12(순서 10) | — |
| 8 | -154 | (적용, V10) 3.6 `task_intervention`. 검증 회차는 표시하지 않는다 (C-4 가 안) | -98 (`operator_action.source`) |
| 9 | -153 | `task.server_stage`(`BASELINE_CHECK`)와 그 시작 시각 ([task-state.md](task-state.md) 7.4). 설비 명령 기록 `equipment_command`는 두지 않는다 (D-M1, task-state 7.2) | D-4 (기준선 기준), 5 (`vibration_sample`) |
| 10 | -178 | (적용, V12) 누가 했는지: `task.reviewed_by`·`inspection_resolved_by`(3.2), `operator_action.user_id`(5.4), `task_intervention.recorded_by`(3.6) | -95 (`app_user`) |
| 11 | -183 | (적용, V13) 운영자 승인: `task.approval_required`·`server_stage`·`server_stage_started_at`·`approval_*` (3.2). 순서 9(-153)의 `server_stage`와 시작 시각이 이미 생겼으므로 -153은 CHECK에 `BASELINE_CHECK`만 더한다 | -95 (`app_user`) |
| 12 | -192 | (적용, V14) 끝 보고 누락 표시: `task_order.finish_seen_at`·`result_overdue_at` (3.4) | — |

## 10. 결정 필요

다른 파트·팀이 정해야 칸이 채워지는 항목이다.

| # | 내용 | 정하는 곳 | 영향 |
| --- | --- | --- | --- |
| E-1 | 진동 요약에 담을 값(그래프·판정용만), 센서 이름, 센서끼리 비교한 값·설비 단계를 어느 행에 둘지 | HW(-61), AI(-90) | `vibration_sample` |
| E-2 | 원본 진동 파형을 둘지, 어디에 둘지 (DB는 아님) | AI(-91) | 7장 |
| E-3 | 이상 이벤트 형식, 이벤트 ID 유무, 이상 구간 단위로 보낼지·해제를 알려줄지 | AI(-89) | `anomaly_event`. 2026-11-05 게이트웨이 제안대로 적용(V9): ID 있음, 해제는 서버가 정상 샘플로 판단 |
| E-4 | 어느 단계(주의·경고)에서 작업을 만들지, 같은 구간 재출동 대기 규칙 | AI(-89), BE(-102) | `disposition`. 2026-11-05 구현: `CRITICAL`에서만, 끝나지 않은 구간에서 이미 출동했으면 `SUPPRESSED` |
| E-5 | 정차 좌표를 서버가 관리할지 (통신 규격 D-3) | RS(-66) | `equipment.stop_*`. 통신 규격 v0.2에서 닫힘: 로봇 지도에 둔다. 칼럼을 두지 않는다 |
| E-7 | 설비 목록과 작업 부위, 부위 이름 | HW(-60, -61), AI | `equipment`, `equipment_target` |
| E-8 | 설비 ID와 시뮬레이션 프레임 이름(`station_<id>_link`) 맞추기 | SIM(-109), RS | `equipment.id` |
| E-10 | 검증 회차를 기록할지 | 팀 전체 | C-4. 2026-11-04 측정 주관 답(-154): 기록하지 않는다 (가 안) |
| E-11 | 데이터 출처 값 이름 (실측·모의·시뮬레이션) | AI 데이터 담당 (NFR-04 ①) | `*.source` |
| E-12 | 진동에 운전 조건(속도·방향·운전 여부)을 담을지, 설비 정지·재가동을 서버가 명령하는지 | HW(-61), AI | `vibration_sample`, 단계 목록. 개정 E: 진동에 축 회전 속도·방향을 담고, 설비 정지·재가동은 서버가 명령한다. D-M1(2026-11-04, [MVP 시나리오](mvp-scenario.md) 5장)로 정비 때 설비를 멈추지 않으므로 서버는 설비에 명령하지 않는다 ([task-state.md](task-state.md) 7.2). 게이트웨이 제안(-127): 칼럼 `shaft_rps`·`direction` (4.3) |
| E-13 | INSPECT 확신도를 저장할지 | AI(-86) | `task_step_attempt.confidence`. 통신 규격 v0.2에 확신도가 없어 지금은 두지 않는다 (3.3). 필요하면 통신 규격부터 |
| E-15 | 운영자 로그인을 GitLab OAuth로 (2026-11-03 박민영 제안, -95에 구현) | BE(박윤진) | `app_user`: `password_hash`를 빼고 `gitlab_username`·`gitlab_user_id` ([API 명세](api.md) A-20) |

**정한 것 (2026-10-23, 박윤진)**

| # | 내용 | 결정 | 남은 확인 |
| --- | --- | --- | --- |
| E-6 | 로봇 브로커 계정 저장 위치 | EMQX에 둔다. `robot.credential_hash`를 두지 않는다 ([API 명세](api.md) A-15) | 인프라(-29) |
| E-9 | 결과 확인(FR-19)·점검 요청 처리(FR-04)를 맡을 이슈 | BE가 -125(-92 아래)로 맡는다 | PM |
| E-14 | 운영자·관리자 계정 만들기 | 서버가 뜰 때 `.env` 값으로 관리자 1명, 운영자는 관리자가 계정 관리 API로 ([API 명세](api.md) A-18). E-15 안이면 `.env` 값은 GitLab username | FE 계정 관리 화면 |

## 11. 선택지

팀이나 BE가 고를 것이다. 각 항목의 추천은 BE 의견이다. C-1 ~ C-3은 2026-10-23에 정했다.

**C-1 진동 기록 보관 (BE, -100)** — 정함: 나 안 (4.3)

| 안 | 내용 | 좋은 점 | 대가 |
| --- | --- | --- | --- |
| 가 (추천) | 7일 보관 후 매일 지운다 | 단순하다. 데모 기간 데이터 양이 작다 | 지난 기록 그래프를 못 본다 |
| 나 | 정상 구간은 10초에 1개로 솎고, 주의·경고 구간은 모두 남긴다 | 긴 기간을 남길 수 있다. 예지보전(FR-29, Could)에 쓸 수 있다 | 받을 때 거르는 코드가 필요하다 |
| 다 | 가 + 나 | 둘 다 | 둘 다 |

**C-2 설비·로봇 등록 (BE, -100·-95)** — 정함: 나 안. 작업 부위도 관리 API로 넣고(4.2), 로봇(`amr-01`)은 한 대라 초기 데이터로 넣는다 (5.1)

| 안 | 내용 | 좋은 점 | 대가 |
| --- | --- | --- | --- |
| 가 (추천) | Flyway 초기 데이터로 넣는다 | 설비 관리 API와 ADMIN 역할이 필요 없다 | 설비를 바꾸려면 마이그레이션을 새로 쓴다 |
| 나 | 설비 등록·수정 API(관리자)를 둔다 | 화면에서 바꿀 수 있다 | API 2개, ADMIN 역할, 권한 검사가 늘어난다 |

**C-3 로그인 세션 저장 (BE, -95)** — 정함: 가 안

| 안 | 내용 | 좋은 점 | 대가 |
| --- | --- | --- | --- |
| 가 (추천) | 서버 메모리 | 테이블·라이브러리가 필요 없다 | 배포로 서버가 재시작되면 다시 로그인한다 |
| 나 | DB에 저장 (Spring Session JDBC) | 재시작해도 로그인이 유지된다 | 테이블 2개, 새 라이브러리 확인 |

**C-4 검증 회차 표시 (팀, NFR-01)** — 정함: 가 안 (2026-11-04 측정 주관 답, -154). 리허설·본 측정 구분, 시작 조건, 회차 번호 ↔ 작업 ID는 측정 기록지에 적는다

| 안 | 내용 | 좋은 점 | 대가 |
| --- | --- | --- | --- |
| 가 | 두지 않는다. 회차는 시간 범위로 고르고 시작 조건은 검증 문서에 적는다 | 아무것도 늘지 않는다 | 리허설과 본 측정을 DB만으로 못 나눈다 |
| 나 | `task.trial_label VARCHAR(50)` (예: `M5-10회`) | 칼럼 하나로 회차를 나눈다 | 작업마다 라벨을 붙이는 방법이 필요하다 |

## 12. 변경 이력

| 버전 | 날짜 | 내용 | 작성 |
| --- | --- | --- | --- |
| v0.1 | 2026-10-20 | 초안 (15개 테이블) | 박윤진 |
| v0.2 | 2026-10-21 | 점검 반영 (11개 테이블). `task_status_change` 삭제(계산으로 대체), `task_review`·`inspection_request`를 `task` 칼럼으로, `trial_run`을 선택지로. 진동에 센서 구분·복합 PK·단계, 이벤트에 처리 결과·구간 끝 시각, 운영자 조작에 응답 없음 상태·재개 중복 방지 추가. 보관·등록·세션 선택지 정리 | 박윤진 |
| v0.3 | 2026-10-23 | 로봇 전송 MQTT + EMQX 반영(통신 규격 D-2): 5.1 로봇 인증을 브로커 계정으로, E-6을 계정 저장 위치로(API 명세 A-15), 9장 -95의 선행 조건에서 D-2 제외 | 박윤진 |
| v0.4 | 2026-10-23 | BE 결정 반영(10장 "정한 것", 11장): 브로커 계정 EMQX(E-6, 5.1, 7장), 결과 확인·점검 처리 칼럼을 -125로(E-9, 3.2, 9장), 진동 정상 구간 솎기(C-1, 4.3, 8장), 설비 관리 API·`ADMIN` 역할(C-2, 4.1, 5.3), 세션 서버 메모리(C-3, 7장), `robot_event` 연결 기록 기준(5.2) | 박윤진 |
| v0.5 | 2026-10-23 | 작업 부위도 관리 API로(C-2, 4.2, 8장), 계정 만들기(E-14, 5.3): `.env` 초기 관리자와 계정 관리 API, 계정은 끄기만. `robot_event.occurred_at` 설명, 7장에 초기 관리자 값·솎기용 마지막 저장 시각 | 박윤진 |
| v0.6 | 2026-10-29 | 통신 규격 v0.2(아키텍처 개정 E) 반영 제안: 3.4 작업 테이블 바꾸기와 `task_order`·`task_bolt`, 4.2 체결 볼트 표(`bit_id`), 5.1 로봇 ID `mm-01`, 5.2 연결 기록을 `connection` 토픽으로·정지 기록, 5.4 ack 대신 `actionStates`, 9장 순서, E-5·E-12 | 박윤진 |
| v0.7 | 2026-10-29 | -138 구현(V3) 반영(리뷰 반영 포함: 시도의 지시 외래키 인덱스, 단계 상태의 뜻, 볼트 표 설정 모양): 3.4를 적용으로, `task_order`·`task_status_change`·시도 변경을 -138로(9장), `task_order.failure_code`, 살아 있는 지시 DB 제약 없음, `task_bolt` 대리 키와 `registered`, `task_status_change` 다시 둠(2장) | 박윤진 |
| v0.8 | 2026-10-29 | 5.2 연결 기록을 로봇 `connection` 토픽으로 정함(A-17): retain 중복, Last Will 시각 | 박윤진 |
| v0.9 | 2026-10-30 | -137 구현(V4): 3.5 `received_robot_event`(중복 거르기, `ORDER_FINISHED` 대기), 2장·9장 | 박윤진 |
| v0.10 | 2026-11-02 | -125 구현(V5): 3.2 결과 확인·점검 처리 칼럼과 CHECK 제약. `reviewed_by`·`inspection_resolved_by`는 인증(-95) 뒤로 미룸, 2장·9장 | 박윤진 |
| v0.11 | 2026-11-03 | -127 게이트웨이 제안: 4.3 운전 조건 칼럼(E-12)과 등속 구간마다 받을 때의 행 수 | 박민영 |
| v0.12 | 2026-11-03 | -98 1차 구현(V6): 5.4 `operator_action`. 새 지시로 재개한 조작의 `order_id`(FK)를 더함, 1장 그림·6장 재개 줄을 맞춤, 즉시 명령 ID `ia-{id}`, `reject_reason` CHECK 없음, `user_id`는 인증(-95) 뒤로 미룸, 2장·9장 | 박윤진 |
| v0.13 | 2026-11-03 | -98 2차 구현(V7): 5.2 `robot_event`를 적용으로(`type`은 개정 E대로 `STOP_*`·`FAULT`, `LINK_LOST`는 R-2 뒤, `robot_id` FK는 -95 뒤), 5.4 `operator_action.source`(서버가 보낸 `pause`), 3.4 `task_order.status`에 `LOST`, 6장 NFR-01 집계는 운영자 조작만, 1장 그림·2장·9장. MR 전 리뷰: `robot_event.task_id`는 이벤트 지시의 작업(2026-11-03 결정), 5.4·2장 소개에 서버 `pause` | 박윤진 |
| v0.14 | 2026-11-04 | -95 GitLab 로그인 안(E-15, API A-20): 5.3 `app_user`를 V8로 적용, `login_id`·`password_hash` 대신 `gitlab_username`·`gitlab_user_id`, 초기 관리자는 GitLab username(7장), 9장 순서 3에서 `app_user`만 적용 | 박민영 |
| v0.15 | 2026-11-05 | -100·-102 구현(V9): 4.1~4.4 `equipment`·`equipment_target`·`vibration_sample`·`anomaly_event`를 적용으로. 값 목록은 게이트웨이 제안(-127), `task` 외래키 둘은 작업 쪽과 맞춘 뒤로(9장). E-3·E-4 반영 | 박민영 |
| v0.16 | 2026-11-06 | -154 검증 지표(측정 주관 답 반영): 3.6 `task_intervention`(V10, 서버 밖 개입 사후 기록), 6장 NFR-01 측정을 판정 4가지(성공·부분성공·실패·판정 대기)로, 데이터 출처는 판정에서 빼고 칸으로, stub은 시도마다 `detail`로. C-4·E-10 가 안으로 정함, 1장 그림·2장·9장 | 박윤진 |
| v0.17 | 2026-11-06 | D-M1(설비를 멈추지 않고 체결) 반영: 9장 순서 9에 `task.server_stage`, 설비 명령 기록 `equipment_command`는 두지 않음. E-12에 서버가 설비에 명령하지 않음, 4.3에 기준선 확인이 읽는 범위 | 박윤진 |
| v0.18 | 2026-11-09 | `task.equipment_id`·`anomaly_event_id` 외래키 (V11, 박윤진 확인): 3.1 제약, 9장 순서 5·6 | 박민영 |
| v0.19 | 2026-11-09 | 명세와 구현 대조: 3.3 `confidence`는 두지 않음(통신 규격 v0.2에 값이 없음, 9장 순서 2, E-13), 3.6 기준 파일을 `V10__task_intervention.sql`로, 6장 `current_step`은 마지막으로 보낸 지시 안에서 찾음(코드·작업 상태 2장대로), 6장 데이터 출처 칸을 채움 | 박윤진 |
| v0.20 | 2026-11-09 | 누가 했는지 (V12): 3.2 `reviewed_by`·`inspection_resolved_by`, 5.4 `operator_action.user_id`(서버 `pause`는 비어 있음), 3.6 `task_intervention.recorded_by`. 기록이 있을 때만 사람을 남기는 CHECK, V12 전 기록은 비어 있음. 1장 그림·9장 순서 10 | 박윤진 |
| v0.21 | 2026-11-10 | 6장 타임라인: 복귀 지시만 남은 멈춘 작업을 종료하면 HALTED에서 COMPLETED·DISMISSED·ESCALATED로 끝남. 테이블은 그대로 | 박윤진 |
| v0.22 | 2026-11-10 | 운영자 승인 (V13): 3.2 `approval_required`·`server_stage`·`server_stage_started_at`·`approval_*`와 CHECK 네 개, 1장 그림, 6장 사람 개입 집계에 들지 않음, 9장 순서 11 | 박윤진 |
| v0.23 | 2026-11-13 | PM 답 반영, 문서만 바꿈: `robot_event.type`의 `LINK_LOST`를 남기는 때(5.2), 시연·10회 측정은 승인 끔(검증 지표). 테이블·칼럼은 그대로 | 권태혁 |
| v0.24 | 2026-11-13 | 끝 보고 누락 표시 (V14): 3.4 `task_order.finish_seen_at`·`result_overdue_at`와 CHECK 하나, 9장 순서 12 | 박윤진 |
