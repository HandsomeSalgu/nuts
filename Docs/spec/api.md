# 백엔드 API 명세

> **상태: 초안 v2.10** (2026-11-13, 권태혁) · 관련 에픽: 작업 관리 서버, 설비 데이터·관제 연동
>
> 백엔드 서버가 제공하는 HTTP API와 관제 화면용 실시간 연결의 기준 문서다. 로봇 게이트웨이와 주고받는 메시지는 [로봇–서버 통신 규격](robot-server-protocol.md)이 따로 정한다.
> 구현과 이 문서가 다르면 코드를 임의로 맞추지 말고 이 문서를 고치는 MR을 먼저 올린다.
>
> 근거로 읽은 문서: 요구사항 정의서(-33, `Docs/REQUIREMENTS.md`), 기획안(-22), 인프라(-29), 진동 측정 설계(-61), 시연 데이터 형식(-82), FE 이슈(-103 ~ -117 제목), 작업 상태 전이도([task-state.md](task-state.md)). BE·FE·AI 이슈 대부분은 Jira 설명이 비어 있다 (2026-10-21 확인).

상태 표시

| 표시 | 뜻 |
| --- | --- |
| **구현** | 코드에 있고 테스트가 있다 |
| **BE 제안** | 백엔드가 정할 수 있어 형식까지 제안한다. 구현하면서 바뀔 수 있다 |
| **확정 필요** | 다른 파트가 정할 값이 있다. 그 칸만 비워 두고 정해지면 채운다 |
| **팀 결정** | 둘지부터 팀이 정한다 |
| **게이트웨이 제안** | 설비 게이트웨이(-127)가 형식까지 제안한다. 표시한 칸은 다른 파트가 확인해야 확정이다 |

## 목차

