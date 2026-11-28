# infra

EC2(`example.com`) 서버 구성. 설계는 "인프라 아키텍처 구상"을 따른다.
서버에서 직접 고치지 말고 이 폴더를 고친 뒤 서버에서 `git pull` 한다.
서버의 `~/nuts` 은 항상 `develop` 브랜치에 둔다. 배포·테스트는 옆의 `~/a201-build/` 에서 따로 체크아웃한다.

## 브랜치와 환경

| 브랜치 | 역할 | Jenkins | 공개 경로 |
|---|---|---|---|
| `develop` | 최종 병합 브랜치 | 검사·빌드·테스트만 (배포 없음) | - |
| `release` | 운영 브랜치, 버전은 태그로 남긴다 | 검사·빌드·테스트 → 운영(`a201-prod`) 배포 | `/api`, `/bot` |
| 그 밖 | 기능 브랜치 | 빌드하지 않음 | - |

빌드가 너무 잦아 기능 브랜치는 빌드하지 않고, 배포는 release 병합 때만 한다.
dev 환경(`a201-dev`, `/dev/*`)은 통합 테스트용이다. 자동으로 갱신하지 않고, 필요할 때 Jenkins
`a201-dev-deploy` 잡의 "지금 빌드"로 develop 최신 커밋을 배포한다. 배포하면 Mattermost에 알림이 간다.
`main` 은 쓰지 않는다. 브랜치 규칙은 [`Docs/GIT_CONVENTION.md`](../Docs/GIT_CONVENTION.md).

```bash
cd ~/nuts && GIT_LFS_SKIP_SMUDGE=1 git pull
cd infra && docker compose up -d --build   # 바뀐 서비스만 다시 만든다
```

| 파일 | 내용 |
|---|---|
| `docker-compose.yml` | 공용: Caddy(80/443) + Jenkins |
| `jenkins/Dockerfile` | Jenkins 공식 이미지 + 검사 도구(ruff, gitleaks, python3, uv). 버전은 팀 로컬과 맞춘다 |
| `jenkins/notify-mm.sh` | 빌드 결과를 Mattermost로 알림 (성공·실패 모두) |
| `caddy/Caddyfile` | 경로별 프록시 (`/health`, `/jenkins`, `/api`, `/mqtt`, `/bot`, `/dev/*`, 이후 `/ws/robot` …)와 관제 화면 정적 파일(`~/a201-web/dev`·`prod`, `deploy.sh` 가 채움) |
| `app/compose.yml` | 환경별 앱: 백엔드 + PostgreSQL + MQTT 브로커(EMQX) + 수정 요청 봇. `-p a201-dev` / `-p a201-prod` 로 분리 |
| `app/emqx/` | EMQX 계정·토픽 권한 (`start.sh`, `cluster.hocon`, `acl.conf`) |
| `app/.env.example` | 환경별 `.env.dev`, `.env.prod` 의 키 목록 (값은 서버에만, 권한 600) |
| `deploy/deploy.sh` | 호스트 작업: 배포(`dev`·`prod`, dev 는 관제 화면 빌드와 Caddy 갱신 포함), 백엔드 테스트(`test`), DB 백업(`backup`) |
| `Jenkinsfile` | 서버 파이프라인: 검사 → 백엔드 빌드 → 테스트 → (release만) 운영 배포 → 알림 |
| `Jenkinsfile.backup` | 매일 새벽 DB 백업 → 알림 |
| `Jenkinsfile.dev-deploy` | 버튼으로 develop 최신 커밋을 dev 환경에 배포 → 알림 |

## 설계 문서와 달라진 점

- 백엔드는 Spring Boot(Gradle) + Flyway. 마이그레이션은 백엔드 시작 시 적용된다.
- 서버 배포는 EC2 에이전트 대신 Jenkins 컨테이너 → 호스트 SSH. 배포 전용 키는 `deploy.sh` 만 실행할 수 있다.
- 백엔드 테스트(Testcontainers)는 호스트 Docker에서 돈다. 그래서 GitLab에 push한 브랜치 코드가 서버 Docker 권한으로 실행된다. push 권한은 팀원에게만 둔다.
- DB 백업은 EC2 밖 저장소가 정해질 때까지 서버 안(`~/a201-backup`, 7일)에만 둔다.
- 환경 이름은 dev·main 대신 dev·prod 이고, 운영 배포는 `release` 브랜치에서 한다 (`main` 미사용).
- Tailscale은 보류. EC2 보안그룹(22번)을 팀이 바꿀 수 없다. RPi 원격 접속 때 다시 검토한다.
- Jenkins 화면은 Caddy 뒤 `/jenkins` 로 공개되어 있다. 익명 접근·가입은 꺼 둔다.
- 배포한 백엔드의 `/health` 는 전체 상태(`UP`/`DOWN`)만 보인다. 구성 요소별 상태는 서버 안에서 `curl localhost:18080/health` 로도 같은 값만 나오므로, 자세히 보려면 백엔드 로그를 본다.

