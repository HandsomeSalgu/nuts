-- 로봇 연결·정지·고장 기록과 작업–로봇 맞추기 (2차, ERD 5.2·5.4·3.4, 통신 규격 6.4)
-- 값 목록(CHECK)은 Java enum 과 같아야 한다. TaskSchemaTests 가 확인한다.

-- 로봇 connection 과 로봇 event 의 STOP_ENTERED·STOP_CLEARED·FAULT (API 8.3). 작업 상태와 상관없이 남긴다.
-- robot_id 의 FK(→ robot)는 로봇 등록 뒤에 건다. LINK_LOST 는 통신 단절 기준(R-2) 답 뒤에 더한다.
CREATE TABLE robot_event (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    robot_id    VARCHAR(30)  NOT NULL,
    -- 그때 그 로봇이 맡고 있던 작업 (RUNNING·HALTED)
    task_id     BIGINT REFERENCES task (id),
    type        VARCHAR(20)  NOT NULL,
    -- 받은 연결 상태, 정지 source, 고장 "{level} {code}: {detail}"
    detail      VARCHAR(500),
    -- 로봇이 보낸 ts. Last Will(CONNECTIONBROKEN)이거나 ts 가 없으면 서버가 받은 시각
    occurred_at TIMESTAMPTZ  NOT NULL,
    received_at TIMESTAMPTZ  NOT NULL,
    CONSTRAINT robot_event_type_check CHECK (type IN ('CONNECTED', 'DISCONNECTED', 'STOP_ENTERED', 'STOP_CLEARED', 'FAULT'))
);

CREATE INDEX robot_event_robot_idx ON robot_event (robot_id, occurred_at DESC);

-- 누가 보낸 조작인지. SERVER 는 멈춘 작업인데 로봇이 움직여 서버가 보낸 pause 다 (API 4.5). V6 때 행은 운영자 조작이다.
ALTER TABLE operator_action ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT 'OPERATOR';
ALTER TABLE operator_action ALTER COLUMN source DROP DEFAULT;
ALTER TABLE operator_action ADD CONSTRAINT operator_action_source_check CHECK (source IN ('OPERATOR', 'SERVER'));

-- LOST: 수락한 지시가 로봇 state 에 없어(로봇 재시작 등) 재개·종료할 때 끝낸 지시 (API 4.6)
ALTER TABLE task_order DROP CONSTRAINT task_order_status_check;
ALTER TABLE task_order ADD CONSTRAINT task_order_status_check CHECK (status IN
    ('SENT', 'ACCEPTED', 'REJECTED', 'NO_RESPONSE', 'COMPLETED', 'FAILED', 'CANCELLED', 'LOST'));
