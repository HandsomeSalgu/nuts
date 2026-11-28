# backend

A201 작업 관리 서버. Spring Boot 4.1 · Java 21 · PostgreSQL 17 · Flyway

## 준비물

- JDK 21 (Gradle을 다른 JDK로 실행해도 컴파일은 설치된 JDK 21로 한다)
- Docker Desktop (로컬 DB와 테스트에 필요)

## 로컬 실행

```bash
docker compose up -d      # PostgreSQL만 띄운다
./gradlew bootRun         # Windows: gradlew.bat bootRun
```

`http://localhost:8080/health` 가 `{"status":"UP", ...}` 를 돌려주면 정상이다. `components.db` 에 DB 연결 상태가 나온다.

- 로그인(API 9.1): 로컬에는 GitLab 앱이 없으므로 개발용 로그인을 켠다.
  `AUTH_DEV_LOGIN=true INITIAL_ADMIN_GITLAB_USERNAME=<내 GitLab username> ./gradlew bootRun` 후
  `POST /api/auth/dev-login {"gitlab_username": "<username>"}`. 상태를 바꾸는 요청은 `XSRF-TOKEN` 쿠키 값을 `X-XSRF-TOKEN` 헤더에 넣는다.
  쿠키에 Secure 가 붙으므로 curl 로 http 에 붙을 때는 `AUTH_COOKIE_SECURE=false` 도 준다 (브라우저는 localhost 를 안전한 곳으로 본다).
- DB 컨테이너를 따로 띄우지 않고 실행: `./gradlew bootTestRun` (Testcontainers가 PostgreSQL을 띄운다)
- 백엔드까지 컨테이너로 실행: `docker compose --profile app up -d --build`

## 테스트

```bash
./gradlew test
```

Testcontainers로 PostgreSQL·EMQX를 띄우므로 Docker가 켜져 있어야 한다.

`make check`(`scripts/check.d/backend.sh`)도 `backend/`가 origin/develop에서 갈라진 뒤로 바뀌었으면(커밋하지 않은 변경 포함) 이 테스트를 돌린다. 바뀌지 않았거나 Docker가 꺼져 있으면 건너뛰고, `BACKEND_TEST=1 make check`면 그래도 돌린다. Jenkins와 AI 작업 종료 훅에서는 돌지 않는다(Jenkins는 'Backend test' 단계가 따로 돌린다).

## 환경 변수

로컬은 설정하지 않아도 기본값으로 동작한다. 서버에서는 `.env.example` 을 `.env` 로 복사해 채운다.

| 이름 | 기본값 | 설명 |
| --- | --- | --- |
| `DB_HOST` | `localhost` | PostgreSQL 호스트 |
| `DB_PORT` | `5432` | PostgreSQL 포트 |
| `DB_NAME` | `a201` | DB 이름 |
| `DB_USERNAME` | `a201` | DB 사용자 |
| `DB_PASSWORD` | `a201` (로컬 전용) | DB 비밀번호. 서버에서는 반드시 설정 |
| `SERVER_PORT` | `8080` | 서버 포트 |
| `CONTROL_ALLOWED_ORIGINS` | (비움) | `/ws/control` 을 받을 다른 출처, 쉼표로 구분 (예: `http://localhost:*`). 비우면 같은 출처만 |
| `GITLAB_CLIENT_ID`, `GITLAB_CLIENT_SECRET` | (비움) | GitLab OAuth 앱 (API 9.1). 비우면 GitLab 로그인이 꺼진다 |
| `GITLAB_REDIRECT_URI` | (비움: 요청 주소로 만듦) | GitLab 앱에 적은 Redirect URI. dev 는 `/dev/api/auth/oauth2/code/gitlab` 로 직접 적는다 |
| `GITLAB_BASE_URL` | `https://gitlab.com` | GitLab 주소 |
| `INITIAL_ADMIN_GITLAB_USERNAME` | (비움) | 활성 관리자가 없을 때 관리자로 만들 GitLab username |
| `AUTH_DEV_LOGIN` | `false` | 개발용 로그인 `POST /api/auth/dev-login`. 로컬·테스트만 |
| `AUTH_SUCCESS_URL`, `AUTH_FAILURE_URL` | `/`, `/login` | GitLab 로그인 뒤 돌아갈 화면. 실패는 `?error=이유` 를 붙인다 |
| `AUTH_COOKIE_PATH`, `SESSION_COOKIE_NAME` | `/`, `A201_SESSION` | 세션·CSRF 쿠키 경로와 세션 쿠키 이름. dev 서버는 `/dev`, 다른 이름 |
| `AUTH_COOKIE_SECURE` | `true` | 쿠키에 Secure 를 붙인다 |

