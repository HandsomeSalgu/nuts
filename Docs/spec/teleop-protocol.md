# 원격 조작(TELEOP) 통신 규격

> **상태: 초안 v0.8** (2026-11-17, 이승민) 매니퓰레이터 원격 조작, 손목 영상 터치 이동 (T-13)
>
> 관제 웹에서 운영자가 로봇 팔을 원격으로 움직일 때 서버와 로봇이 MQTT로 주고받는 메시지의 기준 문서다.
> [로봇–서버 통신 규격](robot-server-protocol.md)(이하 통신 규격)에 토픽 하나와 즉시 명령 두 종류를 더하고, `state`·`event`·`telemetry/joints`에 필드를 더한다. 공통 규칙(통신 규격 2장: `schemaVersion`·`ts`·`robotId`, camelCase, SI 단위, UTC epoch 밀리초)은 그대로 따른다.
> 지금까지 로봇에 가는 명령은 작업 단계(`order`)와 흐름 제어(`instantActions`)뿐이었다. 관절을 직접 움직이는 명령은 이 문서가 처음이다. [API 명세](api.md) 12장 A-10(원격 조작 콘솔 범위)에 대한 답이기도 하다.
> **안전 관련 문서다.** ⚠️ 표시 값(속도 상한, 끊김 시간)과 끊겼을 때의 동작은 사람이 정한다 (CLAUDE.md). 이 문서를 바꾸는 MR은 HW와 BE가 함께 승인하고(통신 규격 머리말), 리뷰어 2명이 확인한다 (Docs/AI_GUIDE.md).
>
> 검토 요청: HW(-15, -172) · RS · BE(-98, -101) · FE(-117) · 인프라(-29, ACL)

## 목차

