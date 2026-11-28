-- 운영자의 중단·재개·종료 요청과 로봇의 응답 (ERD 5.4, API 4.5~4.7)
-- 값 목록(CHECK)은 Java enum 과 같아야 한다. TaskSchemaTests 가 확인한다.
-- 누가 했는지(user_id → app_user)는 인증 뒤에 더한다.

CREATE TABLE operator_action (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    task_id       BIGINT      NOT NULL REFERENCES task (id),
    action        VARCHAR(20) NOT NULL,
    result        VARCHAR(20) NOT NULL,
    -- 끝난 지시를 새 지시로 재개했을 때 그 지시. 결과는 그 지시의 수락·거절·응답 없음을 따른다.
    -- 비어 있으면 즉시 명령(pause, resume, cancel)을 보냈거나 보내지 않은 조작이고, 즉시 명령 ID 는 ia-{id} 다.
    -- 같은 트랜잭션에서 그 지시보다 먼저 들어갈 수 있어(JPA 는 문자열 칼럼의 FK 를 몰라 넣는 순서를 맞추지 않는다) 커밋 때 확인한다.
    order_id      VARCHAR(30) REFERENCES task_order (order_id) DEFERRABLE INITIALLY DEFERRED,
    -- 로봇의 거부 이유 (actionStates.reason, rejectedOrder.reason). 값은 RS 가 정하므로 CHECK 를 두지 않는다.
    reject_reason VARCHAR(30),
    requested_at  TIMESTAMPTZ NOT NULL,
    -- 로봇이 응답한 시각, 응답 없음으로 정리한 시각, 또는 보내지 않아 바로 끝낸 시각
    responded_at  TIMESTAMPTZ,
    CONSTRAINT operator_action_action_check CHECK (action IN ('STOP', 'RESUME', 'ABORT')),
    CONSTRAINT operator_action_result_check CHECK (result IN ('PENDING', 'ACCEPTED', 'REJECTED', 'NO_ACK', 'NOT_SENT'))
);

CREATE INDEX operator_action_task_idx ON operator_action (task_id, requested_at);

-- 재개 버튼을 두 번 눌러도 재개가 두 번 나가지 않게, 응답을 기다리는 재개는 작업당 1건이다
CREATE UNIQUE INDEX operator_action_pending_resume_uk ON operator_action (task_id)
    WHERE action = 'RESUME' AND result = 'PENDING';
