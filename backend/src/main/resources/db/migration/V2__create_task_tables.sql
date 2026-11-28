-- 작업 관리 테이블
-- 상태·단계·실패 코드 값은 Docs/spec/robot-server-protocol.md 6장, 상태 전이는 Docs/spec/task-state.md 를 따른다.
-- 값 목록(CHECK)과 부분 unique index 조건은 Java enum 과 같아야 한다. TaskSchemaTests 가 확인한다.
-- 시각은 모두 TIMESTAMPTZ 로 저장하고, API 응답에서 KST(+09:00)로 바꾼다.

CREATE TABLE task (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    robot_id         VARCHAR(30)  NOT NULL,
    equipment_id     VARCHAR(50)  NOT NULL,
    -- 원인 이상 이벤트 (FR-05). 외래키는 이벤트 테이블을 만드는 #102 에서 건다.
    anomaly_event_id BIGINT,
    status           VARCHAR(20)  NOT NULL,
    -- INSPECT 단계에서 확인한 결과. 확인 전에는 비어 있다.
    anomaly_type     VARCHAR(30),
    target_id        VARCHAR(50),
    action           VARCHAR(30),
    -- HALTED 일 때 멈춘 이유 (실패 코드). 재개하면 비운다. 이력은 task_step_attempt 에 남는다.
    halt_reason      VARCHAR(30),
    created_at       TIMESTAMPTZ  NOT NULL,
    started_at       TIMESTAMPTZ,
    finished_at      TIMESTAMPTZ,
    version          BIGINT       NOT NULL DEFAULT 0,
    -- 이상 이벤트 1건에서 작업 1건 (FR-05)
    CONSTRAINT task_anomaly_event_uk UNIQUE (anomaly_event_id),
    CONSTRAINT task_status_check CHECK (status IN
        ('PENDING', 'RUNNING', 'HALTED', 'COMPLETED', 'ABORTED', 'DISMISSED', 'ESCALATED')),
    CONSTRAINT task_anomaly_type_check CHECK (anomaly_type IN
        ('BOLT_LOOSE', 'NUT_LOOSE', 'SWITCH_FAULT', 'UNKNOWN')),
    CONSTRAINT task_action_check CHECK (action IN
        ('BOLT_TIGHTEN', 'NUT_TIGHTEN', 'SWITCH_TOGGLE')),
    CONSTRAINT task_halt_reason_check CHECK (halt_reason IN
        ('NAV_FAILED', 'INSPECT_FAILED', 'TOOL_SWAP_FAILED', 'TOOL_NOT_ATTACHED', 'ALIGN_FAILED', 'SKILL_FAILED',
         'VERIFY_REJECTED', 'STOP_REQUESTED', 'LINK_LOST', 'ESTOP', 'INTERNAL_ERROR'))
);

-- 같은 설비에 끝나지 않은 작업은 1건만 둔다 (이상 이벤트가 반복돼도 작업이 쌓이지 않게)
CREATE UNIQUE INDEX task_unfinished_equipment_uk
    ON task (equipment_id) WHERE status IN ('PENDING', 'RUNNING', 'HALTED');

-- 로봇 1대는 한 번에 작업 1건만 진행한다
CREATE UNIQUE INDEX task_in_progress_robot_uk
    ON task (robot_id) WHERE status IN ('RUNNING', 'HALTED');

CREATE TABLE task_step (
    id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id BIGINT      NOT NULL REFERENCES task (id),
    seq     INT         NOT NULL,
    step    VARCHAR(20) NOT NULL,
    -- TOOL_SWAP 의 교체할 도구, TOOL_CHECK 의 확인할 도구, EXECUTE 에 쓰는 도구(FR-20). 다른 단계는 비어 있다.
    tool    VARCHAR(20),
    status  VARCHAR(20) NOT NULL,
    -- 이 단계를 로봇에 지시한 횟수. 재개하면 1 늘어난다.
    attempt INT         NOT NULL DEFAULT 0,
    CONSTRAINT task_step_seq_uk UNIQUE (task_id, seq),
    CONSTRAINT task_step_step_check CHECK (step IN
        ('NAVIGATE', 'INSPECT', 'TOOL_SWAP', 'TOOL_CHECK', 'ALIGN', 'EXECUTE', 'VERIFY')),
    CONSTRAINT task_step_tool_check CHECK (tool IN
        ('GRIPPER', 'SCREWDRIVER', 'TORQUE_WRENCH')),
    CONSTRAINT task_step_status_check CHECK (status IN
        ('PENDING', 'RUNNING', 'SUCCEEDED', 'FAILED', 'STOPPED'))
);

-- 단계를 지시할 때마다 1행. 재개해도 앞선 시도의 결과가 남는다 (FR-20, NFR-01).
CREATE TABLE task_step_attempt (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_step_id  BIGINT       NOT NULL REFERENCES task_step (id),
    attempt       INT          NOT NULL,
    -- 로봇이 보고한 결과. 보고 전에는 비어 있다.
    outcome       VARCHAR(20),
    retries       INT,
    failure_code  VARCHAR(30),
    detail        VARCHAR(500),
    -- 로봇의 결과 보고 없이 서버가 작업을 멈춘 이유 (비상정지·통신 단절 등)
    halt_reason   VARCHAR(30),
    -- 서버가 지시한 시각
    dispatched_at TIMESTAMPTZ  NOT NULL,
    -- 로봇이 보고한 단계 시작·종료 시각 (FR-07). 로봇이 보내지 않으면 비어 있다.
    started_at    TIMESTAMPTZ,
    finished_at   TIMESTAMPTZ,
    -- 서버가 로봇의 결과를 받은 시각. 로봇 시각이 없거나 어긋나도 서버 기준 소요 시간을 잴 수 있다.
    received_at   TIMESTAMPTZ,
    -- 서버가 결과 보고 없이 멈춘 것으로 기록한 시각 (halt_reason 과 함께, NFR-02)
    halted_at     TIMESTAMPTZ,
    CONSTRAINT task_step_attempt_uk UNIQUE (task_step_id, attempt),
    CONSTRAINT task_step_attempt_outcome_check CHECK (outcome IN ('SUCCEEDED', 'FAILED', 'STOPPED')),
    CONSTRAINT task_step_attempt_failure_code_check CHECK (failure_code IN
        ('NAV_FAILED', 'INSPECT_FAILED', 'TOOL_SWAP_FAILED', 'TOOL_NOT_ATTACHED', 'ALIGN_FAILED', 'SKILL_FAILED',
         'VERIFY_REJECTED', 'STOP_REQUESTED', 'LINK_LOST', 'ESTOP', 'INTERNAL_ERROR')),
    CONSTRAINT task_step_attempt_halt_reason_check CHECK (halt_reason IN
        ('NAV_FAILED', 'INSPECT_FAILED', 'TOOL_SWAP_FAILED', 'TOOL_NOT_ATTACHED', 'ALIGN_FAILED', 'SKILL_FAILED',
         'VERIFY_REJECTED', 'STOP_REQUESTED', 'LINK_LOST', 'ESTOP', 'INTERNAL_ERROR'))
);
