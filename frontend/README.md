# 관제 화면 (frontend)

설비·로봇·작업 상태와 카메라 영상을 한 화면에서 보고 작업을 중단·재개하는 관제 웹 (FR-21, FR-23).
기준 명세는 `Docs/spec/api.md`다. 데이터는 mock(기본) 또는 실제 백엔드에서 받는다.

## 실행

```bash
npm ci
npm run dev     # http://localhost:5173
npm run build
npm run lint
npm test        # 단위 테스트 (vitest). make check 도 frontend/ 가 바뀌면 lint·build·test 를 돌린다
```

### 모드

| 모드 | 실행 | 로그인 |
| --- | --- | --- |
| mock (기본) | `npm run dev` | 처음부터 로그인한 상태. 로그아웃하면 아무 이름으로 다시 로그인한다 |
| 로컬 백엔드 | 아래 백엔드를 띄운 뒤 `VITE_DATA_SOURCE=api VITE_DEV_LOGIN=true npm run dev` | 등록된 GitLab username 으로 개발용 로그인 |
| 서버 (dev·운영) | `npm run build` 결과를 Caddy 가 내보낸다 (dev 는 `--base=/dev/`) | GitLab 로그인 |

로컬 백엔드 (`backend/README.md` 로컬 실행). 로그인할 계정은 `INITIAL_ADMIN_GITLAB_USERNAME` 이 처음 뜰 때 만든다.

```bash
cd ../backend
docker compose up -d
AUTH_DEV_LOGIN=true INITIAL_ADMIN_GITLAB_USERNAME=<GitLab username> ./gradlew bootRun
```

- 개발 서버가 `/api`, `/ws` 를 `http://localhost:8080` 으로 넘긴다 (`vite.config.ts`). 다른 주소면 `VITE_PROXY_TARGET`.
- 화면과 백엔드가 같은 출처가 되어 세션 쿠키가 붙고, `/ws/control` 의 같은 출처 검사도 통과한다.
### dev 서버(EC2)에 붙이기

로컬 백엔드 없이 dev 서버의 실제 데이터로 확인한다. dev 서버는 개발용 로그인이 꺼져 있어 GitLab 로그인을 쓰고,
로그인 쿠키가 서버 도메인에 생기므로 한 번 `localhost` 로 옮겨 준다.

1. dev 서버에 내 GitLab 계정이 등록돼 있어야 한다 (관리자가 API 9.4 로 등록). 안 돼 있으면 로그인 뒤 `?error=NOT_REGISTERED` 로 돌아온다.
2. 실행 (bash)
   ```bash
   VITE_DATA_SOURCE=api VITE_PROXY_TARGET=https://example.com/dev npm run dev
   ```
   프록시가 `/api/x` → `/dev/api/x` 로 넘기고, 서버 쿠키 경로 `/dev` 를 `/` 로, `Origin` 을 서버 주소로 바꾼다 (`vite.config.ts`).
3. 화면의 "GitLab으로 로그인" 을 누른다. 이 모드에서는 버튼이 프록시를 거치지 않고 서버 주소
   (`https://example.com/dev/api/auth/oauth2/authorization/gitlab`)로 바로 간다. 로그인은 시작할 때 서버 세션에 둔 값을
   돌아올 때 확인하는데, 프록시로 시작하면 그 쿠키가 localhost 에 생겨 `?error=GITLAB_ERROR` 로 끝나기 때문이다.
   GitLab 을 거쳐 `https://example.com/dev/` 에서 끝난다. `"instance":"/"` 인 401 JSON 이 보이면 성공이다
   (관제 화면을 아직 서버에 올리지 않았다). `/dev/login?error=…` 로 가면 실패이고, 이유는 `?error=` 값이다.
4. 그 탭의 개발자 도구 → Application → Cookies → `https://example.com` 에서 경로가 `/dev` 인 세션 쿠키(HttpOnly)의 이름과 값을 본다.
5. `http://localhost:5173` 탭의 같은 화면에서 쿠키를 같은 이름·값, 경로 `/` 로 추가하고 새로 고친다.