1. [범위](#1-범위)
2. [기본 원칙](#2-기본-원칙)
3. [토픽](#3-토픽)
4. [메시지](#4-메시지)
5. [모드와 세션](#5-모드와-세션)
6. [전달과 시간 규칙](#6-전달과-시간-규칙)
7. [서버와 화면 쪽 (제안)](#7-서버와-화면-쪽-제안)
8. [예시](#8-예시)
9. [결정 필요](#9-결정-필요)
10. [다른 문서와 다른 점](#10-다른-문서와-다른-점)
11. [변경 이력](#11-변경-이력)

## 1. 범위

| 포함 | 제외 (다른 곳에서 정한다) |
| --- | --- |
| 원격 조작 시작·끝 즉시 명령 `teleopStart`·`teleopEnd` | 화면 ↔ 서버 메시지 형식. [7장](#7-서버와-화면-쪽-제안)에 제안만 적고 [API 명세](api.md)가 정한다 |
| 연속 조작 명령 토픽 `mm/v1/{robotId}/teleop` | 로봇 안에서 명령을 관절 목표로 바꾸는 방법(ROS 2 노드 구성), 범위 제한 방식 (RS, -167) |
| 원격 조작 중 로봇이 보내는 `state`·`event` 필드 | ⚠️ 속도 상한·끊김 시간의 값 (HW, 사람이 정함) |
| 조작 화면이 보는 관절 값 `telemetry/joints` 필드 (제안. 통신 규격은 HW -15가 정한다고 남겨 둠) | 차체 주행 원격 조작 ([T-9](#9-결정-필요)) |
| 원격 조작 모드 전환과 끊김 처리 규칙 | 영상. 기존 `GET /api/robots/{robotId}/video`를 쓴다 ([API 명세](api.md) 8.4) |

## 2. 기본 원칙

- **누르고 있는 동안만 움직인다.** `teleop` 메시지 하나는 "다음 메시지가 올 때까지 이 속도로 움직여라"다. 로봇은 마지막 메시지를 ⚠️`T_hold`보다 오래 쓰지 않는다. 그래서 메시지가 끊기면 팔이 멈춘다 (소프트웨어 아키텍처 6-4 "데드맨").
- **값은 속도의 비율(-1 ~ 1)이다.** 실제 속도는 값 × 로봇 설정의 ⚠️속도 상한이다. 상한과 관절 범위 제한은 로봇만 안다. 화면이나 서버가 잘못 보내도 상한을 넘을 수 없다 (6-4 "속도 상한").
- **조작 권한은 로봇마다 한 세션이다.** 서버가 세션 ID(`sessionId`)를 만들어 `teleopStart`로 알린다. 로봇은 그 세션의 `teleop`만 받는다.
- **`IDLE`에서만 들어간다** (6-4 `IDLE → TELEOP`). 지시를 실행 중이거나 멈춰 있으면(`AUTO`·`PAUSED`), 또는 `STOP`·`FAULT`면 거절한다. 원격 조작 중에 온 `order`는 지금처럼 `MODE`로 거절한다 (통신 규격 5.4).
- **정지가 먼저다.** `stop`은 원격 조작 중에도 받는다 (통신 규격 4.5, R-1).
- **늦은 명령은 버린다.** `teleop`은 QoS 0, retain 없음이다. 잃어버린 명령을 다시 받는 것보다 늦게 도착한 명령으로 움직이는 것이 더 위험하다.
- **서버는 중계만 한다.** 화면에서 받은 명령에 `seq`·`ts`를 붙여 바로 보낸다. 마지막 명령을 스스로 반복하거나 빈 곳을 채워 보내지 않는다. 그래야 화면이 끊겼을 때 명령도 끊긴다.

## 3. 토픽

| 토픽 | 방향 | QoS | retain | 주기 | 내용 |
| --- | --- | --- | --- | --- | --- |
| `mm/v1/{robotId}/teleop` | 서버 → 로봇 | 0 | X | 조작 중 20Hz ([T-5](#9-결정-필요)) | 연속 조작 명령 ([4.2](#42-teleop-서버-로봇)) |
| `mm/v1/{robotId}/teleop/locate` | 서버 → 로봇 | 0 | X | 영상을 누를 때 | 손목 영상 화소 → 점 요청 ([4.6](#46-터치-위치-teleoplocate-telemetryteleoplocate)) |
| `mm/v1/{robotId}/telemetry/teleop/locate` | 로봇 → 서버 | 0 | X | 요청마다 | 그 답 ([4.6](#46-터치-위치-teleoplocate-telemetryteleoplocate)) |
| `mm/v1/{robotId}/telemetry/teleop/aim` | 로봇 → 서버 | 0 | X | 5Hz (손목 깊이가 있을 때, 조작 중이 아니어도) | 공구 축이 영상에 닿는 곳 ([4.7](#47-공구-축-telemetryteleopaim)) |

기존 토픽에 더하는 것:

| 토픽 | 더하는 것 |
| --- | --- |
| `mm/v1/{robotId}/instantActions` | `actionType` `teleopStart`·`teleopEnd`와 `params` ([4.1](#41-instantactions에-더하는-종류)) |
| `mm/v1/{robotId}/state` | `teleop` 필드 ([4.3](#43-state에-더하는-필드)) |
| `mm/v1/{robotId}/event` | `TELEOP_STARTED`·`TELEOP_ENDED` ([4.4](#44-event에-더하는-종류)) |
| `mm/v1/{robotId}/telemetry/joints` | 필드 ([4.5](#45-telemetryjoints-필드)) |

브로커 ACL(`infra/app/emqx/acl.conf`)에 더할 것 (인프라 담당, [T-12](#9-결정-필요)):

```erlang
{allow, {username, "backend"}, publish, ["mm/v1/+/teleop", "mm/v1/+/teleop/locate"]}.
{allow, {username, {re, "^mm-[0-9]+$"}}, subscribe, ["mm/v1/${username}/teleop", "mm/v1/${username}/teleop/locate"]}.
```

로봇 → 서버 `telemetry/teleop/*`는 지금 ACL(`mm/v1/${username}/telemetry/#` 발행, 백엔드 `mm/v1/+/telemetry/#` 구독)로 된다.

## 4. 메시지

### 4.1 `instantActions`에 더하는 종류

```json
{
  "schemaVersion": "1.1",
  "ts": 1792022600000,
  "robotId": "mm-01",
  "actions": [ { "actionId": "ia-40", "actionType": "teleopStart", "params": { "sessionId": "tp-5" } } ]
}
```

| `actionType` | 언제 | 로봇 | 실패 `reason` |
| --- | --- | --- | --- |
| `teleopStart` | 운영자가 원격 조작을 시작할 때 | `IDLE`이면 `TELEOP`으로 바꾸고 `sessionId`를 기억한다. 팔은 아직 움직이지 않는다. 실물은 부팅 때 팔 토크가 꺼져 있어 첫 시작 때 켠다(그 자세를 유지) | `NOT_IDLE`(지시 실행·멈춤 중), `STOPPED`(`STOP`), `FAULT`, `DRIVER_NOT_READY`(팔 드라이버가 준비되지 않음), `ARM_POWER_FAILED`(실물: 첫 시작 때 팔 토크·제어기를 켜지 못함) |
| `teleopEnd` | 운영자가 끝낼 때, 화면 연결이 끊겨 서버가 정리할 때 ([7장](#7-서버와-화면-쪽-제안)) | 팔을 멈추고 `IDLE`로 | `NOT_TELEOP`, `SESSION_MISMATCH`(다른 세션) |

- 결과는 기존 즉시 명령처럼 `state`의 `actionStates`로 알린다 (통신 규격 4.5, 6.1: 만료 3초, 확인 5초).
- `params`는 단계의 `params`(통신 규격 4.4)와 같은 모양이고, 두 종류 모두 `sessionId`를 담는다. 필드를 더한 것이라 이 메시지의 `schemaVersion`은 `"1.1"`이다 (통신 규격 2장 호환성).
- 같은 `sessionId`의 `teleopStart`를 다시 받으면 성공으로 처리한다. QoS 1이라 두 번 올 수 있다.
- `TELEOP`에서 받은 `pause`·`resume`·`cancel`은 지금처럼 `FAILED`(`NO_ORDER`)다.

### 4.2 `teleop` (서버 → 로봇)

관절 공간 (1단계):

```json
{
  "schemaVersion": "1.0",
  "ts": 1792022600050,
  "robotId": "mm-01",
  "sessionId": "tp-5",
  "seq": 1234,
  "space": "JOINT",
  "joint": { "shoulder_pan": 0.0, "shoulder_lift": 0.5, "elbow_flex": 0.0, "wrist_flex": -1.0 },
  "spindle": 0
}
```

끝단(TCP) 공간 ([T-11](#9-결정-필요), 공구 접근 방향 기준). 공통 필드는 위와 같다:

```json
{ "space": "TCP", "tcp": { "x": 1.0, "y": 0.0, "z": 0.0, "pitch": 0.0 }, "spindle": 0 }
```

| 필드 | 설명 |
| --- | --- |
| `sessionId` | `teleopStart`로 받은 세션. 다르면 버린다 |
| `seq` | 세션 안에서 서버가 1부터 매기는 번호. 로봇은 마지막으로 쓴 번호 이하면 버린다 |
| `ts` | 서버가 보낸 시각. 로봇은 ⚠️`T_stale`보다 오래된 메시지를 버린다 ([6장](#6-전달과-시간-규칙)) |
| `space` | `JOINT` 또는 `TCP` |
| `joint` | `space: JOINT`일 때. 관절 이름 → 속도 비율(-1 ~ 1). 관절 1~4번(`shoulder_pan`, `shoulder_lift`, `elbow_flex`, `wrist_flex`)이다. 빠진 관절은 0이다 |
| `tcp` | `space: TCP`일 때. 공구 접근 방향 기준 이동과 기울기의 속도 비율, 각각 -1 ~ 1. `x` = 앞(공구가 향한 쪽), `y` = 왼쪽(수평), `z` = 위(접근축에 수직), `pitch` = 공구를 위(+)·아래(-)로 기울임(TCP 는 제자리). 주축(`wrist_roll`)이 돌아도 축은 그대로다. 움직이는 동안 기울기는 `pitch`가 0이면 유지된다. 5축 팔이라 다른 회전은 없고, 좌우 이동은 베이스 회전으로 만들어 공구 방향도 함께 돈다. 비율 1일 때 ⚠️직선 0.05 m/s, 기울기 0.3 rad/s (T-1, 로봇 쪽 설정) |
| `spindle` | 주축(관절 5, `wrist_roll`) 조그: `1`(조이는 방향)·`0`·`-1`(푸는 방향). 속도는 로봇의 ⚠️고정 조그 속도다 (6-4 "주축은 조그만 허용") |
| `point` | `space: POINT`일 때 (터치 이동, T-13). 다가갈 점 [m], 팔 받침(`arm_base_link`) 기준. 보통 [4.6](#46-터치-위치-teleoplocate-telemetryteleoplocate) 답의 `point` |
| `speed` | `space: POINT`일 때. 다가가는 빠르기 비율 0 ~ 1 |

터치 이동 (`POINT`, T-13). 공통 필드는 위와 같다:

```json
{ "space": "POINT", "point": { "x": 0.182, "y": 0.021, "z": 0.004 }, "speed": 0.3, "spindle": 0 }
```

- 조그처럼 **누르고 있는 동안만** 다가간다. 화면은 "이동"을 누르는 동안 같은 `point`를 50ms마다 보내고, 놓으면 0 명령(`JOINT` 모두 0)을 한 번 보낸다.
- 다가가는 방식(공구를 수직으로 세워 점 위 `point_standoff`, 등)은 로봇 설정이다 (mm_teleop README 질문 25, -185 `point_approach`). 닿으면 `state.teleop.reached`가 `true`다.

- 모든 값이 0인 메시지는 "멈추고 자세 유지"다. 화면은 키를 놓을 때 이 메시지를 한 번 보낸다.
- 형식이 틀린 메시지(범위 밖 값, 모르는 관절, `space`와 맞지 않는 필드)와 로봇이 아직 지원하지 않는 `space`는 정지 메시지로 처리한다 ([T-10](#9-결정-필요)).
- 주축은 관절 5 회전 모드 전환 전에는 `0`만 처리하고 나머지 값은 무시한다.

### 4.3 `state`에 더하는 필드

```json
{
  "mode": "TELEOP",
  "teleop": { "sessionId": "tp-5", "lastSeq": 1234, "holding": false, "armed": true, "limited": ["elbow_flex"], "reached": false }
}
```

| 필드 | 설명 | 서버·화면 |
| --- | --- | --- |
| `teleop` | `TELEOP`이 아니면 `null` | |
| `teleop.sessionId` | 지금 세션 | 세션 확인 |
| `teleop.lastSeq` | 마지막으로 쓴 `seq` | 지연·유실 실측 |
| `teleop.holding` | 명령이 `T_hold`보다 오래 끊겨 멈춰 있으면 `true` ([5장](#5-모드와-세션)) | 화면에 "연결 지연으로 멈춤" 표시 |
| `teleop.armed` | 0 명령을 받아 움직일 수 있으면 `true` (재무장, T-4) | `false`면 화면에 "손을 뗐다가 다시 누르세요" |
| `teleop.reached` | 터치 이동(`POINT`)이 목표에 닿고 팔도 따라왔으면 `true` | 화면에 "도착" |
| `teleop.limited` | 범위 끝에 닿거나 서보가 못 따라와 멈추거나 느려진 관절. `TCP`에서는 작업 공간 한계(`tcp_min_z` 높이 하한, `tcp_min_radius` 베이스 축 거리 하한, `tcp_keepout` 차체·장착물 금지 구역)도 들어간다. `TCP`에서 하나라도 걸리면 끝단 방향을 지키려고 모든 관절이 함께 멈춘다 | 화면 표시 |

- `holding`·`armed`·`reached`가 바뀌면 상태 변화라 1Hz 주기를 기다리지 않고 바로 보낸다.

### 4.4 `event`에 더하는 종류

| `type` | 언제 | 더하는 필드 |
| --- | --- | --- |
| `TELEOP_STARTED` | `TELEOP`에 들어갈 때 | `sessionId` |
| `TELEOP_ENDED` | `TELEOP`에서 나올 때 | `sessionId`, `reason`, `durationMs` |

| `reason` | 언제 | 다음 모드 |
| --- | --- | --- |
| `REQUESTED` | `teleopEnd`를 받음 (운영자, 또는 서버 정리) | `IDLE` |
| `SESSION_TIMEOUT` | `teleop`이 ⚠️`T_session` 넘게 오지 않음 | `IDLE` |
| `SERVER_LOST` | `mm/v1/server/connection`이 `OFFLINE`·`CONNECTIONBROKEN`이거나, 로봇의 브로커 연결이 끊김 | `IDLE` |
| `ARM_LOST` | 팔 드라이버가 오류로 빠짐 (서보 USB 끊김 등). 로봇이 팔을 다시 붙이므로 다시 `teleopStart`하면 된다 (첫 시작처럼 토크를 다시 켠다). ⚠️ 임시 조치 (-207) | `IDLE` |
| `STOP` | `stop`을 받음 | `STOP` (`STOP_ENTERED`도 보낸다) |
| `FAULT` | 장치 이상 | `FAULT` (`FAULT` 이벤트도 보낸다) |

- 공통 필드(`eventId` 등)와 재전송 규칙은 통신 규격 4.3·6.2와 같다. `orderId`·`workOrderId`는 `null`이다.
- 브로커 연결이 끊겨 끝난 경우 이벤트는 다시 붙은 뒤 대기열에서 나간다.
- 서버는 원격 조작 기록으로 남긴다 ([T-8](#9-결정-필요)).

### 4.5 `telemetry/joints` 필드

통신 규격 3장은 필드를 HW(-15)가 정한다고 남겨 두었다. 조작 화면이 팔 자세를 보려면 필요해서 v0.7에서 정했다. 관제 화면은 이미 `names`·`positions`가 있으면 표로 보여 준다 (`frontend/src/pages/Robots.tsx`).

```json
{
  "schemaVersion": "1.0",
  "ts": 1792022600100,
  "robotId": "mm-01",
  "names": ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"],
  "positions": [0.012, -0.524, 1.102, 0.349, 12.566],
  "velocities": [0.0, 0.21, 0.0, -0.40, 0.0]
}
```

- 단위는 rad, rad/s다 (ROS 2 `/joint_states`와 같다). `wrist_roll`은 여러 바퀴 누적 위치다.
- 10Hz, QoS 0 그대로다 (통신 규격 3장). 원격 조작 중이 아니어도 보낸다.

### 4.6 터치 위치 (`teleop/locate`, `telemetry/teleop/locate`)

손목 영상의 화소를 팔 받침 기준 점으로 바꾸고 갈 수 있는지 본다 (T-13, ROS `/teleop/locate`). **팔은 움직이지 않는다.** 세션 없이도 된다.

요청 (서버 → 로봇):

```json
{ "schemaVersion": "1.0", "ts": 1792022600000, "robotId": "mm-01", "requestId": "loc-17", "u": 320.0, "v": 240.0 }
```

답 (로봇 → 서버):

```json
{
  "schemaVersion": "1.0", "ts": 1792022600180, "robotId": "mm-01", "requestId": "loc-17",
  "ok": true, "reason": "",
  "point": { "x": 0.182, "y": 0.021, "z": 0.004 }, "distance": 0.231,
  "reachable": true, "unreachable": "", "goal": { "x": 0.182, "y": 0.021, "z": 0.034 }
}
```

| 필드 | 설명 |
| --- | --- |
| `requestId` | 서버가 매기는 요청 번호. 답에 그대로 돌려준다 |
| `u`, `v` | 손목 색 영상(640×480) 화소 [px]. 왼쪽·위 화소 중심이 0 |
| `ok`, `reason` | 점을 찾았는지와 못 찾은 까닭 (`NOT_READY`, `STALE_IMAGE`, `OUT_OF_IMAGE`, `NO_DEPTH`, `TOO_NEAR`, `TOO_FAR`, `NOT_FLAT`, `ARM_MOVING`, `NO_TRANSFORM` 등, mm_teleop `touch_locate`) |
| `point` | 누른 점 [m], 팔 받침 기준. 못 찾으면 `null` |
| `distance` | 카메라에서 점까지 광축 방향 거리 [m]. 모르면 `null` |
| `reachable`, `unreachable` | 그 점으로 갈 수 있는지와 못 가는 까닭 (`TCP_MIN_Z`, `TCP_KEEPOUT`, `JOINT_RANGE`, `OUT_OF_REACH` 등) |
| `goal` | 목표 TCP 위치 [m]. 정하지 못하면 `null` |

- 로봇은 1초 안에 답한다. 서버는 2초 안에 답이 없으면 화면에 시간 초과로 알린다. 늦게 온 답은 버린다.

### 4.7 공구 축 (`telemetry/teleop/aim`)

공구 축(TCP 에서 앞으로 0 ~ 0.30 m)을 손목 영상에 투영한 점들과, 축이 표면에 닿는 곳이다 (ROS `/teleop/aim`). 화면이 영상 위에 십자로 그린다.

```json
{
  "schemaVersion": "1.0", "ts": 1792022600200, "robotId": "mm-01",
  "width": 640, "height": 480, "axisU": [320.5, 321.0], "axisV": [250.2, 251.0],
  "hit": { "u": 322.4, "v": 255.0, "distance": 0.042 }
}
```

- `hit`은 축이 표면과 만나지 않으면 `null`이다. `distance`는 TCP 에서 표면까지 [m].

## 5. 모드와 세션

```mermaid
stateDiagram-v2
  IDLE --> TELEOP: teleopStart
  TELEOP --> IDLE: teleopEnd · 세션 시간 초과 · 서버 끊김
  TELEOP --> STOP: stop
  TELEOP --> FAULT: 장치 이상
```

원격 조작 중 명령이 끊겼을 때 (⚠️ 사람이 정함, [T-3](#9-결정-필요)):

| 마지막 명령 뒤 지난 시간 | 로봇 | 모드 |
| --- | --- | --- |
| `T_hold` 이하 | 마지막 명령대로 움직인다 | `TELEOP` |
| `T_hold` 초과 | 팔과 주축을 멈추고 자세를 유지한다. `holding: true` | `TELEOP` |
| `T_session` 초과 | 세션을 끝낸다 (`TELEOP_ENDED` `SESSION_TIMEOUT`) | `IDLE` |

- 소프트웨어 아키텍처 6-4는 "데드맨 끊김 → `IDLE`" 한 단계다. 이 초안은 짧은 끊김(무선 지연)마다 세션이 끝나지 않게 두 단계로 나눴다. 6-4와 다르므로 HW가 정한다.
- `holding` 뒤에 새 명령이 오면 바로 다시 움직일지, 0 명령을 먼저 받아야 움직일지(재무장)는 [T-4](#9-결정-필요)다.
- 서버 연결이 끊기면(`SERVER_LOST`) `T_session`을 기다리지 않고 바로 멈추고 세션을 끝낸다.
- STS3215 서보는 통신이 끊겨도 스스로 멈추지 않는다 (`robot/rpi/README.md`). 위 규칙은 Pi 프로그램이 살아 있을 때만 동작한다. Pi가 멈추면 사람이 모터 전원을 뺀다 (6-4 "소프트웨어 정지의 한계").

## 6. 전달과 시간 규칙

| 보내는 것 | QoS | 만료 | 확인 |
| --- | --- | --- | --- |
| `teleopStart`, `teleopEnd` | 1 | 3초 (통신 규격 6.1) | `actionStates`, 5초. `teleopStart`는 8초 (실물 첫 시작 때 팔 토크·제어기 켜기가 최대 4초) |
| `teleop` | 0 | 1초 (MQTT 5 만료의 최소 단위). 실제 거르기는 로봇의 `T_stale`·`T_hold`가 한다 | 없음. `state.teleop.lastSeq`로 실측 |

- 로봇은 끊김을 **자기가 받은 시각**으로 판단한다. 로봇 시계만 쓰므로 서버와 시계가 조금 어긋나도 된다. `ts`는 오래된 메시지를 거르는 데만 쓰고, ⚠️`T_stale`은 두 시계의 차이보다 커야 한다.
- 경로는 화면 → 서버(EC2) → 브로커 → Pi(무선)다. `T_hold`는 송신 주기와 이 경로의 지연 흔들림보다 커야 한다. 값은 `ts`와 받은 시각의 차이, `lastSeq` 빠짐을 재서 정한다.
- 같은 토픽의 메시지 순서는 브로커가 지키지만, 로봇은 `seq`로 한 번 더 거른다.

## 7. 서버와 화면 쪽

v0.7(-207)에서 아래로 만들었다. 자세한 형식은 [API 명세](api.md) '원격 조작'이 기준이다.

- **시작·끝:** `POST /api/robots/{robotId}/teleop`(세션 만들기 + `teleopStart`), `DELETE /api/robots/{robotId}/teleop`(`teleopEnd`). `actionStates`로 결과를 확인한 뒤 응답한다. 로봇이 `IDLE`이 아니거나, 다른 세션이 있거나, 진행 중인 작업이 있으면 409다. 로봇의 거부 사유(`NOT_IDLE`, `DRIVER_NOT_READY`, `ARM_POWER_FAILED` 등)를 응답에 담는다.
- **터치 위치:** `POST /api/robots/{robotId}/teleop/locate` `{u, v}` → 서버가 [4.6](#46-터치-위치-teleoplocate-telemetryteleoplocate) 요청을 보내고 로봇 답을 그대로 돌려준다 (2초 넘으면 504).
- **명령:** 화면 → 서버는 WebSocket `/ws/teleop`(세션 쿠키 인증)으로 보낸다. `/ws/control`은 서버 → 화면 전용이라(API 명세 10장) 새 연결을 둔다. 같은 연결로 서버는 그 로봇의 `state.teleop`, 공구 축(4.7), 관절 값(4.5)을 화면에 넘긴다. 브라우저는 브로커에 붙지 않는다는 원칙(API 명세 2.1)은 그대로다.
- **영상:** 화면은 `GET /api/robots/{robotId}/video?camera=wrist`(손목), `camera=front`(머리 C920)를 본다 (API 명세 8.4).
- **서버 중계:** 세션을 연 사람의 연결에서 온 명령만 받는다. 값 범위를 확인하고 `seq`·`ts`를 붙여 바로 발행한다. 스스로 반복하지 않는다 ([2장](#2-기본-원칙)). 정한 주기보다 훨씬 빨리 오는 명령(예: 50Hz 초과)은 버린다.
- **화면 연결이 끊기면:** 서버가 바로 `teleopEnd`를 보낸다. 다시 조작하려면 세션을 새로 연다.
- **화면:** 누르는 동안 50ms마다 보내고, 놓으면 0을 한 번 보낸다. 창이 가려지거나 포커스를 잃으면 0을 보내고 멈춘다. 영상은 `GET /api/robots/{robotId}/video`로 본다.
- **권한·기록:** 누가 조작할 수 있는지([T-6](#9-결정-필요)), 시작·끝을 운영자 조작 기록에 남기고 검증 지표의 개입으로 셀지([T-8](#9-결정-필요)).
- **작업과의 관계:** 원격 조작 중에는 로봇이 `IDLE`이 아니므로 서버는 대기 작업을 시작하지 않는다 (통신 규격 D-16의 서버 규칙 그대로).

## 8. 예시

```mermaid
sequenceDiagram
  participant W as 관제 화면
  participant S as 서버
  participant R as 로봇 (Pi)
  W->>S: 원격 조작 시작 (HTTP)
  S->>R: instantActions teleopStart (tp-5)
  R-->>S: state mode=TELEOP, actionStates FINISHED
  R-->>S: event TELEOP_STARTED
  S-->>W: 세션 tp-5
  loop 키를 누르는 동안 50ms마다
    W->>S: 조작 명령 (WebSocket)
    S->>R: teleop seq=n
  end
  W->>S: 키를 놓음 (모두 0)
  S->>R: teleop seq=n+1 (모두 0)
  W->>S: 원격 조작 끝 (HTTP)
  S->>R: instantActions teleopEnd
  R-->>S: state mode=IDLE, event TELEOP_ENDED (REQUESTED)
```

## 9. 결정 필요

| # | 내용 | 정하는 곳 | 상태 |
| --- | --- | --- | --- |
| T-1 | ⚠️ 속도 상한: 관절별(rad/s), 끝단(m/s, rad/s), 주축 조그 속도. 참고로 #172의 초안값(사람 확인 전)은 `max_goal_speed` 1.5 rad/s, `wrist_roll` 1.0 rad/s다 | HW (안전) | 미정 |
| T-2 | ⚠️ `T_hold`, `T_session`, `T_stale`. 참고로 MoveIt Servo의 명령 끊김 시간은 지금 0.1초다(`servo.yaml`, 실물 값 미정) | HW, RS (안전) | 미정. 실측 뒤 |
| T-3 | 끊김 처리를 두 단계(멈춤 → 세션 끝)로 할지, 6-4대로 끊기면 바로 `IDLE`로 갈지 | HW | 제안 (5장) |
| T-4 | `holding` 뒤 다시 움직일 때 0 명령을 먼저 받아야 하는지 (재무장) | HW | 미정 |
| T-5 | 송신 주기 20Hz | FE, BE | 제안. 실측 뒤 |
| T-6 | 조작 권한: `OPERATOR`까지 줄지 `ADMIN`만 줄지. 로봇 한 대에 세션 하나 | PM, BE | 미정 |
| T-7 | 원격 조작 화면의 정지 버튼은 `stop`이다. 부르는 API는 R-1과 같이 정한다 | PM, HW | **다시 정해야 한다.** 2026-11-13 PM: 관제 정지 버튼과 `stop` API는 만들지 않는다 (통신 규격 4.5). 원격 조작 화면의 정지를 어떻게 할지는 미정 |
| T-8 | 원격 조작을 운영자 조작 기록과 검증 지표의 개입으로 셀지 | PM, BE | 미정 |
| T-9 | 차체 주행도 원격 조작할지. 하면 `teleop`에 `base` 필드를 더한다 (`schemaVersion` 소수점) | HW, RS | 범위 밖 (지금은 팔만) |
| T-10 | 형식이 틀린 `teleop`을 정지로 처리 (4.2) | HW | 제안 |
| T-11 | 끝단(TCP) 공간: 기준 좌표계와 처리 방식 | HW, RS (-167) | 정함 (2026-11-10): 공구 접근 방향 기준, 로봇 `mm_teleop`이 IK 로 처리 (README 설계 기록 질문 11~17). 2026-11-10 작업대에서 확인 |
| T-12 | 브로커 ACL에 `teleop`, `teleop/locate` 추가 (3장) | 인프라(-29) | 초안 (-207, 11-17): `infra/app/emqx/acl.conf`에 넣음. 인프라 확인 |
| T-13 | 손목 영상 터치 이동: 화면에서 영상을 누르면 그 점 바로 위로 팔이 공구를 수직으로 세워 다가간다(볼트 체결용). 로봇 쪽은 ROS 로 먼저 만들었다 (-68, `mm_teleop` README 설계 기록 질문 18~23): `TeleopCommand` `space` 2(`SPACE_POINT`, 필드 `point` [m] 팔 받침 기준·`speed` 0~1), `TeleopState.reached`, 서비스 `/teleop/locate`(화소 → 점, 갈 수 있는지), 토픽 `/teleop/aim`(공구가 향한 곳). 이 문서에 넣을 것: 4.2 `space: "POINT"`와 필드, 위치 요청·응답(화소 → 점)을 어느 토픽으로 주고받을지, 4.3 `reached`, 손목 영상(색 640×480)을 관제 웹까지 보내는 경로 | HW, FE(-117), BE | 정함 (v0.7, 11-17 사용자): 4.2 `POINT`, 4.3 `armed`·`reached`, 4.6 위치 요청·답, 4.7 공구 축, 영상은 API 8.4 |

## 10. 다른 문서와 다른 점

| 문서 | 지금 | 이 초안 |
| --- | --- | --- |
| 소프트웨어 아키텍처 11-2 외부 연결 표 | 디버그 조작은 `foxglove_bridge` WebSocket(`/cmd_vel_teleop` 등). 시연 때 끔 | 관제 웹 → 서버 → MQTT `teleop`. foxglove 경로는 로컬 디버그용으로 그대로 둘 수 있다 |
| 소프트웨어 아키텍처 6-4 | `TELEOP → IDLE`: 해제·데드맨 끊김 | 끊김을 두 단계로 나눔 (T-3) |
| API 명세 12장 | 원격 조작 콘솔은 범위 밖 (A-10) | 서버를 거친다. 7장 제안을 API 명세로 옮긴다 |
| 통신 규격 1장·3장·4.5·5.3 | 로봇 명령은 `order`·`instantActions`뿐. `TELEOP`은 디버그 모드 | `teleop` 토픽과 즉시 명령 2종을 이 문서로 연결 (통신 규격 v0.14) |

## 11. 변경 이력

| 버전 | 날짜 | 내용 | 작성 |
| --- | --- | --- | --- |
| v0.1 | 2026-11-06 | 초안 | 이승민 |
| v0.2 | 2026-11-10 | 4.2 `tcp`를 `base_footprint` 축에서 공구 접근 방향 기준으로 바꿈, 4.3 `limited`에 작업 공간 한계 추가, T-11 정함 | 이승민 |
| v0.3 | 2026-11-11 | T-13 손목 영상 터치 이동 추가 (로봇 쪽 ROS 만 먼저, 메시지 형식은 아직 바꾸지 않음). T-11 작업대 확인 반영 | 이승민 |
| v0.4 | 2026-11-11 | 4.3 `limited`에 `tcp_keepout`(차체에 단 팔의 차체·장착물 금지 구역, mm_teleop README 질문 24) 추가. 필드 형식은 그대로 | 이승민 |
| v0.5 | 2026-11-12 | T-13 설명: 터치 이동은 점 바로 위로 공구를 수직으로 세워 다가간다 (mm_teleop README 질문 25~26). 필드 형식은 그대로 | 이승민 |
| v0.6 | 2026-11-17 | 4.1 `teleopStart` 실패 사유에 `ARM_POWER_FAILED` 추가. 실물은 부팅 때 팔 토크가 꺼져 있고 첫 시작 때 켠다 | 이승민 |
| v0.7 | 2026-11-17 | 서버 경로로 터치 이동까지 (T-13 정함, -207): 4.2 `POINT`(`point`·`speed`), 4.3 `armed`·`reached`, 4.5 정함, 4.6 `teleop/locate`·`telemetry/teleop/locate`, 4.7 `telemetry/teleop/aim`, 3장 ACL, 7장 API·WebSocket | 이승민 |
| v0.8 | 2026-11-17 | 4.4 `TELEOP_ENDED` reason `ARM_LOST` 추가: 팔이 오류로 빠지면 로봇이 세션을 끝내고 팔을 다시 붙인다 (임시 조치, `mm_teleop` README 질문 28) | 이승민 |
