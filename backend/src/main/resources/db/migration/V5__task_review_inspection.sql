-- 사람 결과 확인(FR-19)과 점검 요청 처리(FR-04) (ERD 3.2)
-- 1:1 테이블 대신 task 칼럼으로 둔다. 코드에서는 @Embedded 값 객체(TaskReview, InspectionResolution)다.
-- 누가 했는지(reviewed_by, inspection_resolved_by → app_user)는 인증 뒤에 더한다.

ALTER TABLE task
    -- 비어 있으면 확인 전
    ADD COLUMN review_passed          BOOLEAN,
    ADD COLUMN review_note            VARCHAR(500),
    ADD COLUMN reviewed_at            TIMESTAMPTZ,
    -- 비어 있으면 열린 점검 요청
    ADD COLUMN inspection_resolved_at TIMESTAMPTZ,
    ADD COLUMN inspection_note        VARCHAR(500),
    -- 결과 확인은 COMPLETED, 점검 처리는 ESCALATED 작업에만 남긴다. 둘 다 종료 상태라 상태가 다시 바뀌지 않는다
    ADD CONSTRAINT task_review_check CHECK (
        (review_passed IS NULL AND review_note IS NULL AND reviewed_at IS NULL)
        OR (review_passed IS NOT NULL AND reviewed_at IS NOT NULL AND status = 'COMPLETED')),
    ADD CONSTRAINT task_inspection_resolution_check CHECK (
        (inspection_resolved_at IS NULL AND inspection_note IS NULL)
        OR (inspection_resolved_at IS NOT NULL AND status = 'ESCALATED'));
