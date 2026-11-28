# 설비 게이트웨이

관제 PC에서 도는 설비 게이트웨이다 . 설비(NUCLEO #1)의 진동 블록을 분석해 요약을 서버에 HTTP로 올리고, 설비 상태와 명령은 EMQX 브로커로 주고받는다.

- MQTT: [설비 통신 규격](../../Docs/spec/equipment-protocol.md) (`connection`·`state`·`event` 발행, `cmd` 구독)
- HTTP: [API 명세](../../Docs/spec/api.md) 6.4 진동 요약, 7.1 이상 이벤트, 9.2 장치 키
- 분석: [진동 측정 설계](../../Docs/hardware_docs/docs/vibration-measurement.md) 2-4·2-6

지금은 **가짜 설비(`source = MOCK`)로만 돈다.** 시리얼 프레임(규격 Q-1)이 정해지지 않았고, 실제 설비로 명령을 넘기는 부분은 사람이 작성한다 (`gateway/equipment.py`의 `SerialEquipment`).

## 구성

| 파일 | 하는 일 |
| --- | --- |
| `gateway/app.py` | 메인 루프. 설비 poll → 명령 처리 → 구간 분석 → `state`·`event` 발행 |
| `gateway/protocol.py` | 값 목록(모드·명령·이유), 메시지 만들기, `cmd` 읽기 |
| `gateway/commands.py` | `cmd` 형식·모드·기준선 속도 검사, 결과 이벤트(`CMD_DONE`·`CMD_REJECTED`·`CMD_FAILED`), 같은 `cmdId` 재실행 막기 |
| `gateway/analysis.py` | 등속 블록 → 구간, Hann·Welch 스펙트럼, 특징값(6.4 `features`) |
| `gateway/baseline.py` | 기준선 파일, 이상 점수, 단계(`NORMAL`·`WARNING`·`CRITICAL`), 이상 판정 |
| `gateway/uploader.py` | HTTP 6.4·7.1 대기열과 재전송 (urllib) |
| `gateway/mqtt_link.py` | 브로커 연결 (paho-mqtt 2, MQTT 5, WebSocket·TLS), Last Will |
| `gateway/store.py` | SQLite: `event`·HTTP 대기열, 받은 `cmdId`와 결과 |
| `gateway/equipment.py` | 설비 인터페이스, `SerialEquipment`(빈 자리, 사람이 작성) |
| `gateway/mock_equipment.py` | 가짜 설비: 운동 흉내, 합성 진동, 풀림·고장·연결 끊김 주입 |
| `gateway/calibrate.py` | 가짜 설비로 기준선 파일 만들기 |
| `gateway/devtools/fake_backend.py` | 백엔드 6.4·7.1 끝점 흉내 |
| `gateway/devtools/server_cmds.py` | 서버 흉내: 명령 보내고 결과 기다리기 (재가동·정지 순서) |

## 로컬에서 돌려 보기

필요한 것: [uv](https://docs.astral.sh/uv/), 도커(브로커).

```bash
cd equipment/gateway
uv sync
```

```bash
docker run -d --name a201-emqx -p 127.0.0.1:1883:1883 emqx/emqx:5.8.9
```

```bash
uv run python -m gateway make-baseline --out var/baseline.json
```

```bash
uv run python -m gateway.devtools.fake_backend --port 8080
```

```bash
uv run python -m gateway run --baseline var/baseline.json --mock-loose-after 60
```

다른 터미널에서 서버처럼 명령을 보낸다 (`ENABLE` → `HOME` → `RUN 2.0`):

```bash
uv run python -m gateway.devtools.server_cmds --dup restart
```

- 등속 구간마다(가짜 설비 2rps에서 약 10초) 가짜 백엔드에 6.4가 찍힌다.
- `--mock-loose-after 60`이면 60초 뒤 모터 브래킷 풀림을 주입한다. 점수가 임계값을 연속 3번 넘으면 7.1이 한 번 나간다.
- `--mock-loose-for 120`을 같이 주면 풀림 120초 뒤 되돌린다 (수리 흉내). 진동이 정상으로 돌아오면 이상 상태가 풀려 다음 이상에서 7.1이 다시 나간다. 없으면 계속 풀린 채로 남아 재시작해야 한다.
- `server_cmds`의 `cmdId`는 실행할 때마다 현재 시각으로 바뀐다. 같은 `--task-id`로 다시 보내면 게이트웨이는 실행하지 않고 이전 결과만 다시 보낸다.
- `server_cmds stop`은 `PARK` → `DISABLE`, `server_cmds cmds STOP`처럼 하나씩도 보낼 수 있다.
- Windows 콘솔에서 한글이 깨지면 `PYTHONUTF8=1`을 붙인다.

dev 서버에 붙이려면 `--mqtt-url wss://example.com/dev/mqtt --api-url https://example.com/dev`와 환경 변수 `GATEWAY_MQTT_PASSWORD`, `GATEWAY_DEVICE_KEY`가 필요하다. 서버 쪽에도 준비가 필요하다.

- 설비 등록: 관리자가 `POST /api/equipment`로 `eq-lin-01`을 등록한다. 없으면 6.4·7.1이 404로 버려진다.
- 장치 키: 서버 `EQUIPMENT_DEVICE_KEYS`에는 키 원문이 아니라 SHA-256 해시를 넣는다. 원문을 넣어도 서버는 뜨지만 게이트웨이가 401을 받는다.
- 설비 명령: dev 브로커에서 `mm/v1/equipment/+/cmd`를 보낼 수 있는 계정은 `backend`뿐이다 (`infra/app/emqx/acl.conf`). 가짜 설비는 `ENABLE` → `HOME` → `RUN`을 받아야 진동을 만든다.
- 7.1이 4xx로 버려지면 게이트웨이는 이상 상태를 풀어서, 설정을 고친 뒤 이상이 계속되면 다음 구간에서 7.1을 다시 보낸다.

## 테스트

```bash
uv run pytest -q
```

실제 브로커와 주고받는 시험은 브로커가 있을 때만 돈다:

```bash
GATEWAY_TEST_BROKER=mqtt://127.0.0.1:1883 uv run pytest -q tests/test_mqtt_live.py
```

`make check`가 `scripts/check.d/equipment.sh`로 이 테스트를 돌린다.

## 규격에 없어 임시로 정한 것

규격 9장 Q-7~Q-10에 올렸다. 정해지면 바꾼다.

| 무엇 | 지금 값 | 어디 |
| --- | --- | --- |
| 기준선 형식 | 센서·속도·방향마다 특징값 평균·표준편차 (JSON, `a201-equipment-baseline/0.1`) | `baseline.py` |
| 이상 점수 | 특징값 19개(축별 `acc_rms`·`vel_rms`·0.5X·1X·2X·첨도, `acc_rms_total`)의 \|z\| 최댓값. 분모는 max(표준편차, 평균의 5%). 임계값 3 | `baseline.py` |
| 이상 상태 | 어느 센서든 연속 3번 → 7.1 한 번. 모든 센서가 `NORMAL`로 돌아오면 끝 | `baseline.py` |
| HTTP 재전송 | 연결 실패·408·429·5xx는 1초부터 두 배, 최대 60초 간격으로 다시. 그 밖의 4xx는 버림 | `uploader.py` |
| 명령 대기 시간 | `ENABLE`·`DISABLE`·`CLEAR_FAULT` 3초, `HOME`·`PARK` 30초, `RUN` 15초, `STOP` 10초 (Q-2 실측 전) | `commands.py` |
| 이미 그 상태 | `ENABLE`은 켜진 모드 어디서나, `STOP`은 멈춘 `IDLE`·`NO_HOME`, `PARK`은 주차된 `IDLE`, `RUN`은 같은 속도 등속, `DISABLE`·`CLEAR_FAULT`는 `DISABLED`에서 바로 `CMD_DONE` | `commands.py` |
| 세션 만료 | Session Expiry 1시간 (로봇 백엔드와 같게) | `mqtt_link.py` |

알려진 한계: 0.5X와 1X는 0.39Hz 해상도에서 2.56 bin 떨어져, 1X가 크면 Hann 누설이 0.5X에 섞인다.