## 서버 준비 (1회)

```bash
# 1. 저장소 clone (GitLab 읽기 전용 토큰 사용) 후 공용 구성 실행
GIT_LFS_SKIP_SMUDGE=1 git clone https://github.com/HandsomeSalgu/nuts.git ~/nuts
cd ~/nuts && git config credential.helper store && chmod 600 ~/.git-credentials
cd infra && docker compose up -d --build

# 2. 환경 파일
cp app/.env.example app/.env.dev && chmod 600 app/.env.dev   # 값 채우기

# 3. 배포 전용 키 (서버에서 만들고 개인키는 Jenkins Credentials 에만 등록한 뒤 지운다)
ssh-keygen -t ed25519 -N "" -C jenkins-deploy -f ~/jenkins-deploy
```

`~/.ssh/authorized_keys` 에 공개키를 아래 형식으로 한 줄 추가한다. 이 키로는 `deploy.sh` 외에 아무것도 실행되지 않는다.

```
command="bash /home/ubuntu/nuts/infra/deploy/deploy.sh",no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty ssh-ed25519 AAAA... jenkins-deploy
```

## Jenkins 설정

1. Credentials (ID를 정확히 맞춘다)

   | ID | 종류 | 값 |
   |---|---|---|
   | `ec2-deploy` | SSH Username with private key | 사용자 `ubuntu`, 배포 전용 개인키 (마지막 줄바꿈까지) |
   | `mm-webhook` | Secret text | Mattermost Incoming Webhook URL |
   | (자유) | Username with password | GitLab 아이디 + 읽기 전용 토큰 |

2. `a201-server`: Multibranch Pipeline → Git 소스(저장소 URL, GitLab 토큰), Script Path `infra/Jenkinsfile`.
   Git 소스의 Behaviours → Add → **Filter by name (with wildcards)** → Include `develop release` 로 두 브랜치만 빌드한다.
3. `a201-backup`: Pipeline → Pipeline script from SCM(Git, 브랜치 `*/develop`), Script Path `infra/Jenkinsfile.backup`.
   처음 한 번 손으로 실행해야 매일 실행 일정이 등록된다.
4. `a201-dev-deploy`: Pipeline → Pipeline script from SCM(Git, 브랜치 `*/develop`), Script Path `infra/Jenkinsfile.dev-deploy`.
   빌드 트리거는 켜지 않는다 (버튼으로만 실행).

## MQTT 브로커 (EMQX)

로봇 상태·명령은 EMQX 를 거친다 (`Docs/spec/api.md` 2.1·9.3).

- 환경마다 브로커를 따로 띄운다. dev·prod 백엔드가 같은 로봇 이벤트를 처리하거나 둘 다 명령을 보내는 일을 막기 위해서다.
  로봇은 접속 주소로 환경을 고른다: 운영 `wss://example.com/mqtt`, dev `wss://example.com/dev/mqtt`.
- 백엔드는 같은 환경의 브로커에 서버 안에서 `tcp://emqx:1883` 로 붙는다. 1883·대시보드(18083)는 밖에 열지 않는다.
- 계정은 `.env` 가 기준이다. 브로커가 시작할 때마다 내장 DB 를 비우고 `.env` 로 다시 만든다 (`app/emqx/start.sh`).
  그래서 로봇을 더하거나 비밀번호를 바꾸면 `.env` 를 고치고 다시 배포하면 된다. 브로커가 다시 시작되면 로봇은 다시 접속한다.
- 토픽 권한은 `app/emqx/acl.conf` (api.md 9.3 표). 표에 없는 것은 모두 거부한다.

설정할 값 (`app/.env.dev`, `.env.prod`):