세션 쿠키는 내 로그인 그 자체라 다른 사람에게 보내거나 파일·채팅에 남기지 않는다. 확인이 끝나면 로그아웃한다.

## 서버 배포 (dev·운영)

`infra/deploy/deploy.sh` 가 백엔드 배포 뒤에 Node 컨테이너에서 빌드해 서버의 `~/a201-web/dev`(또는 `prod`)에 두고,
Caddy 가 그 폴더를 내보낸다. 즉 Jenkins `a201-dev-deploy` 의 "지금 빌드"가 화면까지 올린다 (운영은 release 배포 때).
dev 배포 때 `deploy.sh` 가 서버 저장소를 `git pull` 하고 Caddy 도 갱신(필요하면 재생성, 아니면 reload)하므로 서버에서 따로 할 일은 없다.
화면 빌드가 실패해도 백엔드 배포는 유지되고 이전 화면이 남는다. 아래는 이 구성이 지키는 규칙이다.

| 항목 | dev | 운영 |
| --- | --- | --- |
| 화면 주소 | `https://example.com/dev/` | `https://example.com/` |
| 빌드 | `npm ci && npm run build -- --base=/dev/` | `npm ci && npm run build` |
| 결과물 | `frontend/dist/` (정적 파일) | 같음 |
| 서버 `.env` | `AUTH_SUCCESS_URL=/dev/`, `AUTH_FAILURE_URL=/dev/login` | `AUTH_SUCCESS_URL=/`, `AUTH_FAILURE_URL=/login` |

- **백엔드와 같은 도메인이어야 한다.** 로그인은 세션 쿠키라 다른 도메인·포트에 올리면 쿠키가 붙지 않는다 (API 9.1).
- **API·실시간 연결은 "화면 주소 + `/api`", "화면 주소 + `/ws/control`" 로 부른다** (`src/api/http.ts` 의 `BASE`).
  그래서 화면 주소는 백엔드가 있는 경로와 같아야 한다: dev 는 `/dev/` (백엔드 `/dev/api`), 운영은 `/` (백엔드 `/api`).
  다른 주소로 올리려면 프론트를 먼저 고쳐야 한다.
- Caddy 는 백엔드 경로(`/api/*`, `/ws/*`, `/health`)와 다른 서비스 경로(`/jenkins*`, `/mqtt`, `/bot/*`, dev 는 `/dev/` 아래 같은 경로)를
  지금처럼 두고, **그 밖의 경로만** `dist/` 로 보낸다. 없는 파일은 `index.html` 로 보낸다 (GitLab 로그인 실패 주소 `/login` 등).
- 배포 확인: 화면 주소 접속 → GitLab 로그인 → 관제 화면이 뜨고 상단이 "연결됨".

## 원격 조작 화면 (서버 경로 -207)

`#/robots/mm-01/teleop` (로봇 상세 → "원격 조작"). 손목 카메라 영상을 눌러 점을 고르고 "이동"(스페이스바)을 누르고 있으면
팔이 공구를 수직으로 세우며 그 점 바로 위 3 cm 로 간다 (로봇 쪽 -68, `robot/src/mm_teleop/README.md` 질문 18~26). 관절·TCP 조그도 같은 세션에서 한다
(키는 `teleop_keyboard.py` 와 같다: 관절 `Q/A W/S E/D R/F` (윗줄 들어 올림 −, 아랫줄 숙임 +, 11/16 바꿈), `M` 으로 TCP, `1`~`9` 속도, `H` 누르고 있는 동안 시작 자세로. 시작 자세 값은 `src/teleop/jog.ts` `HOME_POSE` 와 `keyboard_jog.py` 가 같아야 한다).