## 작업 API (-97, -138, -125, -98)

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| `POST` | `/api/tasks` | 작업 생성. 본문 `{"equipment_id": "eq-lin-01", "anomaly_event_id": 5}` (`anomaly_event_id`는 생략 가능). 점검 지시의 단계(`NAVIGATE`·`DOCK`·`CHECK_BOLT`)만 두고, 확인할 볼트는 설정의 체결 볼트 표(`a201.bolts`)에서 가져온다. 같은 설비에 끝나지 않은 작업이 있거나 같은 이상 이벤트로 만든 작업이 있으면 409 |
| `GET` | `/api/tasks` | 작업 목록. 최근 생성 순. 쿼리는 아래 표. 응답 `{"items": [...], "page": 0, "size": 20, "total": 134}`, 항목은 상세에서 `bolts`·`orders`·`steps`를 빼고 `current_step`(아직 성공하지 않은 첫 단계, 모두 성공했으면 `null`)을 더한 것 |
| `GET` | `/api/tasks/{id}` | 작업 조회. 판정(`inspection_verdict`), 볼트별 결과 `bolts`, 로봇에 보낸 지시 `orders`, 단계 `steps`(로봇에 보낸 `params`, 로봇이 실행한 기록 `attempts`)가 붙는다. 없으면 404 |
| `POST` | `/api/tasks/{id}/review` | 사람 결과 확인 (FR-19). 본문 `{"passed": true, "note": "마킹 일치"}`(`note`는 생략 가능, 500자까지). COMPLETED 작업에 한 번만 남기고 응답은 작업 상세다. COMPLETED가 아니면 409 `INVALID_TRANSITION`, 이미 확인했으면 409 `ALREADY_REVIEWED` |
| `POST` | `/api/tasks/{id}/inspection/resolve` | 점검 요청 처리 (FR-04). 본문 `{"note": "센서 선 재연결"}`(`{}`도 됨). ESCALATED 작업에 한 번만 남기고 응답은 작업 상세다. ESCALATED가 아니면 409 `INVALID_TRANSITION`, 이미 처리했으면 409 `ALREADY_RESOLVED` |
| `GET` | `/api/tasks/{id}/history` | 타임라인 `{"task_id": 17, "entries": [...]}`. 상태가 바뀔 때마다 남긴 기록(`kind: "STATUS"`, `from_status`·`to_status`·`reason`)과 운영자 조작(`kind: "OPERATOR"`, `action`·`source`·`result`·`user`)이 시간순이다. `source: "SERVER"`는 멈춘 작업인데 로봇이 움직여 서버가 보낸 `pause`다. 같은 시각이면 조작이 먼저다 |
| `POST` | `/api/tasks/{id}/stop` | 중단 (FR-23). RUNNING 작업을 바로 HALTED(`STOP_REQUESTED`)로 바꾸고 로봇에 `pause`를 보낸다. 202 `{"operator_action_id", "task_id", "action", "result": "PENDING", "requested_at", "task_status"}`. 로봇 응답은 `/ws/control`의 `operator_action.updated`. 멈춘 작업인데 로봇 `state`에 그 작업의 지시가 실행 중으로 보이면 서버도 `pause`를 보낸다(조작 기록 `source: "SERVER"`). 운영자 `pause`가 `NO_ACK`인데 로봇이 계속 움직이면 한 번 더 보낸다 |
| `POST` | `/api/tasks/{id}/resume` | 재개 (D10). HALTED 작업만. 서버 지시 기록과 로봇 `state`로 정한다: 로봇이 일시정지 중이면 `resume`을 보내고 로봇이 받아들이면 RUNNING, 지시가 끝났거나 로봇에 없으면(`LOST`) 멈춘 곳부터 새 지시를 보내고 바로 RUNNING. 202 (본문은 중단과 같다). 로봇이 끊겨 있거나 `state`를 받지 못했으면(다시 연결된 뒤 새 `state` 전 포함) 409 `ROBOT_OFFLINE`, 응답을 기다리는 재개가 있으면 409 `RESUME_PENDING`, 로봇은 지시를 끝냈는데 결과를 아직 못 받았거나 수락 전 지시가 `state`에 없으면 409 `ORDER_RESULT_PENDING` |
| `POST` | `/api/tasks/{id}/abort` | 종료. PENDING·HALTED 작업을 ABORTED로 바꾸고, 지시가 살아 있으면 `cancel`만 보낸다(복귀 지시 없음). 로봇 `state`에서 그 지시가 이미 끝났거나 수락한 지시가 없으면(`LOST`) 보내지 않는다. 수락 전 지시나 로봇이 끊긴 때는 서버 기록대로 보낸다. 응답은 작업 상세다 |
| `GET` | `/api/robots/{robotId}/busy` | 로봇이 작업 중(RUNNING·HALTED)인지. 응답 `{"robot_id": "mm-01", "busy": true, "task_id": 17, "task_status": "RUNNING"}`. 배포 파이프라인이 작업 중이면 배포를 미루는 데 쓴다. 모르는 로봇이면 404 |
| `GET` | `/api/robots/{robotId}/events` | 연결·정지·고장 기록. 로봇 `connection`(`CONNECTED`·`DISCONNECTED`)과 로봇 이벤트 `STOP_ENTERED`·`STOP_CLEARED`·`FAULT`. 쿼리 `from`·`to`(일어난 시각, 작업 목록과 같은 형식)·`page`·`size`, 최신순. 응답 `{"items": [{"id", "type", "task_id", "occurred_at", "received_at", "detail"}], ...}` |

