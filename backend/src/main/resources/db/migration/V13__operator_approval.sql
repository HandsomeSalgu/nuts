-- 운영자 승인 서버 단계 (아키텍처 개정 E 3-3, 통신 규격 R-3, task-state.md 7장)
-- 판정이 풀림(LOOSE)이면 정비 지시를 보내기 전에 운영자 승인을 기다린다. 설정(a201.approval.required)으로 끌 수 있고,
-- 켰는지는 작업을 만들 때 작업에 옮겨 둔다. 이 마이그레이션 전에 만든 작업은 승인 없이 진행했으므로 false 다.

ALTER TABLE task
    ADD COLUMN approval_required       BOOLEAN NOT NULL DEFAULT false,
    -- 진행 중인 서버 단계 (task-state.md 7.4). 없으면 비어 있다. 기준선 확인(-153)을 구현하면 값을 더한다
    ADD COLUMN server_stage            VARCHAR(20),
    ADD COLUMN server_stage_started_at TIMESTAMPTZ,
    -- 비어 있으면 승인·거절 전
    ADD COLUMN approval_approved       BOOLEAN,
    ADD COLUMN approval_note           VARCHAR(500),
    ADD COLUMN approval_decided_at     TIMESTAMPTZ,
    -- 계정은 지우지 않으므로(app_user.enabled) 외래키 인덱스는 두지 않는다 (V12 와 같다)
    ADD COLUMN approval_decided_by     BIGINT REFERENCES app_user (id),
    ADD CONSTRAINT task_server_stage_check CHECK (server_stage IN ('APPROVAL')),
    ADD CONSTRAINT task_server_stage_started_check CHECK (
        (server_stage IS NULL) = (server_stage_started_at IS NULL)),
    -- 서버 단계는 끝나지 않은 작업에만 있다. 승인 대기 중에 멈춘 작업(HALTED)도 재개하면 이어서 기다린다
    ADD CONSTRAINT task_server_stage_status_check CHECK (
        server_stage IS NULL OR status IN ('RUNNING', 'HALTED')),
    -- 승인·거절은 승인을 거치는 작업에, 기다리는 동안 한 번만 남긴다. 남기면 승인 단계가 끝난다
    ADD CONSTRAINT task_approval_check CHECK (
        (approval_approved IS NULL AND approval_note IS NULL AND approval_decided_at IS NULL
            AND approval_decided_by IS NULL)
        OR (approval_approved IS NOT NULL AND approval_decided_at IS NOT NULL AND approval_required
            AND server_stage IS NULL));