- **기본(운영·dev 서버 빌드)은 서버를 거친다** (`src/teleop/server.ts`, -207). 세션 시작·끝과 위치 찾기는 HTTP
  (`POST`·`DELETE /api/robots/{id}/teleop`, `POST .../teleop/locate`, API 명세 8.6), 명령과 로봇 상태·공구 축·관절 값은
  WebSocket `/ws/teleop?robot_id=`(10.4), 영상은 서버 중계 `/api/robots/{id}/video?camera=wrist|front`(8.4)다.
  서버가 MQTT 로 로봇에 넘긴다 (원격 조작 규격 v0.7). 화면은 브로커·로봇에 바로 붙지 않는다 (API 2.1).
  - "연결"은 `/ws/teleop` 을 연다. 서버의 `hello` 를 받아야 연결됨이다. 끊기면 서버가 그 세션을 끝내므로 다시 연결하고 세션을 새로 연다
    (자동으로 다시 붙지 않는다, rosbridge 와 같다).
  - 세션 ID 는 화면이 만든다(`web-<시각>`). 거절 사유: 서버(`TELEOP_ACTIVE` 다른 세션, `ROBOT_OFFLINE`, `ROBOT_BUSY` 작업 중,
    `ROBOT_NO_RESPONSE`)와 로봇(`TELEOP_REJECTED` 의 `reason`: `NOT_IDLE`, `DRIVER_NOT_READY`, `ARM_POWER_FAILED`)을 그대로 보인다.
  - mock 데이터 모드(`VITE_DATA_SOURCE` 없음)에서는 서버가 없어 안내만 보인다.
  - dev 서버에 붙여 보기: `VITE_DATA_SOURCE=api VITE_PROXY_TARGET=https://example.com/dev npm run dev` (로그인은 아래
    'dev 서버에 붙이기'). 로봇이 dev 브로커에 `mm-01` 로 붙어 있어야 한다 (Pi 자동 시작, `robot/rpi/README.md`).
- **개발·작업대 모드**: `VITE_TELEOP_SOURCE=rosbridge` 면 로봇 rosbridge·web_video_server 에 바로 붙는다 (`src/teleop/rosbridge.ts`).
  `VITE_TELEOP_SOURCE` 없이 빌드하면 rosbridge 코드는 번들에서 빠진다.
- 로봇 쪽: `ros2 launch robot_moveit_config teleop_real.launch.py camera:=true touch:=true` (rosbridge 9090, web_video_server 8080).
  Pi 자동 시작(`mm_bringup robot.launch.py`)이면 따로 띄우지 않는다.
  **실물 시험 순서**(Pi 배포·실행, Pi 주소, 읽기만으로 정확도 확인 → 실물 이동)는 `robot/src/mm_teleop/README.md` '터치 이동 실물 시험'.
- rosbridge 모드 실행:
  ```bash
  VITE_TELEOP_SOURCE=rosbridge npm run dev   # mock 데이터로 로그인한 채 뜬다
  ```
  화면에서 rosbridge 주소(`ws://<Pi>:9090`)와 영상 주소(`http://<Pi>:8080`)를 넣고 연결 → 세션 시작.
  처음 값은 `VITE_ROSBRIDGE_URL`·`VITE_ROBOT_VIDEO_URL`(기본 localhost)이고, 마지막에 쓴 값은 브라우저에 남는다.
  실물 Pi 에 붙을 때는 `VITE_ROBOT_VIDEO_TYPE=ros_compressed` 를 더한다. web_video_server 가 영상을 다시 압축하지 않고
  카메라 노드가 낸 JPEG(녹화와 같은 것)를 그대로 넘겨 Pi CPU 를 아낀다. 시뮬레이션(Isaac)은 압축 토픽이 없어 기본(mjpeg)으로 둔다.
- **누르고 있는 동안만 움직인다.** 키·버튼을 떼거나, 창이 포커스를 잃거나, 탭이 가려지거나, 포인터가 버튼 밖으로 나가면 뗀 것으로 본다.
  Cmd·Ctrl·Alt 를 누르면 모두 뗀 것으로 본다 (macOS 는 Cmd 를 누른 채 뗀 키의 keyup 을 보내지 않는다). 키 반복은 새로 누른 것으로
  보지 않는다. 세션 중에는 누르지 않아도 20 Hz 로 0 명령을 보낸다 (세션 유지와 재무장). 세션을 끝내거나 연결을 끊을 때 마지막으로 0 명령을 보낸다.