- 작업은 로봇 지시 여러 개로 진행한다: 점검 → 판정 → 정비(비트마다 1건) → 복귀 (통신 규격 v0.2, `Docs/spec/task-state.md`). 로봇 보고를 받아 `TaskService`에 넘기는 MQTT 연동은 #137 에서 붙인다.

- 설비 ID는 앞뒤 공백을 지우고 소문자로 바꿔 저장한다. 영문 소문자·숫자·`-`·`_`, 50자 이하가 아니면 400이다.
- 오류는 모두 `application/problem+json`이고 `code`가 붙는다. 예: `{"title":"Conflict","status":409,"detail":"설비 eq-01 에 끝나지 않은 작업이 있다","instance":"/api/tasks","code":"EQUIPMENT_BUSY"}`. code 목록은 `src/main/java/com/a201/backend/web/ErrorCode.java`에 있다.
- JSON 필드 이름은 통신 규격과 같은 snake_case 다.
- 시각은 KST(`+09:00`)로 응답한다.
- 상태 전이 규칙은 [`Docs/spec/task-state.md`](../Docs/spec/task-state.md)를 따른다.

## 관제 실시간 연결

`ws://localhost:8080/ws/control` 에 붙으면 `hello` 뒤로 `robot.status`·`robot.link`·`robot.telemetry`·`task.updated`·`operator_action.updated` 가 온다.
형식은 [API 명세 10장](../Docs/spec/api.md#10-관제-실시간-연결-websocket)에 있다. 다른 기능은 `control/ControlBroadcaster.send(type, payload)` 로 보낸다 (10.3).

`GET /api/tasks` 쿼리 (모두 생략 가능)

| 쿼리 | 설명 |
| --- | --- |
| `status` | 쉼표로 여러 개. 예: `status=PENDING,RUNNING,HALTED` (진행 중인 작업) |
| `equipment_id` | 설비. 생성 때처럼 정규화해서 찾는다 |
| `from`, `to` | 생성 시각이 `from` 이상, `to` 미만. 오프셋이 있는 ISO-8601이어야 하고 없으면 400. **쿼리에서는 `+`가 공백으로 읽히므로 `%2B`로 인코딩한다**: `from=2026-10-21T10:40:00%2B09:00` |
| `review` | `PENDING`(COMPLETED인데 확인 전), `DONE`(확인함) |
| `inspection` | `OPEN`(ESCALATED인데 처리 전), `RESOLVED`(처리함). 점검 요청 목록은 `status=ESCALATED&inspection=OPEN` |
| `page`, `size` | `page`는 0부터, `size`는 기본 20, 1~100. 벗어나면 400 `INVALID_REQUEST` |

- 상세와 목록 항목의 `review`·`inspection`에서 누가 했는지(`reviewed_by`, `resolved_by`)는 인증 전에는 늘 `null`이다.

## DB 마이그레이션

- 위치: `src/main/resources/db/migration/`
- 파일 이름: `V{번호}__{설명}.sql` (예: `V2__create_task_tables.sql`)
- 이미 적용된 파일은 고치지 않는다. 바꿀 내용은 새 버전 파일로 추가한다.
- JPA는 `ddl-auto: validate` 라 테이블을 만들거나 바꾸지 않는다.

## 인프라 연동

| 항목 | 값 |
| --- | --- |
| 헬스체크 | `GET /health` (DB 포함) |
| 컨테이너 | `Dockerfile`, 포트 8080 |
| 환경 변수 | 위 표 |
| 마이그레이션 | 앱 시작 시 Flyway가 자동 적용 |
