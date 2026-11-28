-- 끝 보고(ORDER_FINISHED) 누락 표시 (통신 규격 6.4, API 4.2 order_result_overdue)
-- 로봇 state 에는 지시가 끝났다고 나오는데 끝 보고가 오지 않으면 관제에 알린다. 작업 상태와 지시 상태는 바꾸지 않는다.

ALTER TABLE task_order
    -- 로봇 state 에 이 지시가 끝났다고 처음 보인 서버 시각. 끝 보고를 기다리는 시간을 여기서부터 센다.
    -- 끝 보고가 먼저 왔으면 비어 있다
    ADD COLUMN finish_seen_at    TIMESTAMPTZ,
    -- 끝 보고가 늦다고 관제에 표시한 시각. 끝 보고가 뒤에 와도 지우지 않는다
    ADD COLUMN result_overdue_at TIMESTAMPTZ,
    -- 표시는 로봇이 끝냈다고 알린 지시에만 한다
    ADD CONSTRAINT task_order_result_overdue_check CHECK (
        result_overdue_at IS NULL OR finish_seen_at IS NOT NULL);
