-- 로봇이 보낸 이벤트(통신 규격 4.3)를 받은 기록 (ERD 3.5)
-- 값 목록(CHECK)은 Java enum 과 같아야 한다. TaskSchemaTests 가 확인한다.

-- 로봇은 재연결 때 쌓인 이벤트를 다시 보낸다. eventId 로 중복을 거르고(통신 규격 6.2),
-- 지시마다 받은 이벤트 수를 세어 ORDER_FINISHED 의 eventCount 와 맞춘다(통신 규격 4.3).
-- 서버가 재시작해도 거를 수 있게 DB 에 둔다. 지우지 않는다 (로봇 1대, 작업당 수십 행).
CREATE TABLE received_robot_event (
    -- 로봇이 만드는 UUID
    event_id     VARCHAR(64) PRIMARY KEY,
    robot_id     VARCHAR(30) NOT NULL,
    -- 관련 지시. 길이는 task_order.order_id 와 같다. FAULT·STOP_* 는 실행 중인 지시가 없으면 비어 있다
    order_id     VARCHAR(30),
    type         VARCHAR(30) NOT NULL,
    received_at  TIMESTAMPTZ NOT NULL,
    -- 그 지시의 다른 이벤트를 아직 다 받지 못해 넘기지 않은 ORDER_FINISHED 의 원문. 넘기면 비운다
    held_payload TEXT,
    CONSTRAINT received_robot_event_type_check CHECK (type IN
        ('STEP_STARTED', 'STEP_FINISHED', 'ORDER_FINISHED', 'INSPECTION_RESULT', 'BIT_CHANGE_RESULT',
         'FASTEN_RESULT', 'FAULT', 'STOP_ENTERED', 'STOP_CLEARED'))
);

CREATE INDEX received_robot_event_order_idx ON received_robot_event (order_id);
CREATE INDEX received_robot_event_held_idx ON received_robot_event (received_at) WHERE held_payload IS NOT NULL;