- 망이 막혀 보내지 못한 데이터가 1 KB 넘게 쌓이면 새 명령을 쌓지 않고 버린다. 쌓인 명령이 손을 뗀 뒤 도착해 팔을 움직이지 않게 하려는 것이고,
  버리면 로봇은 끊김으로 멈춘다. 다만 OS·rosbridge 안에서 늦어진 명령은 막지 못한다 (로봇 쪽은 받은 시각으로만 끊김을 본다).
- **멈춤 규칙은 로봇에 있다.** 명령이 0.25 s 끊기면 `teleop_node` 가 멈추고 5 s 뒤 세션을 끝낸다. 속도 상한·관절 범위·작업 공간도
  로봇이 건다. 이 화면은 입력만 만든다. 화면을 떠나면 보내기를 멈추고 세션을 끝낸다.
- 영상 위: 하늘색 선은 공구 축, 노란 십자는 축이 표면과 만나는 곳(`/teleop/aim`), 원은 누른 곳(초록 = 갈 수 있음, 빨강 = 못 감).
  누른 곳 표시는 팔이 0.01 rad 넘게 움직이면 지운다 (손목 카메라라 영상이 바뀌어 어긋난다). 도착(`reached`)하면 십자가 누른 물체 위에 와야 한다.
- 연결만 하고 세션 없이 영상을 눌러도 위치(점 좌표, 갈 수 있는지)를 볼 수 있다. 팔은 움직이지 않는다 (작업대 정확도 1단계, 질문 22-1).

11/11 PC 스모크 (실물 없음, ROS Humble, headless 브라우저): `teleop_node`·`touch_target`·robot_state_publisher(실물 URDF)에 가짜 팔(목표를 그대로 따라감),
카메라 앞 0.20 m 가짜 깊이 평면, 가짜 색 영상, rosbridge·web_video_server 를 붙였다.
- 연결 → 영상(640×480) → 세션 없이 영상을 누르자 "갈 수 있음", 점·거리 200 mm·목표 TCP 표시. 세션 시작 뒤 "움직일 수 있음"까지 0.06 s.
- 스페이스바를 누르고 있자 4.5 s (속도 0.3) 만에 "도착", 제한 없음. 그 자세에서 공구 축이 화면에 보인 점에서 0.74 mm (점 표시가 0.1 mm 단위),
  점이 TCP 앞 30.4 mm, 기울기 −0.200 → −0.202 rad. 누른 곳 표시는 팔이 움직이자 지워졌다. 떼자 "도착"이 풀림.
- 멈춤: `Q` 를 떼면, 누른 채 창 포커스를 잃으면, 누른 채 Cmd 를 누르면, 화면 버튼을 누른 채 포인터가 버튼 밖으로 나가면 모두 바로 섰다.
- `M` 으로 TCP 조그 전환, 세션 끝 뒤 "세션 없음". 브라우저 콘솔 오류 없음.

정해진 것 (2026-11-11, HW):

| 질문 | 정함 |
| --- | --- |
| 1 조작 범위 | 터치 이동 + 관절·TCP 조그를 한 화면에. 주축(5번)은 넣지 않는다 |
| 2 이동 입력 | 화면 "이동" 버튼과 스페이스바. 떼면 멈춘다 |
| 3 빠르기 | 조그와 같은 속도 비율 하나, 처음 0.3 (작업대 절차 1~3) |
| 4 영상 표시 | 누른 곳은 팔이 움직이기 전까지만, 그 뒤는 공구 축 십자로 확인. 로봇 쪽은 고치지 않는다 |
| 5 스택 | 관제 웹 화면으로 만들고 전송만 갈아 끼운다. rosbridge 로 작업대 확인을 먼저 하고 그 결과로 T-13 을 정한다 |
| 6 위치 | 로봇 아래 페이지 `#/robots/{id}/teleop`. 키는 이 페이지에서만 받는다 |
| 7 켜기 | `VITE_TELEOP_SOURCE=rosbridge`. 주소는 화면에서 바꾸고 연결 중에는 잠근다 |
| 8 검사 | vitest (`npm test`). `make check` 는 `scripts/check.d/frontend.sh` |
| 9 스모크 | PC 에 rosbridge·web_video_server 를 깔고 가짜 팔·영상으로 브라우저에서 확인 |

