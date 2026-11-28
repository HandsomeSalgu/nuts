-- 서버 밖 사람 개입의 사후 기록 (ERD 3.6, API 4.9)
-- 로봇을 손으로 옮기거나 비트를 끼워 준 일처럼 서버가 모르는 개입을 작업이 끝난 뒤 사람이 남긴다.
-- 검증 판정(성공·부분성공·실패)은 저장하지 않고 내려받을 때 이 기록과 작업 기록으로 계산한다 (ERD 6장).
-- 값 목록(CHECK)은 Java enum 과 같아야 한다. TaskSchemaTests 가 확인한다.

CREATE TABLE task_intervention (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id     BIGINT       NOT NULL REFERENCES task (id),
    -- 단계 안(STEP)이면 step_seq 가 있고, 작업 시작 전(BEFORE)·끝난 뒤(AFTER)면 비어 있다
    phase       VARCHAR(10)  NOT NULL,
    -- task_step.seq. 단계를 지우지 않으므로 외래키 없이 서버가 확인한다
    step_seq    INT,
    type        VARCHAR(30)  NOT NULL,
    note        VARCHAR(500),
    -- 기록을 남긴 시각. 개입이 일어난 시각이 아니다
    recorded_at TIMESTAMPTZ  NOT NULL,
    CONSTRAINT task_intervention_phase_check CHECK (phase IN ('BEFORE', 'STEP', 'AFTER')),
    CONSTRAINT task_intervention_type_check CHECK (type IN
        ('ROBOT_MOVED', 'TOOL_FITTED', 'EQUIPMENT_OPERATED', 'FASTENER_TOUCHED', 'OTHER')),
    CONSTRAINT task_intervention_step_check CHECK ((phase = 'STEP') = (step_seq IS NOT NULL))
);

CREATE INDEX task_intervention_task_idx ON task_intervention (task_id);