1. `MQTT_BACKEND_PASSWORD`, `MQTT_DASHBOARD_PASSWORD`: 각각 `openssl rand -hex 24`
2. `MQTT_ROBOT_PASSWORDS`: `mm-01:<openssl rand -hex 24>` 처럼 로봇마다 쉼표로 잇는다. 로봇에는 자기 ID 와 비밀번호만 준다
   `MQTT_EQUIPMENT_PASSWORDS`: `eq-lin-01:<openssl rand -hex 24>` 처럼 설비마다 잇는다 (설비 ID 는 `eq-` 로 시작).
   관제 PC 게이트웨이에는 자기 설비 비밀번호만 `GATEWAY_MQTT_PASSWORD` 로 준다 (`equipment/gateway/README.md`)
3. 다시 배포한 뒤 확인: `docker logs a201-dev-emqx-1 --tail 20` 에 오류가 없는지,
   `docker exec a201-dev-emqx-1 emqx ctl clients list` 에 백엔드(`backend-dev`)가 접속해 있는지 본다

`MQTT_BACKEND_PASSWORD`, `MQTT_DASHBOARD_PASSWORD` 가 없으면 배포가 시작되지 않는다. 이 변경을 처음 배포하기 전에 채운다.

## 수정 요청 봇 연결

봇은 API(`bot`), 워커(`bot-worker`), 전용 DB(`bot-db`, pgvector), 큐(`bot-redis`)로 뜬다.
환경마다 따로 설정한다 (dev 는 시험용). 값은 모두 서버 `app/.env.dev`(또는 `.env.prod`)에 넣는다 (`app/.env.example` 참고).

1. **슬래시 명령**: 통합 → 슬래시 명령어 → 추가. 트리거 `fix`, Request URL dev `https://example.com/dev/bot/commands`, 운영 `https://example.com/bot/commands`, Method POST. 발급된 토큰을 `MATTERMOST_COMMAND_TOKEN` 에, Mattermost 주소(예: `https://mattermost.example.com`)를 `MATTERMOST_URL` 에 넣는다
2. **Incoming Webhook**: 통합 → Incoming Webhook → 추가. 봇 공지를 올릴 채널을 고르고, 만든 URL 을 `MATTERMOST_WEBHOOK_URL` 에 넣는다.
   Mattermost 는 봇 계정을 만들 수 없어서 토큰 없이 슬래시 명령의 응답 주소와 이 웹훅으로만 보낸다 (명세 D-11)
3. **Jira**: API 토큰(계정 설정 → 보안)을 `JIRA_EMAIL`, `JIRA_API_TOKEN` 에. 비워 두면 이슈 검색·생성을 하지 않는다
4. **GitLab**: 읽기 전용 토큰(read_api)을 `GITLAB_TOKEN` 에. 저장소 → Webhooks 에 `https://example.com/dev/bot/gitlab` (Merge request events, Secret token = `GITLAB_WEBHOOK_SECRET`) 을 추가한다
5. `BOT_DB_PASSWORD`, `BOT_ACTION_SECRET`, `GITLAB_WEBHOOK_SECRET` 은 각각 다른 무작위 값(`openssl rand -hex 32`)으로 채운다. `-base64` 는 `/` 가 섞여 DB 접속 주소가 깨지므로 쓰지 않는다
6. 다시 배포한 뒤 확인: `curl https://example.com/dev/bot/health` → `{"status":"UP"}`, Mattermost 에서 `/fix 테스트`

담당자 표는 `bot/owners.yaml` 이다. 담당자의 `jira_account_id` 를 채우면 이슈에 담당자가 지정된다.
워커는 첫 요청 때 임베딩 모델(수백 MB)을 받아 `bot-models` 볼륨에 둔다.
워커는 `BOT_JIRA_POLL_SECONDS`(기본 300초)마다 봇이 만든 이슈의 Jira 상태를 확인해 진행 시작·완료를 공지한다.

## GitLab 웹훅

push하면 Jenkins가 바로 브랜치를 다시 확인하게 한다 (없으면 Jenkins가 5분마다 확인).

1. Jenkins 관리 → 보안 → Git plugin notifyCommit access tokens → Add new access token
2. GitLab 저장소 → Settings → Webhooks
   - URL: `https://example.com/jenkins/git/notifyCommit?url=https://github.com/HandsomeSalgu/nuts.git&token=<1번 토큰>`
   - Trigger: Push events
3. Test → Push events 로 `200` 이 나오는지 확인

## 남은 일

- 로봇 작업 중이면 배포를 미루는 단계 (작업 상태 API 필요)
- 백업 파일을 EC2 밖으로 보내기, 복구 시험
- prod 환경 (`.env.prod`, `APP_ENV=prod`, `BACKEND_HOST_PORT=18081`)