구현에서 정한 것: 세션은 "세션 시작" 버튼으로 연다 (페이지를 열기만 해서는 팔을 잡지 않는다). 이동과 조그를 함께 누르면 0 명령.
새 점을 누르면 이동 중이던 것을 떼고, 위치 결과가 온 때에도 다시 뗀다 (결과를 보고 다시 눌러야 간다). 연결을 끊으면 고른 점을 지운다.
`Esc` 는 고른 점 지우기. 고른 점은 팔이 움직여도 남는다 (팔 받침 기준이라 조그로 다른 곳에 갔다가 이동을 누르면 돌아간다, 질문 4).

## 진동 그래프·주의/경고

설비 상세(`#/equipment/{id}`)의 진동 그래프와, 진동 주의·경고를 화면 곳곳에 보이는 것.

- 그래프는 처음·범위를 바꿀 때·다시 연결했을 때 6.5 `GET /api/equipment/{id}/vibration` 으로 읽고,
  `equipment.vibration` 이 오면 점을 이어 붙인다. 센서(S_A·S_B)마다 선 하나, y 축은 이상 점수 또는 가속도 RMS 하나.
- 주의·경고는 구간 배경과 점, 범례·툴팁·표의 글자로 함께 보여 준다 (색만으로 구분하지 않는다).
  설비 카드·정보 패널의 왼쪽 띠, 대시보드 KPI "진동 주의·경고", 상단 띠(경고 설비와 새 이상 이벤트)에도 나온다.
- 센서 색은 `--series-1`·`--series-2` (`index.css`). 상태색(초록·주황·빨강)과 겹치지 않게 골랐다.
- **명세 변경안(박윤진 확인 대기)을 미리 받는다.** 6.5 `features.threshold` 와 `equipment.vibration` 의 `samples` 는
  타입에 선택 필드로만 있다. 서버가 보내기 전에는 메시지마다 마지막 점부터 6.5 로 이어 읽고 임계값 점선을 그리지 않으며,
  서버가 보내기 시작하면 고치지 않아도 메시지의 `samples` 를 바로 붙이고 점선을 그린다.
  mock 에서는 개발 메뉴의 "진동 변경안 켜기/끄기" 로 두 경우를 본다.

| 파일 | 내용 |
| --- | --- |
| `src/VibrationChart.tsx` | 그래프 패널 (Recharts): 범위·값 고르기, 범례, 툴팁, 표로 보기 |
| `src/control/vibration.ts` | 점 합치기·주의/경고 구간·그래프 줄 만들기 (순수 함수, `vibration.test.ts`) |
| `src/control/queries.ts` `useVibrationHistory` | 6.5 읽기와 실시간 이어 붙이기 |
| `src/mock/vibration.ts` | mock 진동 요약: 7초마다 S_A·S_B, 약 8분마다 이상 구간, 정상은 10초에 1개 저장 (6.4 규칙) |

## 카메라 영상

대시보드와 로봇 상세의 카메라 칸. 머리 C920(`front`)과 손목 D405 색 영상(`wrist`)을 **둘 다** 나란히 보거나 **하나씩** 본다 (NFR-06, 11/13 변경).

- 영상은 서버 중계 API 8.4 `GET /api/robots/{id}/video?camera=front|wrist` 를 `<img>` 로 띄운다 (MJPEG, 세션 쿠키).
- 둘 다 보기에서 서버가 `VIDEO_BUSY`(동시 영상 4개 상한)로 거절하면 **하나씩 보기로 바꾸고** 안내한다. '둘 다'를 다시 누르면 푼다.
- 로봇이 끊기거나 탭을 보지 않으면 영상을 닫아 로봇 Pi 부하를 줄이고, 다시 연결되면 자동으로 연다. 영상이 멈추면 칸 아래 **다시 연결**.
- 보기 방식·고른 카메라는 브라우저에 기억한다 (`localStorage`).
- mock 은 영상이 없어 안내만 보인다.

**dev 서버에서 보이려면** (화면 밖 준비, 아래가 다 돼야 영상이 나온다)

