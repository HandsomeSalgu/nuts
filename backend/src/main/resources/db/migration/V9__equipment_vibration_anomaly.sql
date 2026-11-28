-- 설비·작업 부위·진동 요약·이상 이벤트 (-102, ERD 4장)
-- 설비와 작업 부위는 관리자가 API 6.3 으로 등록한다 (C-2 나 안). 마이그레이션에 설비를 넣지 않는다.
-- 값 목록(CHECK)은 Java enum 과 같아야 한다. EquipmentSchemaTests 가 확인한다.
--
-- task.equipment_id·task.anomaly_event_id 외래키(ERD 9장 5·6번)는 아직 걸지 않는다.
-- 작업 직접 생성(API 4.1)이 등록되지 않은 설비와 임의의 이상 이벤트 번호를 받고 있어서,
-- 걸려면 작업 쪽(박윤진)과 그 동작을 먼저 맞춰야 한다.

CREATE TABLE equipment (
    -- 통신 규격의 equipment_id 문자열 (EquipmentIds: 소문자·숫자·-·_, 50자 이하)
    id         VARCHAR(50)  PRIMARY KEY,
    name       VARCHAR(100) NOT NULL,
    location   VARCHAR(100),
    -- 설비는 지우지 않고 끈다. 끈 설비는 진동 요약·이상 이벤트를 받지 않는다 (API 6.4, 7.1)
    active     BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ  NOT NULL
);

CREATE TABLE equipment_target (
    equipment_id VARCHAR(50)  NOT NULL REFERENCES equipment (id),
    target_id    VARCHAR(50)  NOT NULL,
    target_type  VARCHAR(20)  NOT NULL,
    description  VARCHAR(100),
    PRIMARY KEY (equipment_id, target_id),
    CONSTRAINT equipment_target_target_type_check CHECK (target_type IN ('BOLT', 'NUT', 'SWITCH'))
);

-- 센서별 진동 요약 (API 6.4). 정상 단계는 센서마다 10초에 1개만, 주의·경고는 모두 저장하고 지우지 않는다 (C-1).
-- PK 순서가 조회 순서다: 설비의 시간 범위(API 6.5)와 같은 측정의 재전송 무시를 인덱스 하나로 한다.
CREATE TABLE vibration_sample (
    equipment_id VARCHAR(50)      NOT NULL REFERENCES equipment (id),
    measured_at  TIMESTAMPTZ      NOT NULL,
    sensor_id    VARCHAR(20)      NOT NULL,
    source       VARCHAR(10)      NOT NULL,
    -- 기준선이 없으면 비어 있다
    level        VARCHAR(10),
    -- 운전 조건. 기준선이 속도·방향별이라 이 값 없이는 비교할 수 없다 (ERD E-12)
    shaft_rps    DOUBLE PRECISION NOT NULL,
    direction    VARCHAR(1)       NOT NULL,
    features     JSONB            NOT NULL,
    received_at  TIMESTAMPTZ      NOT NULL,
    PRIMARY KEY (equipment_id, measured_at, sensor_id),
    CONSTRAINT vibration_sample_source_check CHECK (source IN ('REAL', 'MOCK', 'SIM')),
    CONSTRAINT vibration_sample_level_check CHECK (level IN ('NORMAL', 'WARNING', 'CRITICAL')),
    CONSTRAINT vibration_sample_direction_check CHECK (direction IN ('+', '-'))
);

-- 설비 게이트웨이가 판정한 이상 이벤트 (API 7.1). 작업은 task.anomaly_event_id 로 이 행을 가리킨다.
CREATE TABLE anomaly_event (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    equipment_id VARCHAR(50)  NOT NULL REFERENCES equipment (id),
    -- 게이트웨이가 만든 UUID. 같은 값이 다시 오면 처음 처리 결과를 돌려준다
    external_id  VARCHAR(64)  NOT NULL,
    level        VARCHAR(10)  NOT NULL,
    source       VARCHAR(10)  NOT NULL,
    detail       JSONB,
    disposition  VARCHAR(20)  NOT NULL,
    detected_at  TIMESTAMPTZ  NOT NULL,
    received_at  TIMESTAMPTZ  NOT NULL,
    -- 이상 구간이 끝난 시각. 그 설비의 진동 요약이 모두 NORMAL 로 온 측정 시각을 서버가 채운다 (E-3)
    cleared_at   TIMESTAMPTZ,
    CONSTRAINT anomaly_event_external_id_uk UNIQUE (external_id),
    CONSTRAINT anomaly_event_level_check CHECK (level IN ('NORMAL', 'WARNING', 'CRITICAL')),
    CONSTRAINT anomaly_event_source_check CHECK (source IN ('REAL', 'MOCK', 'SIM')),
    CONSTRAINT anomaly_event_disposition_check CHECK (disposition IN
        ('TASK_CREATED', 'EQUIPMENT_BUSY', 'NO_TASK', 'SUPPRESSED'))
);

CREATE INDEX anomaly_event_equipment_detected_idx ON anomaly_event (equipment_id, detected_at DESC);
