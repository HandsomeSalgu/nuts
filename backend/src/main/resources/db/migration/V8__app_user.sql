-- 운영자·관리자 계정 (ERD 5.3)
-- 로그인은 GitLab OAuth 라 비밀번호를 두지 않는다 (API 9.1, A-20).
-- 처음 쓸 관리자는 서버가 뜰 때 .env 값으로 만든다 (InitialAdmin). 마이그레이션에 계정을 넣지 않는다.
-- 값 목록(CHECK)은 Java enum 과 같아야 한다. TaskSchemaTests 가 확인한다.
CREATE TABLE app_user (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    -- 관리자가 등록한 GitLab username. 소문자로 저장한다
    gitlab_username VARCHAR(255) NOT NULL,
    -- GitLab 사용자 번호. 첫 로그인 때 채우고, 그 뒤로는 이 값으로 찾는다
    gitlab_user_id  BIGINT,
    display_name    VARCHAR(50)  NOT NULL,
    role            VARCHAR(20)  NOT NULL,
    -- 계정은 지우지 않고 끈다 (operator_action.user_id 등이 가리킨다)
    enabled         BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL,
    CONSTRAINT app_user_gitlab_username_uk UNIQUE (gitlab_username),
    CONSTRAINT app_user_gitlab_user_id_uk UNIQUE (gitlab_user_id),
    CONSTRAINT app_user_gitlab_username_check CHECK (gitlab_username = lower(gitlab_username)),
    CONSTRAINT app_user_role_check CHECK (role IN ('OPERATOR', 'ADMIN'))
);