| 준비 | 담당 |
| --- | --- |
| 로봇 Pi: D405(`realsense2_camera`, `/wrist/color/image_raw`)·C920 ROS 노드와 `web_video_server`(8080)를 늘 띄우는 launch. C920 노드는 아직 없다 | 로봇 SW |
| 서버가 로봇 web_video_server 에 닿는 길 (EC2 는 로봇 망에 직접 닿지 못한다. Tailscale 또는 시연장 로컬 서버, 통신 규격 D-15) | 인프라 |
| 서버 `.env`: `ROBOT_VIDEO_URL`, `ROBOT_VIDEO_FRONT_TOPIC`, `ROBOT_VIDEO_TYPE`(실물 Pi 는 `ros_compressed`, 시뮬레이션은 비움) | 인프라·백엔드 |

**로봇과 같은 망에서 서버 없이 확인** (개발 서버만): 로봇 web_video_server 를 바로 본다. mock 데이터와 함께 써도 된다.

```bash
VITE_CAMERA_SOURCE=direct VITE_ROBOT_VIDEO_URL=http://<로봇 IP>:8080 npm run dev
# 머리 카메라 토픽은 /head_camera/image_raw(-194). 다르면 VITE_CAMERA_FRONT_TOPIC=<토픽>
# 실물 Pi 면 VITE_ROBOT_VIDEO_TYPE=ros_compressed 를 더한다 (Pi 가 영상을 다시 압축하지 않는다)
```

| 파일 | 내용 |
| --- | --- |
| `src/CameraView.tsx` | 카메라 칸: 보기 방식·카메라 고르기, 영상 칸, 오류 안내와 다시 연결 |
| `src/control/camera.ts` | 보기 규칙과 오류 문장 (순수 함수, `camera.test.ts`) |
| `src/api/video.ts` | 영상 주소(서버 중계·직접 연결)와 오류 원인 읽기 |

## 구조

| 파일 | 내용 |
| --- | --- |
| `src/api/types.ts` | API 응답 타입 (명세 그대로 snake_case) |
| `src/api/source.ts` | `DataSource`: 화면이 데이터를 가져오는 인터페이스. 로그인(`me`·`devLogin`·`logout`)도 여기 있다 |
| `src/api/http.ts` | 실제 백엔드. 상태를 바꾸는 요청에 `X-XSRF-TOKEN` 헤더를 붙이고, 401 이면 로그인 화면으로 돌려보낸다 |
| `src/mock/fakeServer.ts`, `fixtures.ts`, `vibration.ts` | 백엔드 없이 같은 모양의 데이터를 내는 가짜 서버 |
| `src/control/useAuth.ts`, `src/Login.tsx` | 로그인 상태와 로그인 화면 (API 9.1) |
| `src/control/useControl.ts`, `state.ts`, `queries.ts` | 실시간 연결(`/ws/control`)과 화면 상태, 작업·진동 기록 조회 |
| `src/control/vibration.ts`, `src/VibrationChart.tsx` | 진동 그래프 (위 "진동 그래프·주의/경고") |
| `src/CameraView.tsx`, `src/control/camera.ts`, `src/api/video.ts` | 로봇 카메라 영상 (위 "카메라 영상") |
| `src/TaskControls.tsx`, `src/control/taskControls.ts` | 작업 중단·재개·종료 버튼 (API 4.5~4.7, -116). 대시보드·작업 목록·로봇 상세는 중단·재개, 작업 상세는 종료까지 (화면 안에서 한 번 더 확인). 결과는 `operator_action.updated` 로 버튼 아래에 보인다 |
| `src/App.tsx`, `src/pages/*` | 화면. 로그인한 뒤에만 실시간 연결을 연다 |
| `src/teleop/*`, `src/pages/Teleop.tsx` | 원격 조작: 메시지(`protocol.ts`), 키·버튼 → 명령(`jog.ts`), 화소 변환(`geometry.ts`), 세션과 20 Hz 보내기(`controller.ts`), 전송(`link.ts`, 서버 `server.ts`, 개발용 `rosbridge.ts`), 영상 위 그리기(`overlay.ts`) |

mock 일 때 상단의 개발 메뉴로 관제·로봇 연결 끊김과 작업 멈춤, 진동 명세 변경안 켜기·끄기를 흉내 낼 수 있다.
