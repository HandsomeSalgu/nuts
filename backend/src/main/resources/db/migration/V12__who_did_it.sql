-- 누가 했는지 (ERD 3.2·3.6·5.4)
-- 결과 확인·점검 처리, 운영자 조작, 서버 밖 개입 기록에서
-- 인증 뒤로 미룬 칼럼이다. 계정은 지우지 않으므로(app_user.enabled) 외래키 인덱스는 두지 않는다.
-- 이 마이그레이션 전에 남긴 기록은 비어 있으므로 NOT NULL 로 강제하지 않는다.

ALTER TABLE task
    ADD COLUMN reviewed_by            BIGINT REFERENCES app_user (id),
    ADD COLUMN inspection_resolved_by BIGINT REFERENCES app_user (id),
    -- 사람은 결과 확인·점검 처리를 남길 때만 함께 들어간다
    ADD CONSTRAINT task_reviewed_by_check CHECK (reviewed_by IS NULL OR reviewed_at IS NOT NULL),
    ADD CONSTRAINT task_inspection_resolved_by_check CHECK (
        inspection_resolved_by IS NULL OR inspection_resolved_at IS NOT NULL);

ALTER TABLE operator_action
    ADD COLUMN user_id BIGINT REFERENCES app_user (id),
    -- 서버가 보낸 pause(source = SERVER, 통신 규격 6.4)는 사람이 한 조작이 아니다
    ADD CONSTRAINT operator_action_user_check CHECK (source = 'OPERATOR' OR user_id IS NULL);

ALTER TABLE task_intervention
    ADD COLUMN recorded_by BIGINT REFERENCES app_user (id);
