-- 통신 규격 v0.2(아키텍처 개정 E) 반영
-- 값은 Docs/spec/robot-server-protocol.md 5장, 상태 전이는 Docs/spec/task-state.md, 테이블은 Docs/spec/erd.md 3.4 를 따른다.
-- 값 목록(CHECK)은 Java enum 과 같아야 한다. TaskSchemaTests 가 확인한다.

-- V2 의 작업 기록은 개정 E 전의 시험 데이터뿐이고(배포된 DB 없음), 단계 이름이 달라 새 흐름으로 이어 갈 수 없어 지운다.
TRUNCATE task_step_attempt, task_step, task;

-- 작업: 이상 유형 → 작업 → 도구 규칙표가 없어지고 서버 판정(판단2)을 남긴다
ALTER TABLE task
    DROP CONSTRAINT task_anomaly_type_check,
    DROP CONSTRAINT task_action_check,
    DROP CONSTRAINT task_halt_reason_check,
    DROP COLUMN anomaly_type,
    DROP COLUMN target_id,
    DROP COLUMN action,
    -- 점검 지시 뒤 서버 판정. 판정 전에는 비어 있다. 복귀 뒤 종료 상태를 이 값으로 정한다.
    ADD COLUMN inspection_verdict VARCHAR(20),
    ADD CONSTRAINT task_inspection_verdict_check CHECK (inspection_verdict IN ('LOOSE', 'NO_ISSUE', 'UNDETERMINED')),
    ADD CONSTRAINT task_halt_reason_check CHECK (halt_reason IN
        ('NAV_FAILED', 'DOCK_FAILED', 'UNDOCK_FAILED', 'BIT_CHANGE_FAILED', 'INSPECT_FAILED', 'FASTEN_FAILED',
         'NG_EQUIPMENT_RUNNING', 'DEVICE_FAULT', 'INTERNAL_ERROR', 'ORDER_REJECTED', 'NO_RESPONSE',
         'BOLT_CHECK_FAILED', 'STOP_REQUESTED', 'LINK_LOST', 'ROBOT_STOP'));

-- 단계: 어느 지시에 들어가는지와 로봇에 보낼 params 를 남긴다
ALTER TABLE task_step
    DROP CONSTRAINT task_step_step_check,
    DROP CONSTRAINT task_step_tool_check,
    DROP COLUMN tool,
    ADD COLUMN order_type VARCHAR(20) NOT NULL,
    -- 로봇에 보낼 params 그대로 (통신 규격 5.2). 키는 camelCase 다.
    ADD COLUMN params     JSONB       NOT NULL,
    ADD CONSTRAINT task_step_step_check CHECK (step IN
        ('NAVIGATE', 'DOCK', 'CHECK_BOLT', 'CHANGE_BIT', 'FASTEN', 'UNDOCK')),
    ADD CONSTRAINT task_step_order_type_check CHECK (order_type IN ('INSPECTION', 'MAINTENANCE', 'RETURN'));

-- task_step.attempt 는 이제 로봇이 이 단계를 시작한 횟수다 (STEP_STARTED). 시작 전에는 0 이다.