1. [누가 무엇을 부르나](#1-누가-무엇을-부르나)
2. [공통 규칙](#2-공통-규칙)
3. [엔드포인트 목록](#3-엔드포인트-목록)
4. [작업](#4-작업)
5. [점검 요청](#5-점검-요청)
6. [설비·진동](#6-설비진동)
7. [이상 이벤트](#7-이상-이벤트)
8. [로봇](#8-로봇)
9. [인증](#9-인증)
10. [관제 실시간 연결 (WebSocket)](#10-관제-실시간-연결-websocket)
11. [화면별 사용](#11-화면별-사용)
12. [범위 밖](#12-범위-밖)
13. [결정 필요](#13-결정-필요)
14. [구현과 맞출 것](#14-구현과-맞출-것)
15. [변경 이력](#15-변경-이력)

---

## 1. 누가 무엇을 부르나

| 호출하는 쪽 | 쓰는 것 | 관련 |
| --- | --- | --- |
| 관제 화면 (FE) | 조회 API, 중단·재개·종료, 결과 확인, 점검 요청 처리, 실시간 연결, 카메라 영상 | FR-04, FR-19, FR-21~23, NFR-06, FE -103 |
| 설비 게이트웨이 (진동 측정·이상 판정) | 진동 요약 올리기, 이상 이벤트 올리기. 설비 상태·명령은 MQTT로 [설비 통신 규격](equipment-protocol.md)을 따른다 | FR-01, FR-02, HW -61, AI -88~-90, -127 |
| 배포 파이프라인 (Jenkins) | 로봇 작업 중 확인 | 인프라 -29 |
| 검증 측정 (측정 주관) | 검증 지표 내려받기, 서버 밖 개입 기록. 관제 화면 없이 로그인한 브라우저에서 직접 (4.9~4.12) | NFR-01, -154 |
| 로봇 게이트웨이 | **이 문서 밖.** [통신 규격](robot-server-protocol.md)을 따른다. 영상 올리기만 8.5에 적었다 | -93, NFR-06 |
| 수정 요청 봇 | **이 문서 밖.** `/bot` 경로의 별도 서비스 | -29 |

## 2. 공통 규칙

### 2.1 주소

Caddy가 443 하나로 받아 경로별로 나눈다 (-29).

| 경로 | 가는 곳 |
| --- | --- |
| `/` | 관제 화면 (정적 파일) |
| `/api/...` | 백엔드: 이 문서의 HTTP API |
| `/ws/...` | 백엔드: WebSocket. 관제 실시간 연결(10장), 로봇 영상 올리기(8.5, 확정 필요) |
| `/mqtt` | EMQX WebSocket 리스너(8083): 로봇의 MQTT over WSS (통신 규격 7장) |
| `/health` | 헬스체크 (구현, -119) |
| `/bot/...` | 수정 요청 봇 |

로봇 상태·명령은 EMQX 브로커를 거친다 (통신 규격 v0.2, D-2).

- 백엔드는 로봇 연결을 직접 받지 않는다. 서버 안에서 EMQX `tcp :1883`에 MQTT 클라이언트로 붙어 `mm/v1/{robotId}/...` 토픽을 구독·발행한다 (통신 규격 3장). 클라이언트는 Spring Integration MQTT(Paho v5)다 (A-16).
  - 연결은 둘이다. 로봇 `connection`·`state`·`event`와 지시는 세션을 유지하는 연결(`MQTT_CLIENT_ID`)로, `telemetry`는 세션을 유지하지 않는 연결(`MQTT_CLIENT_ID` 뒤에 `-telemetry`)로 주고받는다 (통신 규격 3장). 같은 브로커 계정을 쓴다.
- 설비 게이트웨이도 같은 브로커에 붙어 `mm/v1/equipment/{equipmentId}/...`로 설비 상태·명령을 주고받는다. 백엔드는 세션을 유지하는 연결로 구독한다 ([설비 통신 규격](equipment-protocol.md) 3장, 제안).
- 로봇도 443으로 붙는다. 교육장에서는 밖으로 나가는 443 연결만 되기 때문이다 (-29). 시연장 관제 PC에 로컬 서버를 두면 달라진다 (통신 규격 D-15).
- 1883과 EMQX 대시보드(18083)는 밖에 열지 않는다.
- 관제 화면(브라우저)은 브로커에 붙지 않고 `/ws/control`(10장)만 쓴다.
- 영상은 MQTT로 보내지 않는다 (NFR-06 ③, 8.5).
- `/mqtt` 경로와 EMQX는 인프라(-29) 배포 구성에 반영해야 한다.

### 2.2 형식

- 본문은 UTF-8 JSON이다. 필드 이름은 snake_case로, 통신 규격과 같은 이름을 쓴다 (구현).
- 시각은 ISO-8601에 KST 오프셋을 붙인다. 예: `2026-10-21T10:40:42.950+09:00` (구현). 요청에 넣는 시각도 같은 형식이고, 오프셋이 없으면 400이다. 검증 지표 내려받기(4.10~4.12)의 `from`·`to`만 주소창에 바로 치도록 오프셋이 없으면 KST로 본다 (구현, -154).
- 값 목록(상태, 단계, 지시, 실패 코드, 판정, 볼트 결과)은 [통신 규격](robot-server-protocol.md) v0.2 5장과 같은 대문자 스네이크 값이다 (구현, -138).
- ID
  - 작업·이벤트 등 서버가 만드는 것은 숫자다. 로봇 지시는 `ord-{작업 ID}-{순번}` 문자열이다.
  - 설비(`eq-lin-01`)·로봇(`mm-01`)은 문자열이다. 설비 ID는 서버가 앞뒤 공백을 지우고 소문자로 바꾼다. 영문 소문자·숫자·`-`·`_`, 50자 이하만 받는다 (구현).
- 응답에서 값이 없는 필드는 빼지 않고 `null`로 보낸다.

### 2.3 오류

모든 오류는 RFC 9457 Problem Details(`application/problem+json`)로 보낸다.

```json
{
  "title": "Conflict",
  "status": 409,
  "detail": "설비 eq-lin-01 에 끝나지 않은 작업이 있다",
  "instance": "/api/tasks",
  "code": "EQUIPMENT_BUSY"
}
```

- `type`은 보내지 않는다 (RFC 9457에서 `about:blank`와 같다).
- `detail`은 항상 있다. 화면에 그대로 보여 줘도 되는 설명이다.
- `code`는 화면이 이유를 나눠 보여줄 수 있게 붙이는 값이다 (구현, `ErrorCode`).
- Spring이 직접 내는 오류(필드 누락, 잘못된 JSON, 경로 값 형식, 없는 경로, 메서드·Content-Type 불일치)도 같은 형식이다 (구현). 필드 이름은 snake_case로 알려준다. 예: `equipment_id: 공백일 수 없습니다`
- 예상하지 못한 오류는 500 `INTERNAL_ERROR`로 보내고, 내부 내용은 응답에 싣지 않고 서버 로그에만 남긴다 (구현).

| 상태 | 언제 | `code` | |
| --- | --- | --- | --- |
| 400 | 형식이 틀린 요청 | `INVALID_REQUEST`, `INVALID_EQUIPMENT_ID` | 구현 |
| 401 | 로그인하지 않음, 세션이 끝남. 설비 장치 엔드포인트(6.4, 7.1)에 장치 키가 없거나 틀림 | `UNAUTHENTICATED` | 구현 (-95, -100) |
| 403 | 역할이 모자람, CSRF 토큰이 없거나 틀림, 장치 키에 묶인 설비가 아닌 설비의 보고 | `FORBIDDEN` | 구현 (-95, -100) |
| 404 | 없는 작업·로봇, 없는 경로 | `TASK_NOT_FOUND`, `ROBOT_NOT_FOUND`, `NOT_FOUND` | 구현 |
| 404 | 없는 계정 | `USER_NOT_FOUND` | 구현 (-95) |
| 404 | 없는 서버 밖 개입 기록 | `INTERVENTION_NOT_FOUND` | 구현 (-154) |
| 404 | 없는 설비 | `EQUIPMENT_NOT_FOUND` | 구현 (-100) |
| 405 | 그 경로에서 쓸 수 없는 메서드 | `METHOD_NOT_ALLOWED` | 구현 |
| 406 | 응답 형식을 맞출 수 없음 | `NOT_ACCEPTABLE` | 구현 |
| 415 | 받지 않는 Content-Type | `UNSUPPORTED_MEDIA_TYPE` | 구현 |
| 409 | 지금 상태로는 할 수 없음 | `EQUIPMENT_BUSY`, `ROBOT_BUSY`, `ANOMALY_EVENT_USED`, `INVALID_TRANSITION` | 구현 |
| 409 | 결과 확인·점검 처리를 이미 남김 | `ALREADY_REVIEWED`, `ALREADY_RESOLVED` | 구현 (-125) |
| 409 | 로봇이 연결되어 있지 않거나, 서버가 로봇 `state`를 받지 못함 (다시 연결된 뒤 새 `state` 전 포함) | `ROBOT_OFFLINE` | 구현 (-98) |
| 409 | 이미 응답을 기다리는 재개 요청이 있음 | `RESUME_PENDING` | 구현 (-98) |
| 409 | 로봇은 지시를 끝냈는데 결과를 아직 받지 못함, 지시의 수락을 기다림 | `ORDER_RESULT_PENDING` | 구현 (-98 2차) |
| 409 | 이미 등록된 GitLab username | `GITLAB_USERNAME_TAKEN` | 구현 (-95, A-20) |
| 409 | 마지막 남은 활성 관리자를 끄거나 역할을 바꾸려 함 | `LAST_ADMIN` | 구현 (-95) |
| 409 | 이미 등록된 설비 ID (6.3) | `EQUIPMENT_ID_TAKEN` | 구현 (-100) |
| 409 | 꺼진(`active: false`) 설비의 진동 요약·이상 이벤트 (6.4, 7.1) | `EQUIPMENT_INACTIVE` | 구현 (-100) |
| 409 | 다른 설비의 이상 이벤트와 `external_id`가 같음 (7.1) | `EXTERNAL_ID_CONFLICT` | 구현 (-102) |
| 500 | 예상하지 못한 오류 | `INTERNAL_ERROR` | 구현 |
| 503 | 로봇 영상을 지금 줄 수 없음 (8.4) | `VIDEO_NOT_CONFIGURED`, `VIDEO_UNREACHABLE`, `VIDEO_BUSY` | 구현 (-101) |
| 409 | 원격 조작: 다른 세션이 열려 있음, 로봇이 세션을 거절함 (8.6) | `TELEOP_ACTIVE`, `TELEOP_REJECTED` | 구현 (-207) |
| 504 | 원격 조작: 로봇이 제때 답하지 않음 (8.6) | `ROBOT_NO_RESPONSE` | 구현 (-207) |

### 2.4 목록 조회

목록은 `page`(0부터)와 `size`(기본 20, 최대 100)로 나눠 받는다. 범위를 벗어나면(`page` < 0 또는 21,474,836 초과, `size` < 1 또는 100 초과) 잘라 주지 않고 400 `INVALID_REQUEST`다 (구현, -97). `page` 최댓값은 조회 시작 위치(`page` × `size`)가 int 범위를 넘지 않게 정한 값이다.

```json
{ "items": [ ], "page": 0, "size": 20, "total": 134 }
```

### 2.5 인증 (요약)

9장에 자세히 적었다. 운영자 로그인(9.1)은 구현했다 (-95). 장치 키(9.2)는 설비 장치(6.4, 7.1)만 구현했다 (-100). 배포 파이프라인 키는 아직 없어 8.2와 `/health`는 인증 없이 열려 있다.

| 호출하는 쪽 | 방식 |
| --- | --- |
| 관제 화면 운영자 | GitLab 로그인 후 세션 쿠키 (구현, A-20) |
| 설비 게이트웨이, 배포 파이프라인 | `Authorization: Bearer <장치 키>` (설비 게이트웨이는 구현, -100) |
| 로봇 게이트웨이 | EMQX 브로커 사용자 이름·비밀번호 (9.3) |

## 3. 엔드포인트 목록

권한: **운영자** = 관제 화면 로그인 사용자, **관리자** = 운영자 + 설비·계정 관리, **설비 장치** = 진동·이벤트를 올리는 쪽, **배포** = Jenkins

| 메서드 | 경로 | 설명 | 권한 | 이슈 | 상태 |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/tasks` | 작업 직접 생성 (시연·시험용) | 운영자 | -96, -138 | **구현** |
| `GET` | `/api/tasks/{taskId}` | 작업 상세 (판정·볼트·지시·단계·시도 기록 포함) | 운영자 | -96, -97, -138 | **구현** |
| `GET` | `/api/tasks` | 작업 목록·이력 (점검 요청·결과 확인 필터 포함) | 운영자 | -97, -125 | **구현** |
| `GET` | `/api/tasks/{taskId}/history` | 상태 변경·운영자 조작 타임라인 | 운영자 | -97, -138, -98 | **구현** |
| `POST` | `/api/tasks/{taskId}/stop` | 중단 요청 | 운영자 | -98 | **구현** |
| `POST` | `/api/tasks/{taskId}/resume` | 재개 요청 | 운영자 | -98 | **구현** |
| `POST` | `/api/tasks/{taskId}/abort` | 종료 | 운영자 | -98 | **구현** |
| `POST` | `/api/tasks/{taskId}/approval` | 정비 승인·거절 (승인을 거치는 작업, 설정으로 끔) | 운영자 | -183 | **구현** |
| `POST` | `/api/tasks/{taskId}/review` | 사람 결과 확인 (FR-19) | 운영자 | -125 | **구현** |
| `POST` | `/api/tasks/{taskId}/inspection/resolve` | 점검 요청 처리 완료 (FR-04) | 운영자 | -125 | **구현** |
| `POST` | `/api/tasks/{taskId}/interventions` | 서버 밖 개입 기록 (NFR-01 측정) | 운영자 | -154 | **구현** |
| `GET` | `/api/tasks/{taskId}/interventions` | 서버 밖 개입 기록 목록 | 운영자 | -154 | **구현** |
| `DELETE` | `/api/tasks/{taskId}/interventions/{interventionId}` | 서버 밖 개입 기록 지우기 | 운영자 | -154 | **구현** |
| `GET` | `/api/metrics/trials.csv` | 검증 회차 표 (CSV) | 운영자 | -154 | **구현** |
| `GET` | `/api/metrics/steps.csv` | 검증 단계 표 (CSV) | 운영자 | -154 | **구현** |
| `GET` | `/api/metrics/summary` | 검증 요약 | 운영자 | -154 | **구현** |
| `GET` | `/api/equipment` | 설비 목록과 현재 상태 | 운영자 | -100, -101 | **구현** |
| `GET` | `/api/equipment/{equipmentId}` | 설비 상세 | 운영자 | -100 | **구현** |
| `POST` | `/api/equipment` | 설비 등록 | 관리자 | -100 | **구현** (C-2) |
| `PATCH` | `/api/equipment/{equipmentId}` | 설비 이름·위치·사용 여부 변경 | 관리자 | -100 | **구현** (C-2) |
| `PUT` | `/api/equipment/{equipmentId}/targets` | 작업 부위 목록 바꾸기 | 관리자 | -100 | **구현** (C-2) |
| `GET` | `/api/equipment/{equipmentId}/vibration` | 진동 기록 (그래프) | 운영자 | -100 | **구현** (게이트웨이 제안 형식) |
| `POST` | `/api/equipment/{equipmentId}/vibration-samples` | 진동 요약 올리기 | 설비 장치 | -100, -127 | **구현** (게이트웨이 제안 형식) |
| `POST` | `/api/anomaly-events` | 이상 이벤트 올리기 | 설비 장치 | -102, -127 | **구현** (게이트웨이 제안 형식) |
| `GET` | `/api/anomaly-events` | 이상 이벤트 목록 | 운영자 | -102 | **구현** (게이트웨이 제안 형식) |
| `GET` | `/api/robots/{robotId}` | 로봇 현재 상태 | 운영자 | -137 | **구현** |
| `GET` | `/api/robots/{robotId}/busy` | 로봇 작업 중인지 | 배포 | -96 | **구현** |
| `GET` | `/api/robots/{robotId}/events` | 연결·정지 기록 | 운영자 | -98 | **구현** |
| `GET` | `/api/robots/{robotId}/video` | 카메라 영상 (MJPEG, `?camera=front\|wrist`) | 운영자 | -101 | **구현** (로봇 web_video_server 중계) |
| `POST` | `/api/robots/{robotId}/camera` | 보는 카메라 바꾸기 | 운영자 | -101 | **없앰** (8.4 `camera` 쿼리로 대신, 8.5) |
| `GET` | `/api/auth/oauth2/authorization/gitlab` | GitLab 로그인 시작 (GitLab으로 이동) | 누구나 | -95 | **구현** (A-20) |
| `GET` | `/api/auth/oauth2/code/gitlab` | GitLab이 돌려보내는 주소 (redirect URI) | 누구나 | -95 | **구현** (A-20) |
| `POST` | `/api/auth/dev-login` | 개발용 로그인 (로컬·테스트에서만 켬) | 누구나 | -95 | **구현** (A-20) |
| `POST` | `/api/auth/logout` | 로그아웃 | 운영자 | -95 | **구현** |
| `GET` | `/api/auth/me` | 내 정보 | 운영자 | -95 | **구현** |
| `GET` | `/api/users` | 계정 목록 | 관리자 | -95 | **구현** (A-18, A-20) |
| `POST` | `/api/users` | 계정 등록 (GitLab username) | 관리자 | -95 | **구현** (A-18, A-20) |
| `PATCH` | `/api/users/{userId}` | 이름·역할·사용 여부 변경 | 관리자 | -95 | **구현** (A-18) |
| `GET` | `/health` | 헬스체크 | 누구나 | -119 | **구현** |
| WS | `/ws/control` | 관제 실시간 연결 | 운영자 | -101, -95, -100, -102 | **구현** (메시지 7종, 10.2. 세션 쿠키 인증) |

## 4. 작업

작업 상태·단계 값과 전이 규칙은 [task-state.md](task-state.md)를 따른다.

### 4.1 `POST /api/tasks` — 작업 직접 생성 (구현)

시연·시험용이다. 이상 이벤트 수신(-102)이 붙은 뒤에도 남긴다 (2026-11-09 결정). 이벤트로 만드는 작업은 7장의 `POST /api/anomaly-events`가 만든다. 원인 이벤트 없이 만드는 것은 FR-05의 예외다 ([task-state.md](task-state.md) 11장).

요청

```json
{ "equipment_id": "eq-lin-01", "anomaly_event_id": 5 }
```

| 필드 | 필수 | 설명 |
| --- | --- | --- |
| `equipment_id` | O | 설비 ID. 정규화한다 (2.2). 등록된 설비(6장)여야 한다 |
| `anomaly_event_id` | | 원인 이벤트(7장). 직접 만들 때는 비운다 |

응답 `201 Created`, `Location: /api/tasks/{taskId}`. 본문은 4.2와 같다. 점검 지시의 단계만 있고, 확인할 볼트(`CHECK_BOLT`의 `boltIds`)는 체결 볼트 표에서 가져온다 (지금은 설정 `a201.bolts`, 통신 규격 D-13). 표에 없는 설비도 만들고, 그 작업은 판정 불가로 끝나 점검 요청이 된다 (이대로 둔다, 2026-11-09 결정, [task-state.md](task-state.md) 11장).

| 오류 | 언제 |
| --- | --- |
| 400 | `equipment_id`가 없거나 형식이 틀림 |
| 404 `EQUIPMENT_NOT_FOUND` | 등록되지 않은 설비 (2026-11-09) |
| 409 `EQUIPMENT_BUSY` | 같은 설비에 끝나지 않은 작업(PENDING·RUNNING·HALTED)이 있음 |
| 409 `ANOMALY_EVENT_USED` | 같은 이벤트로 만든 작업이 이미 있음 |

### 4.2 `GET /api/tasks/{taskId}` — 작업 상세 (구현)

통신 규격 v0.2(아키텍처 개정 E)에 맞춘 모양이다 (-138, [task-state.md](task-state.md) 2장, [ERD](erd.md) 3.4). 응답 `200 OK`

```json
{
  "id": 17,
  "robot_id": "mm-01",
  "equipment_id": "eq-lin-01",
  "anomaly_event_id": 5,
  "status": "RUNNING",
  "inspection_verdict": "LOOSE",
  "halt_reason": null,
  "order_result_overdue": false,
  "created_at": "2026-10-29T10:40:00.000+09:00",
  "started_at": "2026-10-29T10:40:01.200+09:00",
  "finished_at": null,
  "bolts": [
    { "bolt_id": "eq-lin-01-b01", "registered": true, "bit_id": "SKT8",
      "torque_mark": "MISALIGNED", "robot_verdict": "LOOSE_SUSPECTED",
      "evidence_url": "/evidence/ord-17-1/eq-lin-01-b01-wrist.jpg", "inspected_at": "…",
      "fasten_result": null, "revolutions": null, "stop_reason": null, "fastened_at": null, "recheck_verdict": null }
  ],
  "orders": [
    { "order_id": "ord-17-1", "order_type": "INSPECTION", "first_step_seq": 1, "last_step_seq": 3,
      "status": "COMPLETED", "reject_reason": null, "failure_code": null,
      "sent_at": "…", "accepted_at": "…", "finished_at": "…" },
    { "order_id": "ord-17-2", "order_type": "MAINTENANCE", "first_step_seq": 4, "last_step_seq": 8,
      "status": "ACCEPTED", "reject_reason": null, "failure_code": null,
      "sent_at": "…", "accepted_at": "…", "finished_at": null }
  ],
  "steps": [
    { "seq": 1, "step": "NAVIGATE", "order_type": "INSPECTION", "params": { "target": "eq-lin-01.dock" }, "status": "SUCCEEDED", "attempt": 1, "attempts": [ … ] },
    { "seq": 2, "step": "DOCK", "order_type": "INSPECTION", "params": { "equipmentId": "eq-lin-01" }, "status": "SUCCEEDED", "attempt": 1, "attempts": [ … ] },
    { "seq": 3, "step": "CHECK_BOLT", "order_type": "INSPECTION", "params": { "boltIds": ["eq-lin-01-b01"], "method": "TORQUE_MARK" }, "status": "SUCCEEDED", "attempt": 1, "attempts": [ … ] },
    { "seq": 4, "step": "CHANGE_BIT", "order_type": "MAINTENANCE", "params": { "bitId": "SKT8" }, "status": "RUNNING", "attempt": 1, "attempts": [ … ] },
    { "seq": 5, "step": "NAVIGATE", "order_type": "MAINTENANCE", "params": { "target": "eq-lin-01.dock" }, "status": "PENDING", "attempt": 0, "attempts": [] }
  ]
}
```

- 작업을 만들 때는 점검 지시의 단계 3개(`NAVIGATE`·`DOCK`·`CHECK_BOLT`)뿐이고 `inspection_verdict`는 `null`이다. 점검 지시가 끝나면 판정하고 정비·복귀 단계를 붙인다.
- `inspection_verdict`: `LOOSE`(정비 → COMPLETED), `NO_ISSUE`(오경보 → DISMISSED), `UNDETERMINED`(점검 요청 → ESCALATED). 판정 규칙은 [task-state.md](task-state.md) 4장이다.
- `halt_reason`은 HALTED일 때 멈춘 이유다. 멈춘 뒤 종료한 작업(ABORTED, 또는 4.7에서 판정대로 끝난 작업)에는 마지막으로 멈춘 이유가 남는다. 값은 통신 규격 5.8이다.
- `order_result_overdue`: 로봇은 마지막 지시를 끝냈다고 알렸는데(`state`에 그 지시가 `COMPLETED`·`FAILED`·`CANCELLED`) 끝 보고(`ORDER_FINISHED`)가 오지 않으면 `true`다 (통신 규격 6.4). 서버가 `state`에서 끝남을 처음 본 뒤 10초가 지나면 켠다. 1초마다 확인하므로 10~11초 뒤다. 작업 상태와 지시 상태는 바꾸지 않는다. RUNNING·HALTED 작업에서만 `true`가 되고, 끝 보고가 오거나, 그 지시를 `LOST`로 끝내거나, 작업이 끝나면 `false`로 돌아간다. 끝 보고는 받았고 남은 이벤트를 기다리는 동안(통신 규격 4.3)에는 켜지 않는다. 서버가 브로커에 다시 붙은 뒤 10초 동안은 판단하지 않는다. 멈춘 작업에서 `true`면 로봇 `state`가 그대로인 동안 재개가 409 `ORDER_RESULT_PENDING`이다 (4.6).
- `bolts`: 작업을 만들 때 체결 볼트 표에서 옮긴 볼트다. `registered: false`는 로봇이 표에 없는 볼트를 보고한 것이다. `recheck_verdict`는 정비 뒤 확인 결과이고, 점검 때 결과(`robot_verdict`)를 덮지 않는다.
- `orders`: 로봇에 보낸 지시다. `first_step_seq`~`last_step_seq`가 그 지시에 담은 단계다. 로봇의 단계 보고나 `ORDER_FINISHED`가 오면 수락으로도 보고, 그때 `accepted_at`은 그 보고를 받은 시각이다. `status`는 `SENT`, `ACCEPTED`, `REJECTED`, `NO_RESPONSE`, `COMPLETED`, `FAILED`, `CANCELLED`, `LOST`다. `LOST`는 수락한 지시가 로봇 `state`에 없어(로봇 재시작 등) 재개·종료할 때 끝난 것으로 정리한 지시다 (-98 2차, 4.6).
- `steps`의 `params`는 로봇에 보낸 값 그대로라 키가 camelCase다.
- 단계 `status`는 그 단계를 마지막으로 보낸 지시의 진행이다. 다시 보내면 PENDING부터 다시 시작한다.
- 각 단계에 로봇이 실행한 기록 `attempts` 배열이 붙는다. 로봇이 단계를 시작했을 때 생기고, 시도 번호 순이다. 시작하지 않은 단계는 빈 배열이다. 로봇이 결과를 보고하기 전에는 `outcome`·`retries`·`failure_code`·`detail`·`bit_id`·`finished_at`·`received_at`이 `null`이다.
- 시도의 `halt_reason`·`halted_at`은 로봇의 결과 보고 없이 서버가 멈춘 것으로 남긴 이유와 시각이다. 중단 요청(4.5) 때 실행 중이던 시도와, 작업이 멈춘 동안 로봇이 `pause`를 받아들였을 때 아직 열려 있던 시도(서버가 보낸 `pause` 포함)에 남는다. 그 단계 `status`는 `STOPPED`다. 재개 뒤 로봇이 그 단계를 다시 시작하면 새 시도가 붙는다 ([task-state.md](task-state.md) 6장).

```json
"attempts": [
  {
    "attempt": 1,
    "order_id": "ord-17-2",
    "outcome": "FAILED",
    "retries": 3,
    "failure_code": "BIT_CHANGE_FAILED",
    "detail": "포켓 1에서 비트를 잡지 못함",
    "bit_id": null,
    "halt_reason": null,
    "started_at": "…",
    "finished_at": "…",
    "received_at": "…",
    "halted_at": null
  }
]
```

| 오류 | 언제 |
| --- | --- |
| 400 | `taskId`가 숫자가 아님 |
| 404 `TASK_NOT_FOUND` | 없는 작업 |

**결과 확인·점검 처리 (구현, -125):** FR-19·FR-04를 위해 아래 두 필드를 더한다. 값은 작업 칼럼(ERD 3.2)에서 읽는다. 목록 항목(4.3)에도 같은 모양으로 있다.

```json
"review": { "passed": true, "note": "마킹 일치", "reviewed_by": "operator1", "reviewed_at": "…" },
"inspection": { "open": false, "resolved_by": "operator1", "resolved_at": "…", "note": "센서 선 재연결" }
```

- `review`는 COMPLETED 작업에서 확인했을 때만 값이 있고, 아니면 `null`이다.
- `inspection`은 ESCALATED 작업에서만 값이 있다. 처리 전이면 `open: true`이고 나머지는 `null`이다.
- `reviewed_by`·`resolved_by`는 확인·처리한 운영자(로그인한 계정)의 `gitlab_username`이다 (-178, V12). V12 전에 남긴 기록은 `null`이다. GitLab에서 username을 바꾸면 다음 로그인 때 계정도 따라 바뀌어서, 지난 기록도 지금 이름으로 보인다.

**운영자 승인 (구현, -183):** 승인 서버 단계([task-state.md](task-state.md) 7.5)를 위해 아래 네 필드를 더한다. 목록 항목(4.3)과 `task.updated`(10.2)에도 같은 모양으로 있다.

```json
"approval_required": true,
"server_stage": "APPROVAL",
"server_stage_started_at": "…",
"approval": { "approved": true, "note": "마킹 어긋남 확인", "decided_by": "operator1", "decided_at": "…" }
```

- `approval_required`: 판정이 풀림이면 정비 지시 전에 운영자 승인을 거치는 작업인지. 작업을 만들 때 서버 설정(`OPERATOR_APPROVAL_REQUIRED`)에서 정해지고 바뀌지 않는다.
- `server_stage`: 진행 중인 서버 단계. 승인을 기다리면 `APPROVAL`, 없으면 `null`이다. 기다리는 동안 `status`는 RUNNING이고 살아 있는 지시가 없다. 화면은 `status`가 RUNNING이고 이 값이 `APPROVAL`일 때 승인·거절 버튼을 보여 준다. 기다리다 중단하면 `status`는 HALTED이고 이 값은 그대로다 (재개하면 이어서 기다린다, 4.6).
- `server_stage_started_at`: 그 단계에 들어간 시각. `server_stage`가 `null`이면 `null`이다.
- `approval`: 승인·거절했을 때만 값이 있다. `decided_by`는 운영자의 `gitlab_username`이다.
- 승인을 기다리는 동안 `steps`에는 점검 단계만 있다. 정비·복귀 단계는 승인하면(정비 + 복귀), 거절하면(복귀만) 그때 붙는다.
- 거절한 작업은 복귀가 끝나면 `status`가 ESCALATED이고 `inspection_verdict`는 `LOOSE` 그대로다.

### 4.3 `GET /api/tasks` — 작업 목록·이력 (구현, -97)

쿼리는 모두 생략할 수 있고, 값이 비어 있으면(`status=`) 그 조건을 걸지 않는다.

| 쿼리 | 설명 |
| --- | --- |
| `status` | 쉼표로 여러 개. 예: `status=PENDING,RUNNING,HALTED` (진행 중인 작업). 없는 값이면 400이고, 쉼표 사이 빈 항목(`status=PENDING,`)은 뺀다 |
| `equipment_id` | 설비. 작업을 만들 때처럼 정규화해서 찾는다 (2.2). 형식이 틀리면 400 `INVALID_EQUIPMENT_ID` |
| `from`, `to` | 생성 시각이 `from` 이상, `to` 미만. 오프셋이 있는 ISO-8601이고, 오프셋이 없으면 400. 쿼리에서 `+`는 공백으로 읽히므로 `%2B`로 인코딩한다: `from=2026-10-21T10:40:00%2B09:00` |
| `review` | `PENDING`(COMPLETED인데 확인 전), `DONE`(확인함). 다른 값이면 400 `INVALID_REQUEST` |
| `inspection` | `OPEN`(ESCALATED인데 처리 전), `RESOLVED`(처리함). 점검 요청 목록은 `status=ESCALATED&inspection=OPEN` (5장). 다른 값이면 400 `INVALID_REQUEST` |
| `page`, `size` | 2.4 |

응답 `200 OK`. 최근 생성 순이고(같은 시각이면 `id`가 큰 것 먼저), 항목은 4.2에서 `bolts`·`orders`·`steps`를 뺀 요약이다. 관제 이력 표에 바로 쓰도록 `current_step`(진행 중인 단계 이름)을 더한다. `current_step`은 저장하지 않고 마지막으로 보낸 지시에서 아직 성공하지 않은 첫 단계로 계산한다. 지시를 보내기 전이면 첫 단계이고, 마지막 지시의 단계가 모두 성공했으면 `null`이다. 지난 지시에서 끝 보고가 빠진 단계는 가리키지 않는다 ([task-state.md](task-state.md) 2장).

```json
{
  "items": [
    { "id": 17, "robot_id": "mm-01", "equipment_id": "eq-lin-01", "anomaly_event_id": 5,
      "status": "HALTED", "current_step": "CHANGE_BIT", "inspection_verdict": "LOOSE", "halt_reason": "BIT_CHANGE_FAILED",
      "order_result_overdue": false, "created_at": "…", "started_at": "…", "finished_at": null }
  ],
  "page": 0, "size": 20, "total": 1
}
```

### 4.4 `GET /api/tasks/{taskId}/history` — 타임라인 (구현, -97·-138·-98)

작업 상태가 바뀐 기록과 운영자 조작을 시간순으로 준다 (FR-20, NFR-01 개입 집계). 상태 항목은 상태가 바뀔 때마다 남긴 기록(`task_status_change`, [ERD](erd.md) 3.4)이다. -97에서는 작업·시도의 시각으로 계산했지만, 지시 단위로 진행하면서 다른 기록에 시각이 남지 않는 전이(같은 지시를 이어 가는 재개 등)가 생겨 -138에서 바꿨다.

- 운영자 조작(`kind: "OPERATOR"`, -98)은 요청한 시각(`at`)에 남고, `result`는 지금까지의 로봇 응답이다 (4.5~4.7). `user`는 조작한 운영자의 `gitlab_username`이다 (-178, 4.2와 같은 규칙). V12 전에 남긴 조작은 `null`이다.
- `source`는 `OPERATOR`(운영자 요청)나 `SERVER`(멈춘 작업인데 로봇이 움직여 서버가 보낸 `pause`, 4.5)다 (-98 2차). `SERVER`면 `user`는 늘 `null`이다.
- 정비 승인·거절(`kind: "APPROVAL"`, -183, 4.13)은 정한 시각(`at`)에 남고 `approved`와 `user`가 있다: `{ "at": "…", "kind": "APPROVAL", "approved": true, "user": "operator1" }`. 상태를 바꾸지 않고 운영자 조작(`OPERATOR`)에도 들지 않는다.
- 같은 시각이면 운영자 조작을 상태 변경보다 먼저 둔다. 조작이 바꾼 상태이기 때문이다 (중단 → HALTED, 새 지시로 재개 → RUNNING, 종료 → ABORTED 또는 4.7의 판정대로).
- 멈춘 뒤 로봇의 보고가 늦게 와도 상태는 바뀌지 않으므로 HALTED는 한 번만 나온다.
- 끝난 작업(COMPLETED·DISMISSED·ESCALATED·ABORTED)으로 바뀐 항목의 `reason`은 `null`이다.
- 없는 작업이면 404 `TASK_NOT_FOUND`.

```json
{
  "task_id": 17,
  "entries": [
    { "at": "…", "kind": "STATUS", "from_status": null, "to_status": "PENDING", "reason": null },
    { "at": "…", "kind": "STATUS", "from_status": "PENDING", "to_status": "RUNNING", "reason": null },
    { "at": "…", "kind": "STATUS", "from_status": "RUNNING", "to_status": "HALTED", "reason": "BIT_CHANGE_FAILED" },
    { "at": "…", "kind": "OPERATOR", "action": "RESUME", "source": "OPERATOR", "result": "ACCEPTED", "user": "operator1" },
    { "at": "…", "kind": "STATUS", "from_status": "HALTED", "to_status": "RUNNING", "reason": null }
  ]
}
```

### 4.5 `POST /api/tasks/{taskId}/stop` — 중단 요청 (구현, -98)

FR-23. 본문 없음.

1. 서버가 작업을 바로 HALTED(`STOP_REQUESTED`)로 기록한다. 그 뒤에 오는 단계 결과는 기록만 하고 다음 단계를 지시하지 않는다 ([task-state.md](task-state.md) 9장 4번, BE 안).
2. 로봇에 즉시 명령 `pause`를 보낸다 (통신 규격 4.5).
3. 결과는 로봇 `state`의 `actionStates`로 확인하고 `operator_action.updated`로 알린다 (10장). 5초 안에 나오지 않으면 `NO_ACK`로 끝낸다 (통신 규격 6.1). 단 서버가 브로커에 붙어 있지 않거나 붙은 지 5초가 안 됐으면 판단하지 않고 기다린다. retain된 `state`를 아직 못 받았을 수 있기 때문이다 ([task-state.md](task-state.md) 10장). 재개·종료(4.6, 4.7)가 보내는 즉시 명령도 같다.

- 로봇 응답과 상관없이 작업은 HALTED 그대로다. 로봇이 끊겨 있어도 서버 쪽 멈춤은 남기고 `pause`를 보낸다. 만료(3초) 안에 닿지 않으면 `NO_ACK`다.
- `NO_ACK`로 정리한 뒤 늦게 온 결과는 기록만 `ACCEPTED`·`REJECTED`로 고친다 (통신 규격 6.1). 운영자 `pause`가 `NO_ACK`로 끝났는데 로봇이 연결돼 있고 아직 이 작업의 지시를 실행하고 있으면 서버가 `pause`를 한 번 더 보낸다 (아래 "서버가 보내는 `pause`").
- 즉시 명령 ID(`actionId`)는 `ia-{operator_action_id}`다.
- 재개 결과를 기다리는 동안(4.6, 작업 HALTED)에는 중단할 수 없다 (409 `INVALID_TRANSITION`). 로봇이 `resume`을 받아 움직이기 시작했지만 서버가 아직 `FINISHED`를 처리하지 않은 짧은 구간(보통 `state` 한 번, 1초 안)도 그렇다. 그때 멈추려면 종료(4.7, `cancel`)를 쓴다 (2026-11-03 결정).

응답 `202 Accepted`

```json
{
  "operator_action_id": 31,
  "task_id": 17,
  "action": "STOP",
  "result": "PENDING",
  "requested_at": "…",
  "task_status": "HALTED"
}
```

| 오류 | 언제 |
| --- | --- |
| 404 `TASK_NOT_FOUND` | 없는 작업 |
| 409 `INVALID_TRANSITION` | RUNNING이 아님 |

**서버가 보내는 `pause`** (구현, -98 2차, 통신 규격 6.4)

작업은 HALTED인데 로봇 `state`에 이 작업의 지시가 `ACCEPTED`·`RUNNING`으로 보이면, 서버가 즉시 명령 `pause`를 보내 멈춘다. 작업은 HALTED 그대로이고 운영자가 다시 재개한다 (2026-11-03 결정, [task-state.md](task-state.md) 9장 6번).

- 이런 때다: 응답 없음으로 정리한 지시가 늦게 수락됨, 응답 없음으로 정리한 `resume`이 늦게 실행됨, 끊겨서 운영자의 `pause`가 닿지 않은 로봇이 다시 붙음.
- 보는 때 (2026-11-03 결정):
  - 로봇 `state`의 지시(`orderId`)나 지시 상태(`orderState`)가 바뀔 때. 같은 `state`가 1Hz로 계속 와도 다시 보내지 않는다.
  - 로봇이 `ONLINE`이 된 뒤 받은 첫 `state` (서버가 시작해 처음 받을 때도), 서버가 브로커에 다시 붙어 받은 retain `state`.
  - 운영자가 보낸 `pause`가 `NO_ACK`로 끝났을 때 한 번 더. 끊긴 동안 `pause`가 만료됐거나, 결과를 기다리는 동안 재연결 기회가 지나간 경우다.
- 보내지 않는 때: 로봇이 연결되어 있지 않을 때(retain으로 남은 끊긴 로봇의 `state`는 지금 모습이 아니다), 재개 결과를 기다리는 중(로봇이 `resume`을 받아 움직이는 것이 맞다), 결과를 기다리는 중단(`pause`)이 이미 있을 때. 서버가 보낸 `pause`가 `NO_ACK`·`REJECTED`로 끝나도 그것 때문에 다시 보내지는 않는다 (반복 방지).
- 조작 기록에 `action: "STOP"`, `source: "SERVER"`로 남는다 (4.4). 결과 확인(5초, `operator_action.updated`)은 운영자 중단과 같다. 로봇이 거부하면(`REJECTED`) 같은 `state`에는 다시 보내지 않고, 화면에 거부 이유가 보인다.
- 한계: 로봇이 `pause`를 거부하고 계속 움직이면 재개도 `REJECTED`(예: `NOT_PAUSED`)가 된다. 그 지시가 끝나 `ORDER_FINISHED`가 온 뒤 재개하거나 종료한다.
- `source: "SERVER"`인 조작은 사람 개입이 아니다 (NFR-01 ② 집계에서 뺀다).

### 4.6 `POST /api/tasks/{taskId}/resume` — 재개 요청 (구현, -98)

D10, FR-08. 본문 없음.

무엇을 보낼지는 서버의 마지막 지시 기록과 서버가 마지막으로 받은 로봇 `state`로 정한다 ([task-state.md](task-state.md) 5장, 통신 규격 6.4).

- **지시가 살아 있고(`SENT`·`ACCEPTED`) 로봇 `state`에 그 지시가 일시정지(`PAUSED`)로 보이면**: 즉시 명령 `resume`을 보낸다. 작업은 HALTED로 두고, 로봇이 `actionStates`에 `FINISHED`로 알리면 그때 RUNNING으로 바꾼다 ([task-state.md](task-state.md) 9장 1번). `FAILED`·응답 없음이면 HALTED 그대로다. 기다리는 사이 그 지시가 실패·취소로 끝났으면(`ORDER_FINISHED`가 `state`보다 먼저 처리됨) `FINISHED`가 와도 HALTED로 두고, 운영자가 다시 재개하면 아래 새 지시 경우로 간다 (FR-08). 성공으로 끝났으면 그 뒤 판단을 이어서 한다.
  - 로봇 `state`에 그 지시가 `ACCEPTED`·`RUNNING`으로 보여도(멈춘 작업인데 로봇이 움직임) `resume`을 보낸다. 서버가 이미 `pause`를 보냈으므로(4.5 "서버가 보내는 `pause`") 로봇이 멈추기 전이면 `REJECTED`(예: `NOT_PAUSED`)가 되고, 멈춘 뒤 다시 재개한다.
- **지시가 살아 있는데 로봇이 이미 끝냈다고 알리면**(`state`에 그 지시가 `COMPLETED`·`FAILED`·`CANCELLED`): 서버가 `ORDER_FINISHED`와 그 지시의 이벤트를 아직 받지 못한 것이다. 409 `ORDER_RESULT_PENDING`으로 받지 않는다. 쌓인 이벤트가 오면 다시 재개한다 (2026-11-03 결정). 끝 보고가 10초 넘게 오지 않으면 작업의 `order_result_overdue`가 켜진다 (4.2). 수락 전(`SENT`)인데 `state`에 그 지시가 없을 때도 같다. 5초 안에 수락·응답 없음이 정해진다.
- **수락한 지시(`ACCEPTED`)가 로봇 `state`에 없으면**(다른 지시이거나 `null`. 로봇이 재시작해 지시를 잃음 등): 그 지시를 `LOST`로 끝내고 아래 새 지시 경우로 간다 (2026-11-03 결정, [task-state.md](task-state.md) 9장 7번).
- **지시가 실패·취소·거절·응답 없음·`LOST`로 끝났으면**: 실패한 단계부터 남은 단계로 새 지시를 보낸다. 보내는 즉시 RUNNING이고, 로봇이 거절하거나 응답하지 않으면 작업을 시작할 때처럼 다시 HALTED가 된다 (2026-11-03 결정, [task-state.md](task-state.md) 5장). 조작 결과는 그 지시의 수락(`ACCEPTED`)·거절(`REJECTED`, 거절 이유)·응답 없음(`NO_ACK`)을 따른다.
- **지시는 성공했거나 서버가 멈춘 경우**(`BOLT_CHECK_FAILED`): 멈춘 곳부터 다시 한다. 보낼 지시가 있으면 위와 같다. 없으면 결과는 `NOT_SENT`이고, 작업은 복귀까지 끝나 종료 상태가 됐거나 정비 뒤 확인이 실패해 다시 HALTED(`BOLT_CHECK_FAILED`)다.
- 결과는 `operator_action.updated`와 `task.updated`로 알린다.
- 승인을 기다리다 중단한 작업(`server_stage: APPROVAL`)을 재개하면 로봇에 보낼 것이 없다. 조작 결과는 `NOT_SENT`이고 작업은 RUNNING으로 돌아가 이어서 승인을 기다린다 (4.13).
- 로봇이 다시 연결된 뒤 새 `state`가 오기 전에는 `state`를 모르는 것으로 보고 409 `ROBOT_OFFLINE`이다. 재시작한 로봇은 지시를 잃었을 수 있어 그 전 `state`로 정하지 않는다. 새 `state`가 온 뒤(보통 1초 안) 다시 누른다.

응답 `202 Accepted`. 본문은 4.5와 같은 모양이다 (`action: "RESUME"`). `task_status`는 즉시 명령 `resume`을 보냈으면 `HALTED`, 새 지시를 보냈으면 `RUNNING`, `NOT_SENT`면 그 결과 상태(종료 상태나 `HALTED`)다.

| 오류 | 언제 |
| --- | --- |
| 404 `TASK_NOT_FOUND` | 없는 작업 |
| 409 `INVALID_TRANSITION` | HALTED가 아님 |
| 409 `ROBOT_OFFLINE` | 로봇이 연결되어 있지 않음 (서버가 마지막으로 받은 로봇 `connection`이 `ONLINE`이 아님), 또는 서버가 로봇 `state`를 받지 못함 (받은 적이 없거나, 다시 연결된 뒤 새 `state`가 아직 없음) |
| 409 `RESUME_PENDING` | 이미 응답을 기다리는 재개 요청이 있음 (버튼을 두 번 눌렀을 때). DB에서도 작업당 1건으로 막는다 |
| 409 `ORDER_RESULT_PENDING` | 로봇은 지시를 끝냈는데 서버가 결과를 아직 받지 못함, 또는 지시의 수락을 기다리는 중 (위 설명) |

오류는 위 순서로 확인한다.

거부 이유(`reject_reason`)는 `actionStates`의 `reason`(예: `NOT_PAUSED`)이나 지시 거절 이유(`rejectedOrder.reason`, 통신 규격 5.4)다. 5초 안에 응답이 없으면 결과는 `NO_ACK`이고 작업은 HALTED 그대로다.

### 4.7 `POST /api/tasks/{taskId}/abort` — 종료 (구현, -98)

시작 전(PENDING)이나 멈춘(HALTED) 작업만 끝낼 수 있다. 진행 중이면 먼저 중단한다. 본문 없음.

- 응답 `200 OK`, 본문은 4.2. `status`는 보통 `ABORTED`다.
- **복귀 지시만 남은 작업은 판정대로 끝난다** (2026-11-09 결정, [task-state.md](task-state.md) 9장 9번). 멈춘 작업에서 마지막으로 보낸 지시가 복귀 지시면 판정과 정비는 이미 끝났으므로, 복귀가 끝났을 때와 같은 상태가 된다: `COMPLETED`(판정 `LOOSE`), `DISMISSED`(`NO_ISSUE`), `ESCALATED`(`UNDETERMINED`). 운영자가 정비를 거절한 작업(4.13)은 판정이 `LOOSE`여도 `ESCALATED`다 (-183). 그래서 판정 불가는 점검 요청(5장)으로 남고, 정비를 마친 작업은 결과 확인(4.8)을 받는다. 화면은 응답의 `status`를 그대로 보여 준다.
- 로봇 지시가 살아 있으면(일시정지 중) 즉시 명령 `cancel`을 보낸다 (통신 규격 4.5). 결과는 `operator_action.updated`로 알리고, 결과와 상관없이 작업은 이미 끝난 상태다. 지시가 이미 끝났거나 시작 전 작업이면 보내지 않고 조작 기록의 결과를 `NOT_SENT`로 남긴다.
- 지시가 살아 있어도 로봇이 연결되어 있으면 로봇 `state`를 보고 정한다 (-98 2차, 통신 규격 6.4):
  - 로봇이 그 지시를 이미 끝냈으면(`COMPLETED`·`FAILED`·`CANCELLED`) 보내지 않는다. 결과는 나중에 오는 `ORDER_FINISHED`로 기록한다.
  - 수락한 지시(`ACCEPTED`)가 `state`에 없으면 `LOST`로 끝내고 보내지 않는다.
  - 수락 전(`SENT`) 지시는 `state`에 없어도 곧 수락될 수 있어 `cancel`을 보낸다.
  - 로봇이 끊겨 있거나, `state`를 받은 적이 없거나, 다시 연결된 뒤 새 `state`가 아직 없으면 서버 기록대로 `cancel`을 보낸다.
- 서버는 복귀 지시를 보내지 않는다. 로봇은 설비 앞에 남고, 사람이 현장에서 옮긴다 (2026-11-03 결정, [task-state.md](task-state.md) 9장 8번). 로봇이 새 지시를 받을 수 있는 모드로 돌아가는 방법은 RS가 정한다 (통신 규격 D-16).

| 오류 | 언제 |
| --- | --- |
| 404 `TASK_NOT_FOUND` | 없는 작업 |
| 409 `INVALID_TRANSITION` | RUNNING이거나 이미 끝난 작업 |

### 4.8 `POST /api/tasks/{taskId}/review` — 사람 결과 확인 (구현, -125)

FR-19 "작업 후 실물과 진동 특성을 사람이 재확인해 성공을 판정한다". COMPLETED 작업에 1번만 남긴다. 작업 칼럼(ERD 3.2 `review_*`)에 저장하고, 작업 상태는 바꾸지 않는다.

요청

```json
{ "passed": true, "note": "마킹 일치, 진동 기준선 복귀" }
```

- `passed`는 꼭 넣는다. `note`는 생략할 수 있고, 비어 있으면 남기지 않는다. 사람이 쓴 값이라 자르지 않고 500자를 넘으면 400이다.
- 두 사람이 동시에 확인해도 하나만 남는다. 뒤의 요청은 409 `ALREADY_REVIEWED`다.

| 결과 | 언제 |
| --- | --- |
| `200 OK`, 본문은 4.2 | 기록함 |
| 400 `INVALID_REQUEST` | `passed`가 없음, `note`가 500자를 넘음 |
| 404 `TASK_NOT_FOUND` | 없는 작업 |
| 409 `INVALID_TRANSITION` | COMPLETED가 아님 |
| 409 `ALREADY_REVIEWED` | 이미 확인함. 처음 기록은 그대로다 |

### 4.9 `/api/tasks/{taskId}/interventions` — 서버 밖 개입 기록 (구현, -154)

NFR-01 ② 사람 개입 중 서버가 모르는 것(로봇을 손으로 옮김, 비트를 끼워 줌 등)을 작업이 끝난 뒤 사람이 남긴다. 운영자 조작(4.5~4.7)과 함께 검증 판정(ERD 6장)에 쓴다. 개입이 없으면 아무것도 남기지 않는다. 작업 상태는 바꾸지 않는다. 저장은 ERD 3.6 `task_intervention`.

| 메서드 | 경로 | 하는 일 |
| --- | --- | --- |
| `POST` | `/api/tasks/{taskId}/interventions` | 기록 1건을 남긴다. 끝난 작업에만 |
| `GET` | `/api/tasks/{taskId}/interventions` | 그 작업의 기록을 남긴 순서대로 배열로 준다 (나누지 않는다) |
| `DELETE` | `/api/tasks/{taskId}/interventions/{interventionId}` | 잘못 남긴 기록을 지운다. `204` |

요청 (`POST`)

```json
{ "phase": "STEP", "step_seq": 7, "type": "TOOL_FITTED", "note": "소켓이 빠져 다시 끼움" }
```

| 필드 | 값 |
| --- | --- |
| `phase` | `BEFORE` 작업 시작 전, `STEP` 단계 안, `AFTER` 작업 끝난 뒤 |
| `step_seq` | `phase`가 `STEP`일 때만 넣는다. 작업 안의 단계 번호(4.2 단계의 `seq`, 단계 표 4.11의 "단계 번호") |
| `type` | `ROBOT_MOVED` 로봇을 손으로 옮김, `TOOL_FITTED` 비트·공구를 끼워 줌, `EQUIPMENT_OPERATED` 설비를 손으로 조작함(전원·속도 등), `FASTENER_TOUCHED` 너트·볼트를 손으로 만짐, `OTHER` 기타 |
| `note` | 생략할 수 있다. 사람이 쓴 값이라 자르지 않고 500자를 넘으면 400이다 |

응답 (`201 Created`, `Location: /api/tasks/{taskId}/interventions/{id}`. `GET`은 이 모양의 배열)

```json
{ "id": 3, "task_id": 12, "phase": "STEP", "step_seq": 7, "type": "TOOL_FITTED",
  "note": "소켓이 빠져 다시 끼움", "recorded_at": "2026-11-06T15:20:11.120+09:00", "recorded_by": "operator1" }
```

- `recorded_at`은 기록을 남긴 시각이다. 개입이 일어난 시각이 아니다.
- `recorded_by`는 기록을 남긴 운영자의 `gitlab_username`이다 (-178, 4.2와 같은 규칙). V12 전에 남긴 기록은 `null`이다.
- 판정은 저장하지 않으므로 나중에 남기거나 지운 기록도 다음 내려받기(4.10~4.12)부터 반영된다.

| 결과 | 언제 |
| --- | --- |
| 400 `INVALID_REQUEST` | `phase`·`type`이 없거나 목록에 없음, `STEP`인데 `step_seq`가 없음, `STEP`이 아닌데 `step_seq`가 있음, 작업에 없는 단계 번호, `note`가 500자를 넘음 |
| 404 `TASK_NOT_FOUND` | 없는 작업 |
| 404 `INTERVENTION_NOT_FOUND` | (`DELETE`) 그 작업에 없는 기록 |
| 409 `INVALID_TRANSITION` | (`POST`) 끝나지 않은 작업 (PENDING·RUNNING·HALTED) |

입력 방법: 관제 화면에 입력 칸을 두지 않는다 (측정 주관 답, 2026-11-04). 로그인한 브라우저의 개발자 도구 콘솔(F12)에서 보낸다. 상태를 바꾸는 요청이라 CSRF 토큰(9.1)을 붙인다. dev 서버는 주소 앞에 `/dev`를 붙인다.

```js
// 남기기
await fetch('/api/tasks/12/interventions', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json',
             'X-XSRF-TOKEN': document.cookie.match(/XSRF-TOKEN=([^;]+)/)[1] },
  body: JSON.stringify({ phase: 'STEP', step_seq: 7, type: 'TOOL_FITTED', note: '소켓이 빠져 다시 끼움' })
}).then(r => r.json())

// 지우기 (id 는 남길 때 받은 값)
await fetch('/api/tasks/12/interventions/3', { method: 'DELETE',
  headers: { 'X-XSRF-TOKEN': document.cookie.match(/XSRF-TOKEN=([^;]+)/)[1] } }).then(r => r.status)
```

- 목록은 주소창에서 `/api/tasks/12/interventions`를 열어 본다.
- 관제 화면에 로그인 화면이 없으면 `/api/auth/oauth2/authorization/gitlab`을 열어 로그인한다. 관리자가 9.4로 등록한 계정이어야 한다.

### 4.10 `GET /api/metrics/trials.csv` — 검증 회차 표 (구현, -154)

NFR-01 10회 검증의 회차별 결과다. 1회차 = 작업 1건 (ERD 6장). 측정 쪽이 내려받아 엑셀에서 분석한다 (측정 주관 답, 2026-11-04). 관제 화면에 로그인한 브라우저에서 주소를 열면 내려받는다.

4.10~4.12 공통

- `from`·`to`(필수): 측정 시작·끝. 생성 시각이 `from` 이상 `to` 미만인 작업을 생성 순서대로 고른다 (ERD C-4 가 안). 측정 시간에는 측정 외 작업을 만들지 않고, 회차 번호 ↔ 작업 ID는 측정 기록지에서 맞춘다.
- 시각은 2.2처럼 오프셋을 붙여도 되고, 오프셋 없이 쓰면 KST로 본다. 주소에 `+09:00`을 쓰려면 `%2B09:00`으로 쓴다 (`+`는 공백으로 읽힌다).
  - 예: `https://example.com/api/metrics/trials.csv?from=2026-11-06T14:00&to=2026-11-06T18:00`
- `from`이 `to`보다 앞이 아니거나 형식이 틀리면 400 `INVALID_REQUEST`, 로그인하지 않았으면 401이다.
- 판정은 저장하지 않고 부를 때마다 작업 기록과 서버 밖 개입 기록(4.9)으로 계산한다.

CSV 형식 (4.10, 4.11)

- UTF-8 BOM(엑셀에서 한글이 깨지지 않게), 줄 끝 CRLF, 첫 줄이 머리글이다. 쉼표·따옴표·줄바꿈이 있는 칸은 따옴표로 감싼다.
- 시각은 KST `yyyy-MM-dd HH:mm:ss`, 소요 시간은 초(소수 셋째 자리)다. 값이 없으면 빈칸이다.
- 한 칸에 여러 값은 `; `로 잇는다.
- 사람·로봇이 쓴 글(메모, 상세)이 `=`·`+`·`-`·`@`로 시작하면 엑셀이 수식으로 읽지 않게 앞에 `'`를 붙인다.
- 파일 이름: `trials_20261106-1400_20261106-1800.csv` (`from`·`to`의 KST)

| 칼럼 | 값 |
| --- | --- |
| 작업 ID | |
| 설비 ID | |
| 시작 시각 | 작업을 만든 시각 |
| 끝 시각 | 작업이 끝난 시각 (복귀 지시 끝). 끝나지 않았으면 빈칸 |
| 소요 시간(초) | 시작~끝. 결과 확인(4.8)은 끝난 뒤라 그 대기는 들어가지 않는다 |
| 최종 상태 | 작업 상태 (`COMPLETED`·`DISMISSED`·`ESCALATED`·`ABORTED`, 끝나지 않았으면 그 상태) |
| 결과 확인 | `통과`·`불합격`. 확인 전이면 빈칸 |
| 판정 | `성공`·`부분성공`·`실패`·`판정 대기` (ERD 6장) |
| 판정 이유 | 성공이면 빈칸. 예: `ABORTED`, `결과 확인 불합격`, `단계 7 FASTEN 재시도 4회`, `운영자 중단 1회; 운영자 재개 1회`, `서버 밖 개입 2회`, `결과 확인 전`, `작업 진행 중 (HALTED)` |
| 운영자 조작 횟수 | 관제 화면의 중단·재개·종료(`source: "OPERATOR"`). 로봇이 받지 않은 조작도 센다. 서버가 보낸 `pause`는 뺀다 |
| 서버 밖 개입 횟수 | 4.9 기록 수 |
| 서버 밖 개입 내용 | 어디서 무엇을. 예: `단계 7 FASTEN: 비트·공구를 끼워 줌 (소켓이 빠져 다시 끼움); 작업 시작 전: 로봇을 손으로 옮김` |
| 로봇 자동 재시도 합 | 모든 단계 시도의 `retries` 합 |
| 멈춘 이유 | 작업이 HALTED가 된 이유를 순서대로 (4.4 타임라인의 `reason`) |
| 이상 신호 데이터 출처 | 원인 이상 이벤트의 `source` 값 `REAL`·`MOCK`·`SIM` (7.1, ERD 6장). 원인 이벤트 없이 직접 만든 작업(4.1)은 빈칸 |

### 4.11 `GET /api/metrics/steps.csv` — 검증 단계 표 (구현, -154)

1행 = 단계 시도 1번 (`task_step_attempt`). 작업 생성 순서, 단계 번호, 시도 순서로 늘어놓는다. 로봇이 시작하지 않은 단계는 행이 없다. 공통 조건과 CSV 형식은 4.10과 같다.

| 칼럼 | 값 |
| --- | --- |
| 작업 ID | |
| 지시 | `INSPECTION`·`MAINTENANCE`·`RETURN` |
| 단계 번호 | 작업 안의 단계 번호. 4.9의 `step_seq` |
| 단계 | `NAVIGATE`·`DOCK`·`CHECK_BOLT`·`CHANGE_BIT`·`FASTEN`·`UNDOCK` |
| 묶음 | `이동`(`NAVIGATE`·`DOCK`·`UNDOCK`), `교체`(`CHANGE_BIT`), `작업`(`FASTEN`), `점검`(`CHECK_BOLT`) |
| 시도 | 1부터. 재개로 다시 시작하면 늘어난다 |
| 측정 | `실측`·`stub`. 로봇이 `detail`을 `"STUB"`으로 시작해 보고한 시도가 stub이다 ([MVP 시나리오](mvp-scenario.md) 3장). 단계 종류로 정하지 않으므로 로봇이 stub을 끄면 그 시도부터 실측이 된다. 결과 보고가 없는 시도는 실측으로 본다 |
| 결과 | `SUCCEEDED`·`FAILED`. 서버가 결과 보고 없이 멈춘 시도는 `HALTED`, 진행 중이면 빈칸 |
| 재시도 | 로봇 자동 재시도 (`retries`). 보고 전이면 빈칸 |
| 실패 코드 | 로봇이 보고한 실패 코드. 없으면 서버가 멈춘 이유 |
| 비트 | 로봇이 보고한 사용 비트 |
| 시작 시각, 끝 시각, 소요 시간(초) | 로봇이 보고한 시각. 없으면 빈칸 |
| 상세 | 로봇의 `detail` |
| 서버 밖 개입 | 그 단계에 남긴 개입(4.9)의 종류와 메모. 두 번 세지 않게 그 단계의 마지막 시도 행에만 적는다. 시작하지 않은 단계의 개입은 회차 표(4.10)에만 있다 |

### 4.12 `GET /api/metrics/summary` — 검증 요약 (구현, -154)

공통 조건은 4.10과 같다.

```json
{
  "from": "2026-11-06T14:00:00+09:00",
  "to": "2026-11-06T18:00:00+09:00",
  "trials": 10,
  "verdicts": { "success": 8, "partial": 1, "failure": 1, "pending": 0 },
  "success_rate": 0.8,
  "retries": 3,
  "groups": [
    { "group": "MOVE", "name": "이동", "attempts": 60, "stub_attempts": 60, "measured": null },
    { "group": "CHANGE", "name": "교체", "attempts": 10, "stub_attempts": 10, "measured": null },
    { "group": "WORK", "name": "작업", "attempts": 11, "stub_attempts": 0,
      "measured": { "attempts": 11, "ended": 11, "succeeded": 10, "success_rate": 0.909,
                    "avg_seconds": 21.4, "max_seconds": 30.2, "retries": 3 } },
    { "group": "CHECK", "name": "점검", "attempts": 20, "stub_attempts": 20, "measured": null }
  ]
}
```

- `success_rate` = 성공 / `trials` (NFR-01 "10회 중 8회 이상"). 부분성공은 넣지 않는다. `pending`이 있으면 아직 확정이 아니다. 회차가 없으면 `null`이다.
- `retries`: 로봇 자동 재시도 합
- `groups`는 늘 4개다. `measured`는 실측 시도로만 낸다. stub 시도뿐이면 `null`이고 `stub_attempts`만 본다.
  - `ended`: 결과를 받았거나 서버가 멈춘 것으로 기록한 시도. `success_rate` = `succeeded` / `ended`
  - `avg_seconds`·`max_seconds`: 성공한 시도 중 로봇이 시작·끝 시각을 보고한 것. 없으면 `null`
- 비율과 초는 소수 셋째 자리까지 반올림한다.

### 4.13 `POST /api/tasks/{taskId}/approval` — 정비 승인·거절 (구현, -183)

아키텍처 개정 E 3-3의 운영자 승인이다 ([task-state.md](task-state.md) 7.5, 통신 규격 R-3). 승인을 거치는 작업(`approval_required`)이 판정 `LOOSE` 뒤 승인을 기다릴 때(`status: RUNNING`, `server_stage: APPROVAL`) 한 번만 받는다. 서버 설정 `OPERATOR_APPROVAL_REQUIRED`를 끄면 새로 만드는 작업은 승인을 거치지 않고 판정 직후 정비 지시가 나간다. **시연과 10회 측정은 이 설정을 끄고 한다 (2026-11-13 PM). 시연용 관제 화면에는 승인·거절 버튼을 넣지 않는다.**

```json
{ "approved": true, "note": "마킹 어긋남 확인" }
```

| 필드 | 설명 |
| --- | --- |
| `approved` | 필수. `true`면 승인, `false`면 거절 |
| `note` | 생략할 수 있다. 500자까지 |

- 승인: 정비·복귀 단계를 붙이고 첫 정비 지시를 로봇에 보낸다.
- 거절: 복귀 단계만 붙이고 복귀 지시를 보낸다. 복귀가 끝나면 작업은 ESCALATED다 (점검 요청, 5장).
- 응답 `200 OK`, 본문은 작업 상세(4.2)다. `server_stage`는 `null`이 되고 `approval`에 값이 있다. 보낸 지시는 `orders`의 마지막 항목이다.
- 관제에는 `task.updated`로 알린다 (10.2). 보낸 지시를 로봇이 거절하거나 5초 안에 응답하지 않으면 다른 지시처럼 작업이 HALTED가 된다.
- 로봇이 끊겨 있어도 받는다.

| 오류 | 언제 |
| --- | --- |
| 400 `INVALID_REQUEST` | `approved`가 없음, `note`가 500자를 넘음 |
| 404 `TASK_NOT_FOUND` | 없는 작업 |
| 409 `INVALID_TRANSITION` | 승인을 기다리는 진행 중인 작업이 아님: 승인을 거치지 않는 작업, 판정 전, 이미 승인·거절한 작업, 기다리다 멈춘 작업(HALTED, 재개한 뒤에 받는다), 끝난 작업 |

## 5. 점검 요청

FR-04 "정의되지 않은 이상은 로봇 작업 대신 점검 요청으로 관제에 표시된다". 점검 요청은 ESCALATED로 끝난 작업 자체다. 따로 저장하지 않고 작업 칼럼(ERD 3.2 `inspection_*`)에 처리 결과를 남긴다.

### 5.1 점검 요청 목록 (구현, -125)

`GET /api/tasks?status=ESCALATED&inspection=OPEN` (4.3). 처리한 것까지 보려면 `inspection`을 뺀다.

### 5.2 `POST /api/tasks/{taskId}/inspection/resolve` — 점검 요청 처리 (구현, -125)

작업 칼럼(ERD 3.2 `inspection_*`)에 저장하고, 작업 상태는 바꾸지 않는다.

요청

```json
{ "note": "현장 확인, 센서 선 재연결" }
```

- `note`는 생략할 수 있다(`{}`). 나머지 규칙은 4.8과 같다.

| 결과 | 언제 |
| --- | --- |
| `200 OK`, 본문은 4.2 | 처리함 |
| 400 `INVALID_REQUEST` | `note`가 500자를 넘음 |
| 404 `TASK_NOT_FOUND` | 없는 작업 |
| 409 `INVALID_TRANSITION` | ESCALATED가 아님 |
| 409 `ALREADY_RESOLVED` | 이미 처리함. 처음 기록은 그대로다 |

## 6. 설비·진동

### 6.1 `GET /api/equipment` — 설비 목록과 현재 상태 (구현, -100)

관제 첫 화면의 설비 카드용 (FR-21 "설비 상태").

```json
{
  "items": [
    {
      "id": "eq-lin-01",
      "name": "리드 스크류 이송축",
      "location": "A 구역",
      "active": true,
      "vibration": { "level": "…", "measured_at": "…" },
      "open_task": { "id": 17, "status": "RUNNING" }
    }
  ]
}
```

- `vibration.level`은 가장 최근에 받은 진동 요약 묶음(한 등속 구간)에서 가장 심한 단계다. 값은 게이트웨이 제안대로 `NORMAL`·`WARNING`·`CRITICAL`이고, 기준선이 없으면 `null`이다 (A-4). `vibration.measured_at`은 그 묶음의 가장 늦은 측정 시각이다.
- `vibration`은 DB가 아니라 서버 메모리의 최신값에서 읽는다 (ERD 7장). 받은 적이 없거나, 서버가 재시작한 뒤 아직 받지 않았으면 `null`이다.
- `open_task`는 끝나지 않은 작업(`PENDING`·`RUNNING`·`HALTED`)이고, 없으면 `null`이다.
- 설비 수가 적어 나눠 받지 않는다.

### 6.2 `GET /api/equipment/{equipmentId}` (구현, -100)

6.1의 항목 하나에 작업 부위 목록(`targets`, `target_id` 순)을 더한다. 없는 설비면 404 `EQUIPMENT_NOT_FOUND`, ID 형식이 틀리면 400 `INVALID_EQUIPMENT_ID`.

```json
"targets": [ { "target_id": "bolt-1", "target_type": "BOLT", "description": "모터 브래킷 볼트" } ]
```

부위 목록과 이름은 HW(-60)·AI가 정한다.

### 6.3 `POST /api/equipment`, `PATCH /api/equipment/{equipmentId}`, `PUT .../targets` — 설비·작업 부위 등록·수정 (구현, 관리자, -100)

설비는 관리자(`ADMIN`)가 이 API로 등록·수정한다 (C-2 나 안, 2026-10-23). 로봇(`mm-01`)은 한 대라 마이그레이션 초기 데이터로 넣는다.

```json
{ "id": "eq-lin-01", "name": "리드 스크류 이송축", "location": "A 구역" }
```

- `POST`는 `201 Created`, 본문은 6.2. `id`는 앞뒤 공백을 지우고 소문자로 바꿔 저장한다. 이미 있는 ID면 409 `EQUIPMENT_ID_TAKEN`.
- `PATCH`는 `name`, `location`, `active`만 바꾼다. 빠지거나 `null`인 값은 그대로 두고, `location`을 빈 문자열로 주면 지운다. 설비는 지우지 않고 `active: false`로 끈다. 응답은 6.2.
- 운영자(`OPERATOR`)가 부르면 403 `FORBIDDEN`.
- **D-3 결정에 따라 추가:** 서버가 정차 좌표를 관리하기로 하면 `stop_pose: { "x": 1.2, "y": -0.4, "yaw": 1.571 }` (map 프레임, m·rad)를 이 API로 받는다.

**작업 부위 (`PUT /api/equipment/{equipmentId}/targets`)**

설비의 작업 부위 목록을 통째로 바꾼다 (C-2).

```json
{ "targets": [ { "target_id": "bolt-1", "target_type": "BOLT", "description": "모터 브래킷 볼트" } ] }
```

- `target_id`는 영문 소문자·숫자·`-`·`_`, 50자 이하다 (설비 ID와 같은 규칙, 대문자는 소문자로 바꾼다). `target_type`은 `BOLT`, `NUT`, `SWITCH`다. 같은 `target_id`가 두 번 있으면 400. `description`은 100자 이하.
- 목록에서 빠진 부위는 지운다. 작업은 부위를 외래키로 묶지 않으므로 지난 작업 기록은 그대로 남는다 (ERD 3.1).
- `target_id`는 이미지 detection(AI)이 내는 이름과 같아야 한다. INSPECT 결과의 부위가 목록에 없으면 작업은 ESCALATED로 끝난다 (ERD 3.1). 부위 목록과 이름은 HW·AI가 정한다 (ERD E-7).
- 응답 `200 OK`, 본문은 6.2. 없는 설비면 404 `EQUIPMENT_NOT_FOUND`.

### 6.4 `POST /api/equipment/{equipmentId}/vibration-samples` — 진동 요약 올리기 (구현, -100·-127)

FR-01, NFR-04, NFR-06 ① "설비 IMU는 원본 대신 FFT 결과·이상 여부 요약을 보낸다". 설비 게이트웨이가 보낸다 ([설비 통신 규격](equipment-protocol.md) 2장). `Authorization: Bearer <장치 키>`가 필요하고, 키에 묶인 설비의 것만 받는다 (9.2). CSRF 토큰은 보지 않는다.

- **등속 구간마다 한 번** 보낸다. 편도 등속 구간 하나를 분석해 센서마다 샘플 하나를 만든다. 운전 속도에 따라 5~10초에 한 번이다. 분석에 등속 구간이 약 5초 필요해서 초당 1회는 보낼 수 없다 (진동 측정 설계 2-4, 2026-11-03 -127).
- 설비가 멈췄거나 등속 구간이 짧으면 보내지 않는다. "안 온다"가 "멈췄다"는 아니다. 멈춤은 설비 `state`로 안다.

요청 (여러 개를 한 번에 보낼 수 있다. 보통 한 구간의 `S_A`·`S_B` 두 개)

```json
{
  "samples": [
    {
      "sensor_id": "S_A",
      "measured_at": "2026-10-21T10:40:42.500+09:00",
      "source": "REAL",
      "level": "NORMAL",
      "operating": { "shaft_rps": 2.0, "direction": "+" },
      "features": {
        "axes": {
          "x": {
            "acc_rms": 0.398687,
            "vel_rms": 0.000328842,
            "orders": { "0.5": 0.00061, "1": 0.341623, "2": 0.000728, "3": 0.000138, "4": 0.000561,
                        "5": 0.00104, "6": 0.00081, "7": 0.00073, "8": 0.00136, "9": 0.00074, "10": 0.00078 },
            "sideband_50_ratio": 0.425997,
            "kurtosis": 2.21467,
            "crest_factor": 2.50581
          },
          "y": { "…": "x와 같은 형식" },
          "z": { "…": "x와 같은 형식" }
        },
        "acc_rms_total": 0.442427,
        "axis_share": { "x": 0.812, "y": 0.155, "z": 0.033 },
        "anomaly_score": 1.31,
        "rel_change": 0.042,
        "change_ratio_ab": 1.12,
        "threshold": 3.0,
        "baseline_id": "bl-eq-lin-01-2.0rps-p-001",
        "calibration_id": "cal-sa-20261029",
        "quality": { "samples": 9584, "fs_estimated_hz": 1600.24, "clipped_samples": 0 }
      }
    }
  ]
}
```

| 필드 | 설명 |
| --- | --- |
| `sensor_id` | 센서. 설비당 2개, `S_A`(모터 브래킷)·`S_B`(필로우 블록 B). **HW(-61) 확인** |
| `measured_at` | 분석 구간이 끝난 시각 |
| `source` | `REAL`(실측)·`MOCK`(모의)·`SIM`(시뮬레이션) (NFR-04, A-7). **AI 확인** |
| `level` | 그 시점 판정 단계. `NORMAL`(점수가 임계값 미만), `WARNING`(임계값 이상이지만 아직 연속 3번이 안 됨), `CRITICAL`(연속 3번 이상, 이상 상태). 게이트웨이가 정한다. 기준선이 없으면 `null`. **AI(-89, -90) 확인** |
| `operating` | 운전 조건. `shaft_rps`(축 회전 속도, 회전/초, 스텝 수로 계산), `direction`(`+`·`-`). 기준선은 속도·방향별이라 이 값 없이는 비교할 수 없다. `features` 밖에 둔다 (ERD E-12) |
| `features` | 그래프·판정에 쓰는 요약 값. 전체 스펙트럼은 보내지 않는다. 키는 아래 표. **HW(-61)·AI(-90) 확인** |

`features` 키 (아키텍처 7-2 특징값 표, 진동 측정 설계 2-6)

| 키 | 단위 | 뜻 |
| --- | --- | --- |
| `axes.{x,y,z}.acc_rms` | m/s² | 축별 가속도 RMS (중력 제거). x = 이송 방향, y = 수평 직교, z = 위 |
| `axes.{x,y,z}.vel_rms` | m/s | 축별 속도 RMS (10~800Hz) |
| `axes.{x,y,z}.orders` | m/s² RMS | 차수 성분. 키 11개(`"0.5"`, `"1"`~`"10"`) 모두 넣는다 |
| `axes.{x,y,z}.sideband_50_ratio` | 비 | 50X 측대역 비. 50X가 잡음에 묻히면 `null` |
| `axes.{x,y,z}.kurtosis`, `crest_factor` | — | 시간 파형 통계. `null` 가능 |
| `acc_rms_total` | m/s² | 세 축을 합친 가속도 RMS |
| `axis_share` | 비 | 축별 비율. 합이 1 |
| `anomaly_score` | — | 이 센서의 기준선 대비 이상 점수. 기준선이 없으면 `null` |
| `rel_change` | 비 | 기준선 대비 변화. 기준선이 없으면 `null` |
| `change_ratio_ab` | 비 | \|S_A 변화\| ÷ max(\|S_B 변화\|, 0.05). 1보다 크면 모터 쪽. 두 센서 샘플에 같은 값. `null` 가능 (ERD E-1) |
| `threshold` | — | 판정에 쓴 임계값. `null` 가능 |
| `baseline_id` | — | 비교한 기준선 버전. `null` 가능 |
| `calibration_id` | — | 센서 보정값 버전 |
| `quality` | — | `samples`(쓴 샘플 수), `fs_estimated_hz`(추정 샘플링 주파수), `clipped_samples`(포화된 샘플 수) |

- 센서가 끊겼으면 그 센서의 샘플을 보내지 않는다.
- 샘플 하나는 약 1.4KB다. 등속 구간마다 2개를 보낸다.

| 결과 | 언제 |
| --- | --- |
| `202 Accepted` `{ "accepted": 2 }` | 받음 |
| 404 `EQUIPMENT_NOT_FOUND` | 없는 설비 |
| 409 `EQUIPMENT_INACTIVE` | 꺼진(`active: false`) 설비 |
| 400 `INVALID_REQUEST` | `samples`가 비었거나 100개 넘음, 필수 필드 없음, `source`·`level`·`direction` 값이 목록 밖, `shaft_rps`가 0 이하 |
| 401 `UNAUTHENTICATED` / 403 `FORBIDDEN` | 장치 키가 없거나 틀림 / 다른 설비의 키 (9.2) |

- 같은 `(sensor_id, measured_at)`가 다시 오면 무시한다 (재전송 대비). DB 기본키 `(equipment_id, measured_at, sensor_id)`로 막는다.
- 받은 값의 최신값은 서버 메모리에 두고 6.1과 10장 `equipment.vibration`에 쓴다. 측정 시각이 지금 최신값보다 이른 재전송은 최신값을 바꾸지 않는다.
- 저장은 C-1 나 안을 따른다 (2026-10-23). 같은 센서의 정상 단계 샘플은 직전에 저장한 정상 샘플에서 10초가 지난 것만 저장하고, 주의·경고 단계 샘플은 모두 저장한다. 지우지 않는다.
- 단계 이름은 게이트웨이 제안(`NORMAL`·`WARNING`·`CRITICAL`)대로 구현했다 (2026-11-05). `level`이 `null`(기준선 없음)인 샘플은 거를 기준이 없어 모두 저장한다. 솎기용 "마지막 저장 시각"은 서버 메모리라 재시작하면 그 뒤 첫 정상 샘플을 저장한다.
- 서버 메모리의 최신값과 `equipment.vibration`(`samples` 포함)은 거르기 전 값으로 받을 때마다 갱신한다. `accepted`는 받은 개수이고, 걸러서 저장하지 않은 것도 센다.
- 정상 복귀(이상 구간이 끝남)는 따로 알리지 않는다. 서버는 `level`이 `NORMAL`인 샘플로 안다 (7.1, A-13). 한 요청의 샘플이 **모두** `NORMAL`이면 그 설비의 끝나지 않은 이상 이벤트에 `cleared_at`(그 요청의 가장 늦은 `measured_at`)을 채운다. 게이트웨이는 한 등속 구간의 `S_A`·`S_B`를 함께 보내므로 게이트웨이 Q-8과 같은 규칙이다.

### 6.5 `GET /api/equipment/{equipmentId}/vibration` — 진동 기록 (구현, -100)

관제 진동 그래프용 (FE -114).

| 쿼리 | 설명 |
| --- | --- |
| `from`, `to` | 기본은 최근 10분. 최대 1시간 |
| `sensor_id` | 비우면 모든 센서 |
| `max_points` | 센서당 최대 점 수. 기본 600, 1~3600. 범위 안의 점이 더 많으면 같은 간격으로 나눈 구간마다 마지막 값 1개를 준다 |

```json
{
  "equipment_id": "eq-lin-01",
  "from": "2026-10-21T10:30:42.500+09:00",
  "to": "2026-10-21T10:40:42.500+09:00",
  "samples": [
    {
      "sensor_id": "S_A", "measured_at": "2026-10-21T10:40:42.500+09:00", "source": "REAL", "level": "NORMAL",
      "operating": { "shaft_rps": 2.0, "direction": "+" },
      "features": { "acc_rms_total": 0.442427, "anomaly_score": 1.31, "threshold": 3.0 }
    }
  ]
}
```

- `from`·`to`는 실제로 조회한 범위다. 점은 센서별로 묶이고 센서 안에서는 측정 시각 순이다.
- `from`이 `to`보다 늦거나 범위가 1시간을 넘으면 400 `INVALID_REQUEST`. 없는 설비면 404.

- 응답에는 그래프에 쓰는 키만 담는다. 1시간 × 센서 2개를 그대로 주면 7,200점, 수 MB가 되기 때문이다.
- 정상 구간은 10초에 1개만 저장되므로(6.4) 그 구간의 점 간격은 10초 이상이다. 주의·경고 구간은 등속 구간마다(5~10초) 1개다.
- 응답 `features`에는 `acc_rms_total`, `anomaly_score`, `threshold`만 담는다 (없거나 숫자가 아니면 `null`). `threshold`는 게이트웨이가 그 샘플에 넣어 보낸 값 그대로라(6.4) 점마다 다를 수 있다. 다른 키가 필요하면 FE와 정해 더한다.
- 실시간 갱신은 10장 `equipment.vibration`의 `samples`로 받고, 이 API는 화면을 처음 열 때와 범위를 바꿀 때만 부른다.
- `samples`로 받은 점은 솎기 전 값이라(6.4), 화면에 이어 붙인 정상 구간이 이 API로 다시 읽은 것보다 촘촘할 수 있다.

## 7. 이상 이벤트

### 7.1 `POST /api/anomaly-events` — 이상 이벤트 올리기 (구현, -102·-127)

FR-02, FR-05. 받으면 작업을 만든다. 작업 생성 시점은 통신 규격 D-8을 따른다 (BE 안: 받자마자 이동·확인 단계로 작업 생성).

설비 게이트웨이가 판정해서 보낸다 ([설비 통신 규격](equipment-protocol.md) Q-5). 이상 점수가 임계값을 **연속 3번** 넘어 이상 상태가 될 때 한 번 보낸다. 이상 상태가 이어지는 동안에는 다시 보내지 않고, 정상으로 돌아온 것은 6.4의 `level`로 안다.

요청

```json
{
  "external_id": "0a7e9c41-2d3b-4c8e-8f1a-5b6c7d8e9f01",
  "equipment_id": "eq-lin-01",
  "detected_at": "2026-10-21T10:40:41.500+09:00",
  "level": "CRITICAL",
  "source": "REAL",
  "detail": {
    "anomaly_score": 26.3108,
    "threshold": 3.0,
    "consecutive": 3,
    "dominant_sensor": "S_A",
    "change_ratio_ab": 10.2404,
    "baseline_id": "bl-eq-lin-01-2.0rps-p-001",
    "operating": { "shaft_rps": 2.0, "direction": "+" }
  }
}
```

| 필드 | 설명 |
| --- | --- |
| `external_id` | 게이트웨이가 만드는 이벤트 ID(UUID). 같은 값이 다시 오면 새로 만들지 않고 처음 응답을 그대로 돌려준다 (재전송 대비) |
| `detected_at` | 세 번째로 넘은 진동 요약의 `measured_at` |
| `level` | 이상 상태가 될 때 보내므로 지금은 `CRITICAL`(경고)만 쓴다. `WARNING`(주의)으로도 작업을 만들지는 A-5. **AI(-89) 확인** |
| `detail` | 판정 근거. `anomaly_score`(센서 점수 중 큰 값), `threshold`, `consecutive`(연속으로 넘은 횟수), `dominant_sensor`(점수가 큰 센서 `S_A`·`S_B`), `change_ratio_ab`(`null` 가능, 1보다 크면 모터 쪽), `baseline_id`, `operating`(6.4와 같음). **AI(-89) 확인** |

응답 `201 Created` (같은 `external_id` 재전송이면 `200 OK`)

```json
{ "id": 41, "task_id": 17, "disposition": "TASK_CREATED" }
```

| `disposition` | 뜻 |
| --- | --- |
| `TASK_CREATED` | 작업을 만들었다 |
| `EQUIPMENT_BUSY` | 그 설비에 끝나지 않은 작업이 있어 만들지 않았다 (이벤트는 남긴다) |
| `NO_TASK` | 작업을 만들지 않는 단계다. 지금은 `CRITICAL`에서만 작업을 만든다 (A-5, 게이트웨이 제안대로 구현) |
| `SUPPRESSED` | 같은 이상 구간에서 이미 출동했다 (오탐으로 끝났거나 점검 요청이 열려 있음). 이벤트는 남긴다. 구간은 그 설비의 진동 요약이 모두 `NORMAL`로 오면 끝난다 (6.4) |

- 처리 결과(`disposition`)는 이벤트와 함께 저장한다 (ERD 4.4). 같은 `external_id`가 다시 오면 저장된 결과를 그대로 돌려준다.
- **처리 순서 (구현, 2026-11-05):** ① 같은 `external_id`가 있으면 200과 처음 결과 ② `level`이 `CRITICAL`이 아니면 `NO_TASK` ③ 그 설비에 `cleared_at`이 없는 `TASK_CREATED` 이벤트가 있으면 `SUPPRESSED` ④ 작업을 만들고(`TASK_CREATED`), 끝나지 않은 작업이 있으면 `EQUIPMENT_BUSY`.
- **반복 출동 방지:** 끝나지 않은 작업의 중복 방지는 작업이 끝나면 풀린다. 오탐 뒤에도 이상 신호가 계속 오면 로봇이 다시 출동하므로, 같은 이상 구간이면 `SUPPRESSED`로 받는다. 구간이 끝난 것(`cleared_at`)은 서버가 정상 단계 샘플로 판단한다 (6.4, ERD E-3).
- `Authorization: Bearer <장치 키>`가 필요하고 `equipment_id`가 키에 묶인 설비여야 한다 (9.2). 없는 설비 404, 꺼진 설비 409 `EQUIPMENT_INACTIVE`, 다른 설비의 이벤트와 `external_id`가 같으면 409 `EXTERNAL_ID_CONFLICT`.
- 새로 받으면 커밋된 뒤 관제 화면에 `anomaly.created`(10.2)를 보낸다.

### 7.2 `GET /api/anomaly-events` (구현, -102)

쿼리: `equipment_id`, `from`(감지 시각 이상), `to`(감지 시각 미만), `page`, `size`. 목록 형식은 2.4이고 감지 시각이 늦은 것부터다. 항목은 7.1 요청 필드에 `id`, `received_at`, `disposition`, `cleared_at`, `task_id`를 더한 것이다. `task_id`는 이 이벤트로 만든 작업이고, 저장하지 않고 작업 쪽 연결로 찾는다.

```json
{
  "items": [
    {
      "id": 41, "external_id": "0a7e9c41-…", "equipment_id": "eq-lin-01",
      "detected_at": "2026-10-21T10:40:41.500+09:00", "level": "CRITICAL", "source": "REAL",
      "detail": { "anomaly_score": 26.3108, "…": "7.1과 같음" },
      "received_at": "2026-10-21T10:40:41.620+09:00", "disposition": "TASK_CREATED",
      "cleared_at": null, "task_id": 17
    }
  ],
  "page": 0, "size": 20, "total": 1
}
```

## 8. 로봇

### 8.1 `GET /api/robots/{robotId}` — 현재 상태 (구현, -137)

FR-21 "로봇 상태·위치". 서버 메모리의 최신 로봇 `state`(통신 규격 4.2)에 연결 상태(4.1)를 더한다. 실시간 갱신은 10장의 `robot.status`로 받는다.

```json
{
  "robot_id": "mm-01",
  "connected": true,
  "last_seen_at": "2026-10-29T10:40:42.950+09:00",
  "mode": "AUTO",
  "task_id": 17,
  "order_id": "ord-17-1",
  "order_state": "RUNNING",
  "step_seq": 2,
  "step": "DOCK",
  "pose": { "x": 1.25, "y": -0.40, "theta": 1.571 },
  "bit_id": "SKT8",
  "battery": [ { "pack": "base", "percent": 76 } ],
  "errors": []
}
```

- 값은 통신 규격 v0.2의 `state`를 snake_case로 옮긴 것이다. `mode`는 통신 규격 5.3, `order_state`는 5.4다.
- `task_id`는 서버가 `order_id`로 찾아 붙인다.

연결된 적이 없으면 `connected: false`이고, 나머지는 `null`이다.

- `connected`는 로봇이 보낸 마지막 `connection`이 `ONLINE`인지다. `OFFLINE`·`CONNECTIONBROKEN`이면 `false`이고, 마지막 `state` 값은 그대로 보인다.
- `last_seen_at`은 그 로봇의 메시지(`connection`·`state`·`event`, 받아서 관제에 넘긴 `telemetry`)를 서버가 마지막으로 받은 시각이다. 서버가 다시 구독해서 retain된 값을 받은 것은 넣지 않는다 (서버가 재시작해도 오래전에 끊긴 로봇이 방금 본 것처럼 보이지 않게).
- 로봇 등록(-95) 전까지는 설정의 로봇(`ROBOT_ID`, 기본 `mm-01`, [통신 규격](robot-server-protocol.md) 7장)만 알고, 나머지는 404 `ROBOT_NOT_FOUND`다.

### 8.2 `GET /api/robots/{robotId}/busy` — 작업 중인지 (구현)

배포 파이프라인이 로봇이 작업 중이면 배포를 미루는 데 쓴다 (-29). RUNNING이나 HALTED 작업이 있으면 작업 중이다.

```json
{ "robot_id": "mm-01", "busy": true, "task_id": 17, "task_status": "RUNNING" }
```

- 작업 중이 아니면 `busy: false`, `task_id`·`task_status`는 `null`이다.
- 로봇 등록(-95) 전까지는 설정의 로봇(`ROBOT_ID`, 기본 `mm-01`, [통신 규격](robot-server-protocol.md) 7장)만 알고, 나머지는 404 `ROBOT_NOT_FOUND`다.

### 8.3 `GET /api/robots/{robotId}/events` — 연결·정지 기록 (구현, -98 2차)

로봇이 연결되고 끊긴 기록과 로봇이 알린 정지·고장이다 ([ERD](erd.md) 5.2 `robot_event`). 작업과 상관없이 남는다. 작업이 없을 때나 이미 멈춘 작업에 들어온 정지도 남는다 ([task-state.md](task-state.md) 9장 3번).

쿼리: `from`, `to`, `page`, `size`

- `from`, `to`: 일어난 시각(`occurred_at`)이 `from` 이상, `to` 미만. 형식은 4.3 작업 목록과 같다 (오프셋이 있는 ISO-8601, `+`는 `%2B`).
- 최신순(`occurred_at` 내림차순)이다. `page`·`size`는 2.4.
- 모르는 로봇이면 404 `ROBOT_NOT_FOUND` (8.2와 같다).

```json
{
  "items": [
    { "id": 9, "type": "STOP_ENTERED", "task_id": 17, "occurred_at": "…", "received_at": "…", "detail": "SERVER" }
  ],
  "page": 0, "size": 20, "total": 1
}
```

- `task_id`: 이벤트에 지시(`orderId`)가 있으면 그 지시의 작업이다. 재연결 뒤 쌓였다가 늦게 온 이벤트도 그 작업에 붙는다. 지시가 없으면(연결 기록, 작업 밖 정지·고장) 서버가 받은 때 그 로봇이 맡고 있던 작업(RUNNING·HALTED)이고, 없으면 `null`이다 (2026-11-03 결정).
- `occurred_at`: 로봇이 보낸 시각(`connection`·`event`의 `ts`)이다. Last Will(`CONNECTIONBROKEN`)이거나 `ts`가 없으면 서버가 받은 시각이다. `received_at`은 서버가 받은 시각이다.
- `detail`은 500자에서 자른다.

`type`과 기록하는 때 (통신 규격 v0.2)

| `type` | 기록하는 때 | `detail` |
| --- | --- | --- |
| `CONNECTED` | 로봇 `connection`이 `ONLINE`일 때 (통신 규격 4.1) | `ONLINE` |
| `DISCONNECTED` | 로봇 `connection`이 `OFFLINE`이거나 `CONNECTIONBROKEN`(Last Will)일 때 | 받은 값 |
| `LINK_LOST` | 로봇 끊김이 5~10초 이어져 서버가 작업을 멈출 때 (2026-11-13 PM, 통신 규격 6.3). **구현 전**이라 아직 남기지 않는다 | |
| `STOP_ENTERED`, `STOP_CLEARED` | 로봇 `event`의 `STOP_ENTERED`·`STOP_CLEARED` | `source` (`SERVER`·`LOCAL`) |
| `FAULT` | 로봇 `event`의 `FAULT` | `{level} {code}: {detail}` (예: `FATAL GRIPPER_FAULT: 그리퍼 응답 없음`) |

- 같은 이벤트가 다시 와도(`eventId`) 한 번만 남는다 (통신 규격 6.2).
- 관제 실시간 메시지는 따로 없다. 연결은 `robot.link`로 알린다. 정지(`robot.stop`)는 구현하지 않았다: 관제 정지 버튼은 만들지 않고(2026-11-13 PM), 로봇이 스스로 `STOP`에 들어가면 화면에 알리고 운영자가 재개·종료를 고르기로 했다 (2026-11-13 PM, 구현 전, A-22).

- 로봇 끊김이 5~10초 이어지면 서버가 작업을 HALTED(`LINK_LOST`)로 바꾸고 관제에 '로봇 끊김'으로 표시한다 (2026-11-13 PM, 통신 규격 6.3. **구현 전**). 다시 연결돼도 스스로 이어 가지 않고 운영자가 재개한다 (4.6). 구현 전까지 `CONNECTED`·`DISCONNECTED`는 기록과 관제 표시에만 쓴다.
- 연결 기록의 출처를 EMQX 시스템 토픽에서 로봇의 `connection` 토픽으로 바꿨다 (A-17, 2026-10-29 정함). 백엔드 계정에 시스템 토픽 구독 권한이 필요 없다.
- `connection`은 retain이라 서버가 다시 붙으면 같은 값을 또 받는다. 그 로봇의 마지막 `CONNECTED`·`DISCONNECTED` 기록과 같으면 남기지 않는다.
- Last Will(`CONNECTIONBROKEN`)은 로봇이 접속할 때 미리 맡겨 둔 메시지라 `ts`가 접속한 때다. 이때 `occurred_at`은 서버가 받은 시각으로 둔다.
- 개정 E에는 하드웨어 비상정지가 없어 `ESTOP_*`을 뺐다. 하드웨어 비상정지는 두지 않기로 했다 (요구사항 FR-26, 2026-11-10).

### 8.4 `GET /api/robots/{robotId}/video` — 카메라 영상 (구현, -101)

NFR-06 "MJPEG 스트림, 640×480·10fps". 화면은 두 카메라를 함께 보거나 하나씩 보고, 이 API가 `VIDEO_BUSY`(동시 4개)로 거절하면 하나씩 보기로 바꾼다 (2026-11-13 변경, -115). 2026-11-05 정함 (박민영): 서버가 로봇의 `web_video_server`(HTTP MJPEG, 통신 규격 7장·개정 E)에 붙어 그대로 넘긴다.

| 쿼리 | 설명 |
| --- | --- |
| `camera` | `front`(머리 C920, 기본) 또는 `wrist`(손목 D405). 대소문자를 가리지 않는다 |

- 응답은 로봇이 준 `multipart/x-mixed-replace; boundary=…` (MJPEG) 그대로다. 관제 화면은 `<img src="/api/robots/mm-01/video?camera=wrist">`로 바로 띄운다. 운영자 세션 쿠키가 필요하다.
- 보는 카메라를 바꿀 때는 `camera`만 바꾼 주소로 다시 연다. 카메라 전환 API는 두지 않는다 (8.5).
- 서버는 받은 바이트를 그대로 넘기고 저장하지 않는다. 화면이 닫히면 로봇 연결도 닫고, 로봇 연결이 끝나면 응답도 끝난다. 화면은 10장의 `robot.link`로 '연결 끊김'을 보이고 다시 연다.
- 서버 설정 (`.env`): `ROBOT_VIDEO_URL`(로봇 `web_video_server` 주소, 예 `http://100.x.y.z:8080`), `ROBOT_VIDEO_FRONT_TOPIC`(C920 토픽, 정해지면). 손목은 `/wrist/color/image_raw`. 서버가 로봇에 `/stream?topic=…&type=mjpeg&width=640&height=480&quality=70`으로 요청한다.
  - `ROBOT_VIDEO_TYPE=ros_compressed`면 `/stream?topic=…&type=ros_compressed`로 요청한다 (기본 `mjpeg`). 로봇이 영상을 다시 압축하지 않고 카메라 노드가 낸 JPEG(`{토픽}/compressed`, 녹화와 같은 것)를 그대로 넘겨 Pi CPU를 아낀다. 응답 형식(multipart JPEG)은 같고, 크기·품질은 카메라 노드 설정(640×480)을 따른다. 압축 토픽이 없는 시뮬레이션은 `mjpeg`.
- **서버가 로봇 주소에 닿아야 한다.** EC2는 로봇이 있는 망에 직접 닿지 못하므로 Tailscale이나 시연장 로컬 서버가 필요하다 (통신 규격 D-15).
- 화면 하나가 로봇 연결 하나를 쓴다. 로봇(Pi) 부하를 막으려고 동시에 4개까지만 연다.

| 결과 | 언제 |
| --- | --- |
| `200` MJPEG | 로봇에 붙음 |
| 400 `INVALID_REQUEST` | `camera`가 `front`·`wrist`가 아님 |
| 401 | 로그인하지 않음 |
| 404 `ROBOT_NOT_FOUND` | 모르는 로봇 |
| 503 `VIDEO_NOT_CONFIGURED` | `ROBOT_VIDEO_URL`이 비었거나 그 카메라의 토픽이 없음 |
| 503 `VIDEO_UNREACHABLE` | 로봇에 붙지 못함(3초), 로봇이 오류를 줌 (그 토픽이 없음 등) |
| 503 `VIDEO_BUSY` | 동시에 연 영상이 4개 |

### 8.5 영상 올리기, `POST /api/robots/{robotId}/camera` (확정 필요)

**영상 올리기 (로봇 → 서버)**

NFR-06 ③: 영상은 상태·명령과 다른 연결로 보낸다. ~~BE 안은 `wss://<서버>/ws/robots/{robotId}/video`에 JPEG 프레임을 바이너리 메시지로 보내는 것이다.~~ **2026-11-05: 로봇이 올리지 않고 서버가 로봇 `web_video_server`에서 가져오기로 했다 (8.4).** 로봇 쪽 작업은 없다.

**카메라 바꾸기 (`POST /api/robots/{robotId}/camera`)**

NFR-06 ④: 기본은 C920, 작업 중에는 D405로 바꿔 볼 수 있다.

요청

```json
{ "camera": "WRIST" }
```

| 값 | 카메라 |
| --- | --- |
| `FRONT` | C920 |
| `WRIST` | D405 |

- 이름은 -82의 예(`front`, `wrist`)를 따랐다. **AI·RS 확인 필요.**
- 통신 규격 v0.2에서 카메라 전환 메시지는 두지 않기로 했다 (BE 안, 통신 규격 7장). 개정 E는 머리·손목 영상을 `web_video_server`(HTTP MJPEG)로 따로 내보내므로, 화면은 보는 카메라의 영상 주소만 바꾸면 된다. 그러면 이 API는 필요 없다. 8.4의 영상 중계 방식과 함께 영상 담당이 정한다. 배포 위치(통신 규격 D-15)에 따라 관제 화면이 로봇 영상에 바로 붙을 수 있는지가 달라진다.
- ~~응답 `202 Accepted`.~~ **2026-11-05 없앰:** 8.4의 `camera` 쿼리로 대신한다.

### 8.6 원격 조작 — `POST`·`DELETE /api/robots/{robotId}/teleop`, `POST .../teleop/locate` (구현, -207)

[원격 조작 규격](teleop-protocol.md) 7장. 화면은 브로커에 붙지 않고 이 API와 10.4 WebSocket만 쓴다. 운영자 세션 쿠키와 CSRF가 필요하다 (다른 POST와 같다). 누가 할 수 있는지(T-6)는 미정이라 지금은 로그인한 운영자 모두.

**`POST /api/robots/{robotId}/teleop`** — 세션 시작. 서버가 `teleopStart`(`params.sessionId`)를 보내고 로봇의 `actionStates`를 8초까지 기다린다 (실물 첫 시작 때 팔 토크를 켠다).

```json
{ "session_id": "tp-1792022600000" }
```

| 결과 | 언제 |
| --- | --- |
| `201` `{ "session_id": "tp-…" }` | 로봇이 받아들임 (`FINISHED`) |
| 400 `INVALID_REQUEST` | `session_id`가 비었거나 64자 넘음, `[A-Za-z0-9_-]` 밖의 글자 |
| 404 `ROBOT_NOT_FOUND` | 모르는 로봇 |
| 409 `ROBOT_OFFLINE` | 로봇이 연결되어 있지 않음 |
| 409 `ROBOT_BUSY` | 진행 중인 작업이 있음 |
| 409 `TELEOP_ACTIVE` | 다른 세션이 열려 있음 (같은 `session_id`면 201로 다시 답한다) |
| 409 `TELEOP_REJECTED` | 로봇이 거절함. 응답에 `reason`(로봇 사유: `NOT_IDLE`, `DRIVER_NOT_READY`, `ARM_POWER_FAILED` 등)을 더 싣는다 |
| 504 `ROBOT_NO_RESPONSE` | 8초 안에 답이 없음 |

**`DELETE /api/robots/{robotId}/teleop`** — 세션 끝. 열린 세션이 있으면 `teleopEnd`를 보내고 5초까지 기다린다. 열린 세션이 없어도 `204`다. 로봇이 답하지 않아도 서버는 세션을 닫고 `204`다 (로봇은 명령이 끊겨 스스로 멈추고 `T_session` 뒤 세션을 끝낸다).

**`POST /api/robots/{robotId}/teleop/locate`** — 손목 영상 화소 → 점 (규격 4.6). 팔은 움직이지 않고 세션이 없어도 된다.

```json
{ "u": 320.0, "v": 240.0 }
```

| 결과 | 언제 |
| --- | --- |
| `200` | 로봇 답 그대로: `{ "ok", "reason", "point": {"x","y","z"} 또는 null, "distance" 또는 null, "reachable", "unreachable", "goal" 또는 null }` |
| 400 `INVALID_REQUEST` | `u`·`v`가 없거나 숫자가 아님 |
| 409 `ROBOT_OFFLINE` | 로봇이 연결되어 있지 않음 |
| 504 `ROBOT_NO_RESPONSE` | 2초 안에 답이 없음 |

## 9. 인증

-95. 운영자 인증 방식(세션 쿠키, 9.1)과 Spring Security 추가는 정했다 (A-1, 2026-10-23). 로그인을 아이디·비밀번호 대신 GitLab으로 하는 안(A-20)은 BE 확인이 필요하다. 장치 키(9.2)와 로봇 계정의 토픽 권한(9.3)은 BE 제안이다.

### 9.1 운영자: GitLab 로그인과 세션 쿠키 (구현, -95)

운영자는 GitLab 계정으로 로그인한다 (OAuth 2.0 Authorization Code, A-20). 관제 화면과 API가 같은 도메인(Caddy)이라, 브라우저 저장소에 토큰을 두지 않고 HttpOnly 세션 쿠키를 쓴다. WebSocket도 같은 쿠키로 인증한다. 서버는 GitLab 토큰을 로그인할 때 사용자 정보를 읽는 데만 쓰고 저장하지 않는다.

| 엔드포인트 | 요청 | 응답 |
| --- | --- | --- |
| `GET /api/auth/oauth2/authorization/gitlab` | 화면이 이 주소로 이동한다 (`fetch`가 아니라 페이지 이동) | `302` → GitLab 동의 화면 |
| `GET /api/auth/oauth2/code/gitlab` | GitLab이 돌려보낸다 | 성공: 세션 쿠키 설정, `302` → `AUTH_SUCCESS_URL`(기본 `/`). 실패: `302` → `AUTH_FAILURE_URL`(기본 `/login`)에 `?error=<이유>` |
| `POST /api/auth/logout` | 없음 | `204`. 세션을 끊는다 |
| `GET /api/auth/me` | 없음 | `200 { "id": 1, "gitlab_username": "operator1", "display_name": "운영자1", "role": "OPERATOR" }`, 로그인 전이면 401 |
| `POST /api/auth/dev-login` | `{ "gitlab_username": "operator1" }` | 로컬 개발·테스트 전용 (아래). `200`, 세션 쿠키 설정, 본문은 `me`. 없거나 꺼진 계정은 401 |

로그인 실패 때 `error` 값

| 값 | 뜻 |
| --- | --- |
| `NOT_REGISTERED` | 등록되지 않은 GitLab 계정 |
| `ACCOUNT_DISABLED` | 꺼진 계정 |
| `GITLAB_ERROR` | 사용자가 동의를 거절했거나 GitLab과 주고받다 실패했다 |

- 누가: 관리자가 9.4로 등록한 GitLab 계정만 로그인한다. GitLab 계정은 누구나 만들 수 있으므로 처음 로그인할 때 계정을 자동으로 만들지 않는다.
- 첫 로그인 때 GitLab 사용자 번호(`id`)를 계정에 묶고, 그 뒤로는 번호로 찾는다. GitLab에서 username을 바꿔도 같은 계정으로 로그인하고, 저장된 username도 따라 바꾼다 (다른 계정이 그 username을 쓰고 있으면 그대로 둔다). 번호가 묶인 계정의 username을 다른 GitLab 사용자가 가져가도 그 계정으로는 로그인할 수 없다.
- GitLab에는 `read_user` 권한만 요청한다.
- 쿠키: 세션 쿠키(`A201_SESSION`)는 `HttpOnly`, `Secure`, `SameSite=Lax`. GitLab에서 돌아오는 요청은 다른 사이트에서 오는 이동이라 `Strict`면 쿠키가 붙지 않아 로그인을 끝낼 수 없다.
- CSRF: 응답마다 `XSRF-TOKEN` 쿠키(HttpOnly 아님)를 준다. 상태를 바꾸는 요청(`POST`, `PUT`, `PATCH`, `DELETE`)은 그 값을 `X-XSRF-TOKEN` 헤더에 넣는다. 없거나 틀리면 403 `FORBIDDEN`이다. `dev-login`만 검사하지 않는다.
- 로그인하지 않았거나 세션이 끝났으면 401 `UNAUTHENTICATED`, 역할이 모자라면 403 `FORBIDDEN`이다 (2.3 형식).
- 역할: `OPERATOR`, `ADMIN`. `ADMIN`은 운영자가 할 수 있는 것에 설비 관리(6.3)와 계정 관리(9.4)를 더한다 (C-2, A-18, 3장 권한 열).
- 역할과 사용 여부는 요청마다 DB에서 다시 읽는다. 관리자가 계정을 끄면 남아 있던 세션은 다음 요청에서 끊기고(401), 역할을 바꾸면 다음 요청부터 바뀐다.
- 처음 쓸 관리자: 서버가 뜰 때 활성 `ADMIN`이 하나도 없으면 `.env`의 `INITIAL_ADMIN_GITLAB_USERNAME`으로 `ADMIN` 계정을 만든다. 같은 username 계정이 있으면 그 계정을 `ADMIN`으로 바꾸고 켠다. 활성 `ADMIN`이 있으면 아무것도 하지 않는다 (A-18, A-20).
- 세션은 서버 메모리에 둔다 (C-3 가 안). 배포로 서버가 재시작되면 다시 로그인한다.
- 인증 없이 받는 것: `/health`, 위 로그인 경로, `GET /api/robots/{robotId}/busy`(배포. 장치 키 9.2가 생기면 막는다).
- 로컬 개발·테스트: `AUTH_DEV_LOGIN=true`일 때만 `POST /api/auth/dev-login`을 쓸 수 있다. 등록된 활성 계정의 username만 받고 GitLab 없이 그 계정으로 로그인한다. 운영·dev 서버에서는 켜지 않는다.
- GitLab 설정(서버 `.env`): `GITLAB_CLIENT_ID`, `GITLAB_CLIENT_SECRET`, `GITLAB_REDIRECT_URI`. 애플리케이션은 GitLab 사용자 설정의 Applications에서 `read_user`로 만들고, Redirect URI에 운영 `https://example.com/api/auth/oauth2/code/gitlab`, dev `https://example.com/dev/api/auth/oauth2/code/gitlab`을 적는다. `GITLAB_CLIENT_ID`가 비어 있으면 GitLab 로그인 경로를 쓸 수 없다.
- dev 서버는 운영과 같은 도메인의 `/dev` 아래에 있다. 두 환경의 쿠키가 섞이지 않게 dev는 `AUTH_COOKIE_PATH=/dev`, `SESSION_COOKIE_NAME`을 다른 이름으로 둔다.

### 9.2 장치: 장치 키

설비 데이터 쪽과 배포 파이프라인은 `Authorization: Bearer <장치 키>`를 보낸다.

- 키는 장치별로 따로 두고 `.env`로 관리한다 (-29). 서버는 해시만 비교한다.
- **설비 장치 (구현, -100):** 서버 `.env`의 `EQUIPMENT_DEVICE_KEYS`에 `설비ID:키의 SHA-256(16진수),…`를 적는다. 키 원문은 게이트웨이의 `GATEWAY_DEVICE_KEY`에만 둔다. 키 하나에 설비 하나가 묶이고, 그 설비의 6.4·7.1만 부를 수 있다. 형식이 틀리면 서버가 뜨지 않는다.
  - 키 만들기 `openssl rand -hex 32`, 해시 `printf '%s' "키" | sha256sum`.
  - 요청마다 확인하고 세션을 만들지 않는다. CSRF 토큰은 보지 않는다.
  - 운영자 세션으로는 6.4·7.1을 부를 수 없다 (403).
- 키마다 쓸 수 있는 엔드포인트를 정한다.
  - 설비 장치: 6.4, 7.1
  - 배포: 8.2

### 9.3 로봇: 브로커 계정

로봇은 백엔드가 아니라 EMQX 브로커에 MQTT 사용자 이름·비밀번호로 접속한다 (통신 규격 7장, 2.1). 인증은 브로커가 하고, 9.1·9.2의 Spring Security 인증은 로봇에 쓰지 않는다.

| 계정 | 쓰는 쪽 | 접속 | 쓸 수 있는 토픽 (BE 제안, 통신 규격 3장) |
| --- | --- | --- | --- |
| 로봇별 계정. 사용자 이름은 로봇 ID(`mm-01`) | 로봇 | `wss://<서버>/mqtt` (443) | 발행 `mm/v1/{자기 robotId}/connection`·`state`·`event`·`telemetry/#`. 구독 `mm/v1/{자기 robotId}/order`·`instantActions`·`teleop`·`teleop/locate`, `mm/v1/server/connection`, `mm/v1/equipment/+/state` |
| 백엔드 계정 1개 | Spring | 서버 안 `tcp :1883` | 구독 `mm/v1/+/connection`·`state`·`event`·`telemetry/#`. 발행 `mm/v1/+/order`·`instantActions`·`teleop`·`teleop/locate`, `mm/v1/server/connection`. 클라이언트 ID 두 개(`backend-{환경}`, `backend-{환경}-telemetry`)로 붙는다 (2.1). 설비 토픽은 아래 행 |
| 설비별 계정. 사용자 이름은 설비 ID(`eq-lin-01`) | 설비 게이트웨이 | `wss://<서버>/mqtt` (443) | 발행 `mm/v1/equipment/{자기 equipmentId}/connection`·`state`·`event`. 구독 `mm/v1/equipment/{자기 equipmentId}/cmd`. 백엔드는 `mm/v1/equipment/+/connection`·`state`·`event`를 구독하고 `mm/v1/equipment/+/cmd`에 발행한다 ([설비 통신 규격](equipment-protocol.md) 7장, 제안) |

- 토픽 권한은 브로커(EMQX ACL)에서 막고, 표에 없는 것은 모두 거부한다. 로봇 계정은 `order`·`instantActions`에 발행할 수 없으므로, 로봇 하나의 비밀번호가 새도 서버 명령을 흉내 내거나 다른 로봇의 토픽을 볼 수 없다.
- 백엔드는 메시지를 보낸 로봇을 토픽의 `{robotId}`로 안다. 브로커가 사용자 이름과 토픽이 맞는지 확인하므로 백엔드가 따로 인증하지 않는다.
- 설비 게이트웨이 계정과 설비 토픽 권한은 설비 통신 규격 7장대로 브로커에 넣었다 (인프라 -29). 설비 계정 이름은 `eq-`로 시작해야 한다.
- 비밀번호는 로봇별로 따로 두고 `.env`로 관리한다 (-29). 백엔드 계정도 같다.
- 계정은 EMQX에 두고 백엔드 DB에는 두지 않는다 (A-15, 2026-10-23, 인프라 -29 확인 필요). 백엔드가 재시작되어도 로봇 접속에는 영향이 없다. 로봇을 더하거나 비밀번호를 바꿀 때는 EMQX 설정을 바꾼다.

### 9.4 계정 관리 (관리자, -95)

운영자 계정은 관리자가 GitLab username으로 등록한다 (A-18, A-20). 비밀번호는 없다.

| 엔드포인트 | 요청 | 응답 |
| --- | --- | --- |
| `GET /api/users` | 없음 | `200 { "items": [ { "id", "gitlab_username", "display_name", "role", "enabled", "gitlab_linked", "created_at" } ] }` |
| `POST /api/users` | `{ "gitlab_username", "display_name", "role" }` | `201`, `Location: /api/users/{userId}`, 본문은 목록 항목과 같음 |
| `PATCH /api/users/{userId}` | `display_name`, `role`, `enabled` 중 바꿀 것 | `200`, 본문은 목록 항목과 같음 |

- `gitlab_username`은 앞뒤 공백을 지우고 소문자로 바꾼다. 영문·숫자·`.`·`-`·`_`, 255자 이하만 받는다 (GitLab username 규칙). 바꿀 수 없다. 잘못 등록했으면 끄고 새로 등록한다.
- `display_name`은 50자 이하, `role`은 `OPERATOR`·`ADMIN`이다. `PATCH`에서 빠지거나 `null`인 값은 바꾸지 않는다.
- `gitlab_linked`는 그 계정으로 한 번이라도 로그인해 GitLab 사용자 번호가 묶였는지다 (9.1).
- 계정은 지우지 않고 `enabled: false`로 끈다. 운영자 조작 기록(`operator_action.user_id`)이 계정을 가리키기 때문이다. 끈 계정은 로그인할 수 없고, 남아 있던 세션도 끊는다 (9.1).
- 마지막 남은 활성 `ADMIN`을 끄거나 `OPERATOR`로 바꾸면 409 `LAST_ADMIN`이다. 같은 `gitlab_username`이 있으면 409 `GITLAB_USERNAME_TAKEN`, 없는 계정은 404 `USER_NOT_FOUND`다.
- 비밀번호 바꾸기(`PUT /api/users/{userId}/password`)는 GitLab 로그인으로 바꾸면서 없앴다 (A-20).
- 목록은 계정 수가 적어 나눠 받지 않는다.

## 10. 관제 실시간 연결 (WebSocket)

-101, FE -113. `wss://<서버>/ws/control`. `spring-boot-starter-websocket`으로 만든다 (A-2, 2026-10-23). 서버 → 관제 화면 방향만 쓴다. 명령(중단·재개 등)은 HTTP API로 보낸다.

### 10.1 연결

- 9.1의 세션 쿠키로 인증한다. 로그인하지 않았으면 연결 요청(HTTP)이 401 `UNAUTHENTICATED`다 (구현, -95).
- 같은 출처(Caddy 뒤의 관제 화면)만 받는다. FE 개발 서버처럼 다른 출처는 `CONTROL_ALLOWED_ORIGINS`(쉼표로 구분, 패턴 가능. 예: `http://localhost:*`)에 적는다. 그 밖의 `Origin`은 403이다. `Origin` 헤더가 없으면 같은 출처로 본다.
- 연결되면 서버가 `hello`를 보낸다. 늘 첫 메시지이고, 화면이 `hello`를 받은 뒤에 생긴 메시지는 빠짐없이 간다.
- 서버의 전송 대기열(1000건)이 가득 차 있으면 새 연결을 `1013`(Try Again Later)으로 닫는다. 화면은 다른 끊김처럼 다시 연결한다.
- 관제 화면은 연결(재연결 포함) 직후 HTTP API로 현재 상태를 다시 읽는다. WebSocket은 지난 메시지를 다시 보내지 않는다.
  - `GET /api/robots/mm-01`
  - `GET /api/equipment`
  - `GET /api/tasks?status=PENDING,RUNNING,HALTED`
- 연결이 끊기면 화면에 '연결 끊김'과 마지막 갱신 시각을 표시하고 다시 연결한다 (NFR-06 ⑤).

### 10.2 메시지 형식

모든 메시지가 아래 바깥 형식을 쓴다. 통신 규격 v0.1의 형식을 가져온 것이고, v0.2의 로봇 메시지 형식과는 따로다 (관제 화면용이라 snake_case·KST 그대로).

```json
{ "v": 1, "type": "task.updated", "ts": "2026-10-21T10:40:43.000+09:00", "payload": { } }
```

| `type` | 언제 | `payload` | 근거 | 상태 |
| --- | --- | --- | --- | --- |
| `hello` | 연결 직후 | `{ "server_time": "…" }` | | **구현** |
| `robot.status` | 로봇 `state`를 받을 때 (1Hz와 변화 시). 서버가 다시 붙어 retain된 `state`를 다시 받을 때도 | 8.1과 같음 | NFR-06 ① | **구현** |
| `robot.telemetry` | 로봇 `telemetry/joints`·`base`·`bit`가 올 때. 로봇·종류마다 0.1초에 하나만 보내고 나머지는 버린다 (최대 초당 10회) | `{ "robot_id", "kind", "data" }`. `kind`는 `joints`·`base`·`bit`, `data`는 로봇이 보낸 JSON 그대로 (필드 이름도 camelCase 그대로, 필드는 HW -15) | FR-21, 관제 3D | **구현** |
| `robot.link` | 연결 상태(통신 규격 4.1)가 바뀔 때. retain으로 같은 값을 다시 받으면 보내지 않는다 | `{ "robot_id", "connected", "last_seen_at" }` | NFR-06 ⑤ | **구현** |
| `task.updated` | 작업을 만들거나 시작했을 때, 로봇 보고를 작업에 반영하거나 기록만 했을 때(멈춘 작업에 늦게 온 단계 보고도 진행 중인 단계를 바꾼다), 결과 확인(4.8)·점검 요청 처리(5.2)·운영자 조작(4.5~4.7)·정비 승인·거절(4.13)을 남겼을 때, 로봇이 `pause`를 받아들여 열린 시도를 닫았을 때(4.2), 끝 보고가 오지 않아 `order_result_overdue`를 켰을 때(4.2). 커밋된 뒤에 보내고, 롤백·충돌·무시한 보고는 보내지 않는다 | 4.3 목록 항목과 같음 | NFR-06 ① | **구현** |
| `operator_action.updated` | 중단·재개·종료 요청과 서버가 보낸 `pause`(4.5)의 결과가 정해졌을 때: 로봇 응답, 5초 응답 없음(서버가 브로커에 붙은 지 5초가 지났을 때만, 4.5), 보낼 것이 없음, `NO_ACK` 뒤 늦게 온 응답으로 고침. 커밋된 뒤에 보낸다 | `{ "operator_action_id", "task_id", "action", "source", "result", "reject_reason" }`. `source`: `OPERATOR`, `SERVER`. `result`: `ACCEPTED`, `REJECTED`, `NO_ACK`, `NOT_SENT` | FR-23 | **구현** (-98) |
| `equipment.vibration` | 진동 요약을 받을 때 (등속 구간마다) | `{ "equipment_id", "level", "measured_at", "samples" }`. 앞의 세 값은 6.1 `vibration`과 같은 값. `samples`는 이번에 받은 묶음(보통 `S_A`·`S_B`)이고 항목 모양은 6.5 `samples` 항목과 같다 | NFR-06 ①, FE -114 | **구현** (-100, -187) |
| `anomaly.created` | 이상 이벤트를 새로 받았을 때 (재전송은 보내지 않음). 커밋된 뒤에 보낸다 | 7.2 항목과 같음 | FR-02 | **구현** (-102) |
| `robot.stop` | 로봇 `STOP` 모드 진입·해제 (BE 제안, R-1) | `{ "robot_id", "stopped", "source", "occurred_at" }` | FR-26 | 구현 안 함. 구현 전. 관제 정지 버튼은 만들지 않는다. 로봇이 스스로 `STOP`에 들어가면 이 메시지로 알리고 운영자가 재개·종료를 고른다 (2026-11-13 PM, A-22) |

- 통신 규격 v0.2에는 진행률 메시지가 없어 `step.progress`를 뺐다. 단계 시작·종료는 `task.updated`로 알린다 (FR-18).
- 개정 E에는 하드웨어 비상정지가 없어 `robot.estop`을 `robot.stop`으로 바꿨다. 하드웨어 비상정지는 두지 않기로 했다 (요구사항 FR-26, 2026-11-10).

- 점검 요청은 따로 보내지 않는다. 작업이 ESCALATED로 끝나면 `task.updated`가 가고, 그것이 새 점검 요청이다 (5장).
- 상태가 바뀐 뒤 화면에 보일 때까지 1초 이내가 목표다 (NFR-06 ②).
- 메시지는 ack 없이 보내고, 화면은 같은 종류의 가장 최근 값만 쓴다. `task.updated`는 같은 내용이 두 번 갈 수 있다.
- 로봇은 지시를 끝냈는데 `ORDER_FINISHED`가 오지 않는 경우(통신 규격 6.4): 새 메시지 종류를 만들지 않고 작업의 `order_result_overdue`(4.2)를 켜서 `task.updated`와 작업 상세(4.2)·목록(4.3)에 싣는다 (2026-11-13 PM·FE 요청, **구현**). 새로 고쳐도 표시가 남고, 화면이 새 메시지 종류를 처리하지 않아도 된다. 서버가 로봇 `state`에서 지시가 끝난 것을 처음 본 뒤 10초가 지나도록 끝 보고가 오지 않으면 켜고, 끝 보고가 오면 끈다.
- `equipment.vibration`의 `samples`는 6.4로 받은 순서 그대로이고(한 번에 100개까지), 저장할 때 솎기 전 값이다. 재전송된 묶음도 그대로 실리므로 화면은 같은 `(sensor_id, measured_at)`를 한 점으로 본다. 끊긴 동안 빠진 점은 다시 연결한 뒤 6.5를 읽어 채운다 (10.1).

### 10.3 다른 기능이 보내는 법

진동·이상 이벤트(-100, -102)와 중단·재개 결과(-98)는 `ControlBroadcaster.send(type, payload)`(`backend/.../control`)를 부른다.

- `payload`는 HTTP 응답과 같은 규칙으로 JSON이 된다 (snake_case, 시각은 KST).
- 보낸 것을 기다리지 않고, 실패해도 예외를 내지 않는다. 실제 전송은 전용 스레드 하나가 순서대로 한다. 그래서 MQTT 콜백이나 트랜잭션 안에서 불러도 된다.
- 연결된 화면이 없으면 아무것도 하지 않는다. 보낼 내용을 만드는 데 DB를 읽어야 하면 `hasListeners()`를 먼저 본다.
- 화면 하나가 메시지 하나를 2초 안에 받지 못하면 그 연결만 닫는다. 보내지 못하고 쌓인 메시지가 1000개를 넘으면 새 메시지를 버린다.
- 트랜잭션 안에서 바뀐 것을 보낼 때는 커밋된 뒤에 보낸다 (`task.updated`는 `@TransactionalEventListener`).

### 10.4 원격 조작 연결 `/ws/teleop` (구현, -207)

`wss://<서버>/ws/teleop?robot_id=mm-01`. 인증·출처·`hello`는 10.1과 같다. 바깥 형식은 10.2와 같고 snake_case다. 화면 → 서버 방향도 쓴다.

화면 → 서버:

| `type` | `payload` | 서버 |
| --- | --- | --- |
| `teleop.command` | `{ "session_id", "space": "JOINT" 또는 "TCP" 또는 "POINT", "joint": {관절: 비율}, "tcp": {"x","y","z","pitch"}, "point": {"x","y","z"}, "speed", "spindle" }` (규격 4.2, 쓰지 않는 칸은 빼도 된다) | 이 연결에서 8.6으로 연 세션이고 값이 범위 안이면 `seq`·`ts`를 붙여 MQTT `teleop`으로 바로 보낸다 (QoS 0). 아니면 버린다. 15ms 안에 다시 온 명령도 버린다 (50Hz 초과). 스스로 반복하지 않는다 |

서버 → 화면:

| `type` | 언제 | `payload` |
| --- | --- | --- |
| `hello` | 연결 직후 | `{ "server_time": "…" }` |
| `teleop.state` | 로봇 `state`를 받을 때 (1Hz와 변화 시) | `{ "robot_id", "mode", "teleop": null 또는 {"session_id","last_seq","holding","armed","limited","reached"} }` (규격 4.3) |
| `teleop.aim` | 로봇 `telemetry/teleop/aim` (5Hz) | `{ "width", "height", "axis_u", "axis_v", "hit": null 또는 {"u","v","distance"} }` (규격 4.7) |
| `teleop.joints` | 로봇 `telemetry/joints` (10Hz) | `{ "names", "positions", "velocities" }` (규격 4.5) |

- 세션은 그 세션을 연 운영자가 처음 명령을 보낸 연결에 묶인다. 다른 연결(같은 운영자의 두 번째 창 포함)의 명령은 버린다.
- 값 확인: 비율은 -1 ~ 1, 관절은 1~4번 이름만, `spindle`은 -1·0·1. `POINT`는 `point`의 `x`·`y`·`z`가 모두 있고 각각 1 m 이하, `speed` 0 ~ 1이 있어야 한다. 빠진 관절·축은 0으로 채워 보낸다.
- 세션을 연 연결이 닫히면 서버가 바로 `teleopEnd`를 보낸다 (규격 7장). 다시 조작하려면 세션을 새로 연다.
- 로봇이 스스로 세션을 끝내면(명령 끊김·서버 끊김) `state`에서 그 세션이 사라진 것을 보고 서버도 세션을 지운다. 로봇 연결이 끊겨도 지운다.
- 화면은 누르는 동안 50ms마다 `teleop.command`를 보내고, 놓으면 모두 0인 명령을 한 번 보낸다. 창이 가려지거나 포커스를 잃으면 0을 보내고 멈춘다.

## 11. 화면별 사용

FE 이슈 제목 기준이다. FE 설명이 채워지면 맞춰 고친다.

| FE 이슈 | 쓰는 것 |
| --- | --- |
| -104 관제 화면 골격 (mock) | 이 문서의 응답 예시를 mock 데이터로 쓴다 |
| -113 실시간 연동 (설비·로봇·작업 상태) | 10장 WebSocket + 연결 직후 6.1, 8.1, 4.3 |
| -114 진동 그래프·주의/경고 표시 | 6.5, 10장 `equipment.vibration`, `anomaly.created` |
| -115 카메라 영상 화면 | 8.4, 8.5 |
| -116 중단·재개·종료 버튼 | 4.5, 4.6, 4.7, 10장 `operator_action.updated`. 관제 정지 버튼은 만들지 않는다 (2026-11-13 PM) |
| -117 원격 조작 콘솔 | 8.6, 8.4(손목·머리 영상), 10.4 (-207) |
| 작업 이력 화면 (FR-21 "이력") | 4.3, 4.2, 4.4 |
| 점검 요청 목록 (FR-04) | 4.3 (`status=ESCALATED&inspection=OPEN`), 5.2, 10장 `task.updated` |
| 정비 승인·거절 (개정 E 3-3) | 4.2·4.3의 `server_stage`·`approval`, 4.13, 10장 `task.updated`. **시연에는 넣지 않는다** (2026-11-13 PM, 서버 승인 설정을 끔) |
| 결과 확인 (FR-19) | 4.3 (`review=PENDING`), 4.8 |
| 설비·작업 부위 관리 (관리자, FE 이슈 없음) | 6.1, 6.2, 6.3 |
| 계정 관리 (관리자, FE 이슈 없음) | 9.4 |

## 12. 범위 밖

| 항목 | 이유 | 정하는 곳 |
| --- | --- | --- |
| 10회 검증 회차 | 둘지부터 팀 결정. 둔다면 작업에 라벨 칼럼 하나(ERD C-4 나 안)이고, 목록 필터(4.3 `trial_label`)만 더한다 | 팀 전체 |
| 설비 정지·재가동 명령 | 서버는 보내지 않는다. 설비를 멈추지 않고 돌아가는 채로 체결한다 (D-M1, A-11, [task-state.md](task-state.md) 7.2). 설비 `cmd` 형식은 설비 통신 규격이 정한다 | [MVP 시나리오](mvp-scenario.md) D-M1, [설비 통신 규격](equipment-protocol.md) |
| 수정 요청 봇 (`/bot`) | 별도 서비스 | 봇 담당 |
| 로봇 게이트웨이 메시지 | 통신 규격이 정한다 | -93 |

## 13. 결정 필요

| # | 내용 | 정하는 곳 | 영향 |
| --- | --- | --- | --- |
| A-3 | 진동 요약 형식, 센서 이름 | HW(-61), AI(-90) | 6.4, 6.5, `equipment.vibration`. 게이트웨이 제안(-127): `features` 키, `S_A`·`S_B`, 등속 구간마다 |
| A-4 | 이상 이벤트 형식, 단계 이름, 이벤트 ID 유무 | AI(-89) | 7장, 6.1 `vibration.level`. 게이트웨이 제안(-127): 게이트웨이가 판정, `NORMAL`·`WARNING`·`CRITICAL`, `external_id`는 UUID, `detail` 형식 |
| A-5 | 어느 단계에서 작업을 만들지 | AI(-89), BE(-102) | 7.1 `disposition`. **2026-11-05 구현: `CRITICAL`에서만 (게이트웨이 제안). AI 확인이 오면 바꾼다** |
| A-6 | 작업 생성 시점 (통신 규격 D-8) | PM | 7.1 |
| A-7 | 데이터 출처 값 이름 (NFR-04) | AI 데이터 담당 | 6.4, 7.1 `source`. 게이트웨이 제안(-127): `REAL`·`MOCK`·`SIM` |
| A-8 | 영상 올리기 경로. 카메라 전환 명령은 통신 규격 v0.2에서 두지 않기로 함 (8.5) | RS, 인프라, 영상 담당 | 8.4, 8.5. **2026-11-05 정함: 서버가 로봇 `web_video_server`를 중계, 카메라는 `camera` 쿼리 (박민영)** |
| A-9 | 카메라 이름 (`FRONT`, `WRIST`) | AI(-82), RS | 8.4 `camera` 값 `front`·`wrist`로 구현. C920 토픽은 RS가 정하면 `.env`에 넣는다 |
| A-10 | 원격 조작 콘솔 범위 | AI, RS, FE | 정함 (2026-11-17, -207): 서버를 거친다. 8.6, 10.4 |
| A-11 | 설비 정지·재가동을 서버가 명령하는지 | HW(-61) | 12장. 개정 E는 서버가 명령한다고 했지만, **2026-11-04 D-M1(권태혁)로 설비를 멈추지 않고 체결한다. 서버는 정비 앞뒤로 설비에 명령하지 않는다** ([task-state.md](task-state.md) 7.2). 명령 형식은 [설비 통신 규격](equipment-protocol.md) 4.4 (-127 제안) |
| A-12 | 정차 좌표를 서버가 관리할지 (통신 규격 D-3) | RS(-66) | 6.3 `stop_pose`. 통신 규격 v0.2에서 닫힘: 로봇 지도에 둔다 |
| A-19 | 정지 버튼(`stop`·`clearStop`)을 부르는 API, 작업마다 운영자 승인 API를 둘지 (통신 규격 R-1, R-3) | PM, HW | 4장, 8장. **승인은 2026-11-10 넣음** (4.13, -183, 설정으로 끈다). 시연·10회 측정은 승인을 끄고 한다 (2026-11-13 PM). **정지 버튼은 만들지 않는다 (2026-11-13 PM).** `stop`·`clearStop`을 부르는 API도 두지 않는다 |
| A-13 | 이상 이벤트를 이상 구간 단위로 보낼지, 구간이 끝난 것을 알려줄지, 같은 구간 재출동 대기 규칙 | AI(-89), BE(-102) | 7.1 `SUPPRESSED`, `cleared_at`. 게이트웨이 제안(-127): 이상 상태가 될 때 한 번 보내고, 끝난 것은 6.4 `level`로 서버가 판단. **2026-11-05 이대로 구현** |
| A-20 | 운영자 로그인을 아이디·비밀번호 대신 GitLab OAuth로. 등록된 계정만 로그인, 첫 관리자는 `.env`의 GitLab username, 로컬·테스트는 개발용 로그인 (2026-11-03 박민영 제안, -95에 구현) | BE(박윤진) | 9.1, 9.4, 2.3 `GITLAB_USERNAME_TAKEN`, ERD 5.3. A-18의 `.env` 비밀번호와 비밀번호 API를 없앤다 |
| A-14 | 진동 요약에 운전 조건(속도·방향·운전 여부)을 담을지 | HW(-61), AI(-90) | 6.4. 게이트웨이 제안(-127): `operating`(`shaft_rps`, `direction`)을 `features` 밖에. 운전 여부는 등속 구간에만 보내므로 따로 두지 않음 |
| A-22 | 2026-11-13 PM이 정한 화면 질문 두 가지를 어떻게 구현할지. ① 로봇 끊김 뒤 재연결 5회에도 붙지 않으면 '재연결 시도를 더 하겠습니까?' O/X (X면 종료 4.7). 5회를 무엇으로 셀지 (통신 규격 6.3 제안: 시간으로) ② 로봇이 스스로 `STOP`에 들어가면 알리고 재개·종료를 고름. 재개할 때 `STOP`을 푸는 방법 (통신 규격 4.5) | BE, FE, RS, HW | 4.6, 4.7, 10.2 `robot.link`·`robot.stop`. 구현 전 |
| A-21 | 지시는 끝났는데 끝 보고(`ORDER_FINISHED`)가 오지 않을 때 작업에 켜는 표시 필드: 이름, 켜는 시간(5~10초 사이), 끄는 조건 | BE(박윤진) | **정함·구현 (2026-11-13 박윤진)**: `order_result_overdue`(참/거짓). 서버가 로봇 `state`에서 지시가 끝난 것을 처음 본 뒤 10초(1초마다 확인하므로 10~11초 뒤에 켜진다). 끝 보고가 오거나, 그 지시를 `LOST`로 끝내거나, 작업이 끝나면 꺼진다 (4.2, 4.3, 10.2 `task.updated`) |

**선택지 (ERD 11장)**

| # | 내용 | 추천 (BE 의견) | API에 미치는 영향 |
| --- | --- | --- | --- |
| C-4 | 검증 회차 표시 (팀) | 팀이 정함 | 나 안이면 4.3에 `trial_label` 필터 |

**정한 것 (2026-10-23, 박윤진)**

새 라이브러리(A-1, A-2, A-16)는 이때 사람 확인을 받았다.

| # | 내용 | 결정 | 반영 | 남은 확인 |
| --- | --- | --- | --- | --- |
| A-1 | 운영자 인증 방식 | 세션 쿠키 + Spring Security | 9.1 | |
| A-2 | 관제 실시간 연결 | WebSocket (`spring-boot-starter-websocket`) | 10장 | |
| A-15 | 로봇·백엔드 브로커 계정 저장 위치 | EMQX에 둔다. 비밀번호는 `.env` | 9.3 | 인프라(-29) |
| A-16 | 백엔드 MQTT 클라이언트 | Spring Integration MQTT + Paho v5 클라이언트 | 2.1 | |
| A-17 | 로봇 연결·끊김 기록 | 작업 정지는 하트비트(통신 규격 v0.1 7.2), 연결 기록은 EMQX 접속 이벤트. **2026-10-29 개정 E에 맞춰 다시 정함**: 연결 기록은 로봇 `connection` 토픽(통신 규격 v0.2 4.1). 작업 정지 기준은 2026-11-13 PM이 정함: 로봇 끊김이 5~10초 이어지면 HALTED(`LINK_LOST`), 구현 전 (8.3) | 8.3 | RS(-63) `connection` 발행·값(통신 규격 D-10) |
| C-1 | 진동 기록 보관 | 나 안: 정상 단계는 10초에 1개, 주의·경고는 모두 저장, 지우지 않음 | 6.4, 6.5 | 단계 이름(AI -89·-90) |
| C-2 | 설비·로봇 등록 | 나 안: 설비와 작업 부위는 관리 API(`ADMIN`), 로봇은 초기 데이터 | 6.3, 9.1 | FE 설비·부위 관리 화면 |
| C-3 | 로그인 세션 저장 | 가 안: 서버 메모리 | 9.1 | |
| A-18 | 운영자·관리자 계정 만들기 | 서버가 뜰 때 `.env` 값으로 관리자 1명을 만들고, 운영자는 관리자가 계정 관리 API로 만든다. **A-20 안: `.env` 값은 GitLab username, 계정 관리 API는 GitLab username 등록** | 9.1, 9.4 | FE 계정 관리 화면, A-20 BE 확인 |

## 14. 구현과 맞출 것

2026-10-21에 구현된 API를 직접 호출해 확인했다. 맞출 것이 하나 있었고 같은 날 고쳤다.

| 요청 | 고치기 전 | 지금 (2026-10-21, -96) |
| --- | --- | --- |
| `POST /api/tasks` `{"equipment_id":" "}` | 400 `application/json` `{"timestamp":"…Z","status":400,"error":"Bad Request","path":"/api/tasks"}`. 이유가 없고 시각이 UTC | 400 `application/problem+json`, `code: INVALID_REQUEST`, `detail: "equipment_id: …"` |
| `POST /api/tasks` (잘못된 JSON) | 위와 같음 | 400 `INVALID_REQUEST` |
| `GET /api/tasks/abc` | 위와 같음 | 400 `INVALID_REQUEST`, `detail`에 `task_id` |
| `POST /api/tasks` `{"equipment_id":"eq/01"}` | 400 Problem Details, `code` 없음 | 400 `INVALID_EQUIPMENT_ID` |
| `GET /api/tasks/999999` | 404 Problem Details, `code` 없음 | 404 `TASK_NOT_FOUND` |

- 처리 위치: `backend/src/main/java/com/a201/backend/web/ApiExceptionHandler.java`, 값 목록은 `ErrorCode.java`
- 확인: `ApiErrorTests`(실제 HTTP), `ApiExceptionHandlerTest`

남은 것: 서블릿 바깥(Tomcat 단계)에서 나는 오류는 Spring Boot 기본 `/error` 형식으로 나갈 수 있다. 인증 필터(Spring Security)가 내는 401·403은 같은 형식으로 낸다 (-95).

## 15. 변경 이력

| 버전 | 날짜 | 내용 | 작성 |
| --- | --- | --- | --- |
| v0.1 | 2026-10-21 | 초안. 오류 형식 통일과 `code`를 구현에 맞춰 반영 | 박윤진 |
| v0.2 | 2026-10-21 | ERD v0.2 반영: 점검 요청·결과 확인을 작업 API로 옮김(4.2, 4.3, 5장), 타임라인은 계산, 재개 중복 방지(`RESUME_PENDING`)와 응답 없음(`NO_ACK`, `NOT_SENT`), 진동 `level`·운전 조건·`max_points`, 이벤트 `SUPPRESSED`·`cleared_at`, 설비 관리 API와 세션 저장을 선택지로 | 박윤진 |
| v0.3 | 2026-10-23 | 로봇 전송 MQTT + EMQX 반영(통신 규격 D-2): 2.1에 `/mqtt` 경로와 백엔드의 MQTT 구독·발행, 2.5·9.3 로봇 인증을 브로커 계정과 토픽 권한으로, A-15를 계정 저장 위치로 | 박윤진 |
| v0.4 | 2026-10-23 | BE 결정 반영(13장 "정한 것"): 세션 쿠키·서버 메모리 세션(A-1, C-3), WebSocket 모듈(A-2), 브로커 계정 EMQX(A-15), MQTT 클라이언트(A-16, 2.1), 연결 기록 기준(A-17, 8.3), 설비 관리 API·`ADMIN`(C-2, 6.3, 9.1), 진동 정상 구간 솎기(C-1, 6.4·6.5). 결과 확인·점검 처리를 -125로 | 박윤진 |
| v0.5 | 2026-10-23 | 작업 부위도 관리 API로(6.3 `PUT .../targets`, C-2), 계정 만들기(A-18): `.env` 초기 관리자와 계정 관리 API(9.4), 오류 코드 `LOGIN_ID_TAKEN`·`LAST_ADMIN` | 박윤진 |
| v0.6 | 2026-10-29 | -97 구현 반영: 작업 상세 `attempts`(4.2), 작업 목록(4.3: `from` 이상·`to` 미만, `%2B` 인코딩, 빈 값은 조건 없음, 항목 예시에 4.2 필드 전부), 타임라인(4.4: 지금은 STATUS 항목만), `page`·`size` 범위 밖은 400(2.4). MR 리뷰 반영: `status` 빈 항목은 뺌(4.3), `page` 최댓값(2.4), 아직 없는 `review`·`inspection` 필터는 400(4.3), 종료한 작업의 `halt_reason`(4.2) | 박윤진 |
| v0.7 | 2026-10-29 | 통신 규격 v0.2(아키텍처 개정 E) 반영: MQTT 토픽(2.1, 9.3), 로봇 ID `mm-01`(2.2), 작업 상세가 바뀔 모양(4.2), 중단·재개·종료를 즉시 명령과 `state` 확인으로(4.5~4.7), 로봇 상태(8.1), 연결·정지 기록(8.3, A-17), 카메라 전환 명령 없앰(8.5, A-8), 실시간 메시지 `robot.telemetry`·`robot.stop`, `step.progress` 뺌(10.2), A-11·A-12·A-19 | 박윤진 |
| v0.8 | 2026-10-29 | -138 구현 반영(리뷰 반영 포함: 단계 `status`는 마지막으로 보낸 지시의 진행, 단계 보고를 수락으로 봄, 종료한 작업의 `halt_reason`): 작업 상세(4.2)를 통신 규격 v0.2 모양으로 바꿈(`inspection_verdict`, `bolts`, `orders`, 단계 `order_type`·`params`, 시도 `order_id`·`bit_id`), 생성(4.1)은 체결 볼트 표에서 볼트를 가져옴, 목록(4.3) 항목, 타임라인(4.4)은 상태 변경 기록에서 읽음, 값 목록·ID(2.2), 로봇 ID `mm-01` | 박윤진 |
| v0.9 | 2026-10-29 | A-17 정함: 연결 기록은 로봇 `connection` 토픽. 8.3에 retain 중복과 Last Will 시각 처리 | 박윤진 |
| v1.0 | 2026-10-30 | -137 구현 반영: 로봇 현재 상태(8.1)를 구현으로, `connected`·`last_seen_at`의 뜻과 모르는 로봇 404, `orders`는 `ORDER_FINISHED`도 수락으로 봄(4.2) | 박윤진 |
| v1.1 | 2026-11-02 | -101 구현 반영: `/ws/control`과 메시지 5종(`hello`, `robot.status`, `robot.link`, `robot.telemetry`, `task.updated`)을 구현으로(3장, 10.2), 연결 받는 출처(10.1), 보내는 때를 구체적으로(10.2), 다른 기능이 보내는 법(10.3), telemetry용 두 번째 MQTT 연결(2.1). MR 리뷰: 기록만 한 보고도 `task.updated`, 대기열이 차면 새 연결을 1013으로 닫음(10.1) | 박윤진 |
| v1.2 | 2026-11-03 | -125 구현 반영: 결과 확인(4.8)·점검 요청 처리(5.1, 5.2)·목록 필터 `review`·`inspection`(4.3)을 구현으로. 결과 확인 응답을 `201`에서 `200` + 4.2 본문으로 바꿔 점검 처리와 맞춤, 409 `ALREADY_REVIEWED`·`ALREADY_RESOLVED`, `note`는 생략 가능·500자까지, `*_by`는 -95 뒤. 결과 확인·점검 처리를 남기면 `task.updated`(10.2) | 박윤진 |
| v1.3 | 2026-11-03 | -127 설비 게이트웨이 제안: 진동 요약(6.4) 형식·`features` 키·`operating`·값 이름, 등속 구간마다 보냄(NFR-06 ① 수정), 이상 이벤트(7.1)는 게이트웨이가 판정해 이상 상태가 될 때 한 번, `detail` 형식. 설비 MQTT는 새 [설비 통신 규격](equipment-protocol.md)으로(1장 표, 9.3, 12장). 예시 설비 ID `eq-lin-01`. A-3·A-4·A-7·A-11·A-13·A-14에 제안 적음 | 박민영 |
| v1.4 | 2026-11-03 | -98 1차 구현 반영: 중단·재개·종료(4.5~4.7)와 타임라인 운영자 조작(4.4), `operator_action.updated`(10.2), `ROBOT_OFFLINE`·`RESUME_PENDING`(2.3)을 구현으로. 재개는 서버의 마지막 지시 기록으로 정하고, 새 지시로 재개하면 보내는 즉시 RUNNING(2026-11-03 결정, task-state 5장에 맞춤). 종료 뒤 복귀 지시는 보내지 않음. 같은 시각이면 조작을 상태 변경보다 먼저. MR 전 리뷰: 재개를 기다리는 사이 지시가 실패로 끝나면 멈춘 채(4.6), `NOT_SENT` 때 작업 상태(4.6), 재개를 기다리는 동안 중단 불가(4.5) | 박윤진 |
| v1.5 | 2026-11-03 | -98 2차 구현 반영: 연결·정지 기록(8.3)을 구현으로(기간 필터, 최신순, `detail` 모양, `LINK_LOST`는 아직 안 남김). 멈춘 작업인데 로봇이 움직이면 서버가 `pause`를 보냄(4.5, 조작 기록 `source: "SERVER"`, 4.4·10.2에 `source`). 재개·종료는 로봇 `state`도 보고 정함(4.6, 4.7): 로봇에 없는 지시는 `LOST`(4.2), 로봇은 끝냈는데 결과를 못 받았으면 409 `ORDER_RESULT_PENDING`(2.3), `state`를 받지 못했으면(다시 연결된 뒤 새 `state` 전 포함) `ROBOT_OFFLINE`. 운영자 `pause`가 `NO_ACK`인데 로봇이 계속 움직이면 한 번 더, 끊긴 로봇에는 안 보냄(4.5). `robot_event.task_id`는 이벤트 지시의 작업(8.3). MR 전 리뷰로 종료 설명(4.7)·오류 표(2.3) 보완. 모두 2026-11-03 결정 | 박윤진 |
| v1.6 | 2026-11-04 | -95 GitLab 로그인 안(A-20): 9.1 아이디·비밀번호 로그인을 GitLab OAuth와 개발용 로그인으로, 첫 관리자는 `.env`의 GitLab username, 쿠키 `SameSite=Lax`(OAuth 돌아오는 요청)·CSRF 쿠키 방식, 9.4 계정은 GitLab username으로 등록하고 비밀번호 API 없앰, 2.3 `GITLAB_USERNAME_TAKEN`·`USER_NOT_FOUND`, 401·403·`/ws/control` 인증을 구현으로(2.5, 3장, 10.1, 14장). BE 확인 필요 | 박민영 |
| v1.7 | 2026-11-05 | -100·-102 구현 반영: 설비·작업 부위(6.1~6.3), 진동 요약·기록(6.4, 6.5), 이상 이벤트(7.1, 7.2), 설비 장치 키(9.2), `equipment.vibration`·`anomaly.created`(10.2)를 구현으로. 값 이름·`features`·`detail`은 게이트웨이 제안(-127) 그대로, 작업은 `CRITICAL`에서만(A-5), 이상 구간은 모두 `NORMAL`인 진동 요약으로 끝냄(A-13, E-3). 2.3에 `EQUIPMENT_ID_TAKEN`·`EQUIPMENT_INACTIVE`·`EXTERNAL_ID_CONFLICT`. 6.5 응답에 `from`·`to`·`level`·`operating` | 박민영 |
| v1.8 | 2026-11-05 | 카메라 영상(8.4)을 구현으로: 서버가 로봇 `web_video_server`(HTTP MJPEG)를 중계, `?camera=front|wrist`, 동시 4개, 503 `VIDEO_*`(2.3). 로봇이 WebSocket으로 올리는 안과 `POST /camera`(8.5)는 없앰. A-8·A-9 | 박민영 |
| v1.9 | 2026-11-06 | MVP 체결 볼트 표(통신 규격 v0.10 5.6): 4.2·8.1 예시의 비트를 `SKT8`로, 볼트를 `eq-lin-01-b01` 하나로. 형식은 그대로 | 박윤진 |
| v2.0 | 2026-11-06 | -154 검증 지표(측정 주관 답 반영): 서버 밖 개입 기록 4.9(남기기·목록·지우기, 끝난 작업만, 콘솔 입력 방법), 회차 표 CSV 4.10·단계 표 CSV 4.11(UTF-8 BOM, KST, 초, 판정 4가지, stub은 시도마다 `detail`), 요약 4.12. `from`·`to`는 오프셋이 없으면 KST(2.2), 404 `INTERVENTION_NOT_FOUND`(2.3), 1장·3장 | 박윤진 |
| v2.1 | 2026-11-06 | 8.1·8.2: 서버가 아는 로봇은 설정 `ROBOT_ID`(기본 `mm-01`, 통신 규격 v0.13 7장). 형식은 그대로 | 박윤진 |
| v2.2 | 2026-11-09 | 4.1: 등록되지 않은 설비는 404 `EQUIPMENT_NOT_FOUND` (작업 외래키 V11, 박윤진 확인) | 박민영 |
| v2.3 | 2026-11-09 | 명세와 구현 대조: `current_step`은 마지막으로 보낸 지시 안에서 찾음(4.3, 코드·task-state 2장대로), `ORDER_FINISHED`가 첫 수락 신호면 그 시각이 `accepted_at`(4.2, 코드를 명세에 맞춤), 즉시 명령의 5초 `NO_ACK`는 서버가 브로커에 붙은 지 5초가 지났을 때만(4.5, 10.2), `last_seen_at`에 `telemetry` 포함(8.1). D-M1로 서버는 설비에 명령하지 않음(12장, A-11). 회차 표 "이상 신호 데이터 출처" 칸을 원인 이벤트의 `source`로 채움(4.10) | 박윤진 |
| v2.4 | 2026-11-09 | 누가 했는지: 결과 확인·점검 처리의 `reviewed_by`·`resolved_by`(4.2), 타임라인 운영자 조작의 `user`(4.4), 서버 밖 개입 기록의 `recorded_by`(4.9, 새 필드)에 로그인한 운영자의 `gitlab_username`. V12 전 기록은 `null` | 박윤진 |
| v2.5 | 2026-11-09 | 4.2: 시도의 `halt_reason`·`halted_at`이 남는 때, 로봇이 `pause`를 받아들이면 열린 시도를 닫고 재개 뒤 다시 시작한 단계는 새 시도. 10.2 `task.updated`에 그때를 더함. 응답 모양은 그대로 | 박윤진 |
| v2.6 | 2026-11-10 | 4.7: 복귀 지시만 남은 멈춘 작업을 종료하면 `ABORTED`가 아니라 판정대로 `COMPLETED`·`DISMISSED`·`ESCALATED` (task-state 9장 9번). 4.2 `halt_reason`·4.4 타임라인 설명을 거기에 맞춤. 4.1: 직접 생성은 이벤트 수신 뒤에도 남기고 볼트 표에 없는 설비도 그대로 만든다 (2026-11-09 결정) | 박윤진 |
| v2.7 | 2026-11-10 | 운영자 승인 (통신 규격 R-3): `POST /api/tasks/{taskId}/approval`(4.13, 3장), 작업 상세·목록의 `approval_required`·`server_stage`·`server_stage_started_at`·`approval`(4.2, 4.3), 타임라인 `APPROVAL` 항목(4.4), 승인 대기 중 멈춘 작업의 재개(4.6), `task.updated`(10.2), 11장, A-19. 서버 설정 `OPERATOR_APPROVAL_REQUIRED`(기본 켬). v2.6과 맞춤: 거절한 작업을 복귀 지시만 남기고 종료해도 `ESCALATED`(4.7) | 박윤진 |
| v2.8 | 2026-11-12 | 진동 그래프용 값 (FE -114 요청): 진동 기록 응답 `features`에 `threshold`(6.5), `equipment.vibration`에 이번에 받은 묶음 `samples`(10.2, 솎기 전 값, 항목 모양은 6.5와 같음). 기존 필드는 그대로 | 박윤진 |
| v2.9 | 2026-11-13 | PM 답 반영, 문서만 바꿈: 시연·10회 측정은 승인 끔, 시연용 관제 화면에 승인·거절 버튼 없음(4.13, 11장, A-19). 관제 정지 버튼과 `stop` API를 만들지 않음(8.3, 10.2 `robot.stop`, 11장, A-19). 로봇 끊김이 5~10초 이어지면 작업을 멈추고 운영자가 재개(8.3 `LINK_LOST`, A-17. 구현 전). 끝 보고가 오지 않으면 작업 필드로 알림(10.2, A-21. 구현 전). 재연결 5회 뒤 계속할지 묻기와 로봇 `STOP` 알림(A-22. 구현 전). 기존 필드와 응답은 그대로 | 권태혁 |
| v2.10 | 2026-11-13 | 8.4: 관제 화면이 두 카메라를 함께 보거나 하나씩 보고, `VIDEO_BUSY`면 하나씩 보기로 바꾼다 (NFR-06 변경). API는 그대로 | 권태혁 |
| v2.11 | 2026-11-17 | 원격 조작을 서버로 (원격 조작 규격 v0.7): 8.6 세션 시작·끝·터치 위치 API, 10.4 `/ws/teleop`, 2.3 오류 코드 `TELEOP_ACTIVE`·`TELEOP_REJECTED`·`ROBOT_NO_RESPONSE`, 11장 -117. 12장 원격 조작 콘솔 범위 밖은 풀림. 기존 API는 그대로 | 이승민 |
