-- 작업의 설비·이상 이벤트 외래키 (-102, ERD 3.1)
-- 작업 표(V2)가 설비·이상 이벤트 표(V9)보다 먼저 생겨 미뤄 둔 것을 건다.
-- 등록되지 않은 설비의 작업은 서비스가 먼저 404 로 거절하고, 여기서는 DB 가 한 번 더 막는다.
-- 걸기 전에 dev DB 에 어긋난 작업이 없는지 확인했다 (2026-11-09). 어긋난 작업이 있으면 이 마이그레이션이 실패한다.

ALTER TABLE task
    ADD CONSTRAINT task_equipment_fk FOREIGN KEY (equipment_id) REFERENCES equipment (id);

-- anomaly_event_id 는 task_anomaly_event_uk 가 이미 인덱스를 만든다
ALTER TABLE task
    ADD CONSTRAINT task_anomaly_event_fk FOREIGN KEY (anomaly_event_id) REFERENCES anomaly_event (id);