-- 로봇에 보낸 지시 1건 (통신 규격 4.4). 단계 seq 범위를 담는다.
CREATE TABLE task_order (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id        BIGINT      NOT NULL REFERENCES task (id),
    order_id       VARCHAR(30) NOT NULL,
    order_type     VARCHAR(20) NOT NULL,
    first_step_seq INT         NOT NULL,
    last_step_seq  INT         NOT NULL,
    status         VARCHAR(20) NOT NULL,
    -- 로봇의 거절 이유 (통신 규격 4.2 rejectedOrder.reason). 값은 RS 가 정하므로 CHECK 를 두지 않는다.
    reject_reason  VARCHAR(30),
    -- ORDER_FINISHED 의 실패 코드
    failure_code   VARCHAR(30),
    sent_at        TIMESTAMPTZ NOT NULL,
    accepted_at    TIMESTAMPTZ,
    finished_at    TIMESTAMPTZ,
    CONSTRAINT task_order_order_id_uk UNIQUE (order_id),
    CONSTRAINT task_order_order_type_check CHECK (order_type IN ('INSPECTION', 'MAINTENANCE', 'RETURN')),
    CONSTRAINT task_order_status_check CHECK (status IN
        ('SENT', 'ACCEPTED', 'REJECTED', 'NO_RESPONSE', 'COMPLETED', 'FAILED', 'CANCELLED')),
    CONSTRAINT task_order_failure_code_check CHECK (failure_code IN
        ('NAV_FAILED', 'DOCK_FAILED', 'UNDOCK_FAILED', 'BIT_CHANGE_FAILED', 'INSPECT_FAILED', 'FASTEN_FAILED',
         'NG_EQUIPMENT_RUNNING', 'DEVICE_FAULT', 'INTERNAL_ERROR', 'ORDER_REJECTED', 'NO_RESPONSE',
         'BOLT_CHECK_FAILED', 'STOP_REQUESTED', 'LINK_LOST', 'ROBOT_STOP'))
);

-- 작업당 살아 있는 지시(SENT·ACCEPTED)를 1건으로 묶는 제약은 두지 않는다. 응답 없음으로 정리한 지시가
-- 새 지시를 보낸 뒤 늦게 수락되면 실제로 둘이 되고, 그것을 그대로 남겨야 맞출 수 있다 (통신 규격 6.4).
CREATE INDEX task_order_task_idx ON task_order (task_id, sent_at);

-- 시도: 로봇이 단계를 시작할 때(STEP_STARTED) 생긴다. 보낸 시각은 task_order.sent_at 에 있다.
ALTER TABLE task_step_attempt
    DROP CONSTRAINT task_step_attempt_outcome_check,
    DROP CONSTRAINT task_step_attempt_failure_code_check,
    DROP CONSTRAINT task_step_attempt_halt_reason_check,
    DROP COLUMN dispatched_at,
    ADD COLUMN task_order_id BIGINT NOT NULL REFERENCES task_order (id),
    -- 로봇이 보고한 사용 비트 (STEP_FINISHED 의 bitId, FR-20)
    ADD COLUMN bit_id VARCHAR(20),
    ADD CONSTRAINT task_step_attempt_outcome_check CHECK (outcome IN ('SUCCEEDED', 'FAILED')),
    ADD CONSTRAINT task_step_attempt_failure_code_check CHECK (failure_code IN
        ('NAV_FAILED', 'DOCK_FAILED', 'UNDOCK_FAILED', 'BIT_CHANGE_FAILED', 'INSPECT_FAILED', 'FASTEN_FAILED',
         'NG_EQUIPMENT_RUNNING', 'DEVICE_FAULT', 'INTERNAL_ERROR', 'ORDER_REJECTED', 'NO_RESPONSE',
         'BOLT_CHECK_FAILED', 'STOP_REQUESTED', 'LINK_LOST', 'ROBOT_STOP')),
    ADD CONSTRAINT task_step_attempt_halt_reason_check CHECK (halt_reason IN
        ('NAV_FAILED', 'DOCK_FAILED', 'UNDOCK_FAILED', 'BIT_CHANGE_FAILED', 'INSPECT_FAILED', 'FASTEN_FAILED',
         'NG_EQUIPMENT_RUNNING', 'DEVICE_FAULT', 'INTERNAL_ERROR', 'ORDER_REJECTED', 'NO_RESPONSE',
         'BOLT_CHECK_FAILED', 'STOP_REQUESTED', 'LINK_LOST', 'ROBOT_STOP'));

-- PostgreSQL 은 외래키 칼럼에 인덱스를 만들지 않는다. 지시별 시도를 찾거나 지시를 지울 때 쓴다.
CREATE INDEX task_step_attempt_task_order_idx ON task_step_attempt (task_order_id);

-- 작업에서 확인·체결한 볼트. 작업을 만들 때 체결 볼트 표에서 그 설비의 볼트와 비트를 옮겨 둔다.
CREATE TABLE task_bolt (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id         BIGINT       NOT NULL REFERENCES task (id),
    -- 외래키를 걸지 않는다. 로봇이 등록부에 없는 볼트를 보고하면 registered = false 로 남기고 판정 불가로 본다.
    bolt_id         VARCHAR(50)  NOT NULL,
    registered      BOOLEAN      NOT NULL,
    -- 체결 볼트 표에서 찾은 비트. 표에 없으면 비어 있다.
    bit_id          VARCHAR(20),
    -- 점검 지시의 INSPECTION_RESULT
    torque_mark     VARCHAR(20),
    robot_verdict   VARCHAR(20),
    evidence_url    VARCHAR(300),
    inspected_at    TIMESTAMPTZ,
    -- 정비 지시의 FASTEN_RESULT
    fasten_result   VARCHAR(10),
    revolutions     REAL,
    stop_reason     VARCHAR(30),
    fastened_at     TIMESTAMPTZ,
    -- 정비 뒤 CHECK_BOLT 결과. 점검 때 결과를 덮지 않는다.
    recheck_verdict VARCHAR(20),
    CONSTRAINT task_bolt_uk UNIQUE (task_id, bolt_id),
    CONSTRAINT task_bolt_torque_mark_check CHECK (torque_mark IN ('ALIGNED', 'MISALIGNED', 'NOT_VISIBLE')),
    CONSTRAINT task_bolt_robot_verdict_check CHECK (robot_verdict IN ('OK', 'LOOSE_SUSPECTED', 'UNKNOWN')),
    CONSTRAINT task_bolt_fasten_result_check CHECK (fasten_result IN ('OK', 'NG')),
    CONSTRAINT task_bolt_recheck_verdict_check CHECK (recheck_verdict IN ('OK', 'LOOSE_SUSPECTED', 'UNKNOWN'))
);

-- 작업 상태가 바뀐 기록 (API 4.4 타임라인). 지시 단위로 진행하면 같은 지시를 이어 가는 재개처럼
-- 다른 기록에 시각이 남지 않는 전이가 생겨, 계산하지 않고 바뀔 때마다 남긴다 (ERD 3.4).
CREATE TABLE task_status_change (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id     BIGINT      NOT NULL REFERENCES task (id),
    changed_at  TIMESTAMPTZ NOT NULL,
    -- 작업이 만들어질 때는 비어 있다
    from_status VARCHAR(20),
    to_status   VARCHAR(20) NOT NULL,
    -- HALTED 로 바뀐 이유. 다른 변화는 비어 있다
    reason      VARCHAR(30),
    CONSTRAINT task_status_change_from_status_check CHECK (from_status IN
        ('PENDING', 'RUNNING', 'HALTED', 'COMPLETED', 'ABORTED', 'DISMISSED', 'ESCALATED')),
    CONSTRAINT task_status_change_to_status_check CHECK (to_status IN
        ('PENDING', 'RUNNING', 'HALTED', 'COMPLETED', 'ABORTED', 'DISMISSED', 'ESCALATED')),
    CONSTRAINT task_status_change_reason_check CHECK (reason IN
        ('NAV_FAILED', 'DOCK_FAILED', 'UNDOCK_FAILED', 'BIT_CHANGE_FAILED', 'INSPECT_FAILED', 'FASTEN_FAILED',
         'NG_EQUIPMENT_RUNNING', 'DEVICE_FAULT', 'INTERNAL_ERROR', 'ORDER_REJECTED', 'NO_RESPONSE',
         'BOLT_CHECK_FAILED', 'STOP_REQUESTED', 'LINK_LOST', 'ROBOT_STOP'))
);

CREATE INDEX task_status_change_task_idx ON task_status_change (task_id, changed_at);
