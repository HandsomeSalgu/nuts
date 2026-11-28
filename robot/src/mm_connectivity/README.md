# mm_connectivity

외부 연결 층 노드 (`Docs/hardware_docs/docs/software-architecture.md` 6-2). 시연 기록기 `recorder`, 조종 입구,
서버 지시 연결 `mqtt_bridge`(뼈대, 아래)가 있다.

## 조종 입구 (시뮬·실물 공용)

조종 페이지(`robot/tools/teleop_web`)의 명령이 한 토픽 `/teleop/joint_target`(JointState, rad)을 지나 팔 제어기로 간다.
녹화기는 이 토픽을 action 으로 기록한다.

| 노드 | 하는 일 |
| --- | --- |
| `servo_to_joint_target.py` | Servo 출력(`/servo/joint_command`) → `/teleop/joint_target`. 5번(`wrist_roll`, 렌치)은 뺀다(`exclude_joints`): 렌치 목표는 조종 페이지 조이기·풀기만 보내고, TCP 이동은 관절 1~4만 바꾼다. 시작할 때 Servo 를 관절 조그 모드로 바꾼다 |
| `joint_target_relay.py` | `/teleop/joint_target` → 제어기별 `joint_trajectory`. URDF 범위로 자른다. 측정값이 이미 범위 밖이면 그 자리보다 더 밖으로만 못 가게 한다(안쪽으로 끌어당기지 않음). `/teleop/mode` 알림. `max_jump` > 0 이면 측정 위치에서 그보다 먼 목표를 통째로 버린다 (실물 0.2 rad) |

| `profile` | 제어기 | 띄우는 launch | `/teleop/go_ready` |
| --- | --- | --- | --- |
| `sim` | `arm_controller`(관절 1~5), `gripper_controller` | `robot_isaac moveit_isaac.launch.py teleop:=true` | 있음 |
| `real` | `arm_controller`(관절 1~4, 위치), `wrench_controller`(5번, 속도로 위치 추종) | `robot_moveit_config teleop_real.launch.py` (지금 mock 하드웨어만) | 없음 (Servo·충돌 검사를 거치지 않아서) |

실물 경로의 속도·범위 제한과 끊김 시 정지는 담당자가 정한다 (-160 설명). 그 전까지 `teleop_real.launch.py`는 mock 하드웨어만 받는다.

## recorder

시연 에피소드를 서비스로 시작·종료하고, 지정 토픽만 rosbag2(MCAP)로 기록한다. 실물 팔과 Isaac 팔이 같이 쓴다.
변환기 `tools/dataset`이 이 기록을 LeRobot 데이터셋(형식)으로 바꾼다.

```bash
ros2 run mm_connectivity recorder.py --ros-args \
  --params-file $(ros2 pkg prefix mm_connectivity)/share/mm_connectivity/config/recorder.yaml \
  -p source:=sim -p use_sim_time:=true
ros2 service call /recorder/start_episode mm_interfaces/srv/StartEpisode "{task: fasten_bolt}"
ros2 service call /recorder/stop_episode mm_interfaces/srv/StopEpisode "{outcome: 0}"  # 0 성공 1 실패 2 버림
```

Isaac에서는 `ros2 launch robot_isaac moveit_isaac.launch.py teleop:=true`가 관절 목표 입구와 함께 띄운다.

| 항목 | 내용 |
| --- | --- |
| 서비스 | `/recorder/start_episode`(`StartEpisode`), `/recorder/stop_episode`(`StopEpisode`) |
| 출력 | `<output_dir>/<UTC 시각>_<source>_<task>/`: MCAP + `episode.json`(출처, task, split, 결과, 시각, 토픽별 메시지 수) |
| 시각 | 받은 시각(노드 시계). `use_sim_time`이면 시뮬 시간 |
| QoS | 발행자가 모두 reliable이면 reliable, 아니면 best effort로 받는다 |
| 시작 거부 | 이미 기록 중, task 없음, split이 train·eval이 아님, 발행자 없는 토픽(`require_all`) |
| 종료 | Ctrl-C로 끄면 기록 중인 에피소드를 실패로 닫는다 |

- 영상은 원본(`sensor_msgs/Image`) 그대로라 크다(640×480 RGB 30fps는 약 27 MB/s). 실물 Pi에서는 MJPEG 그대로 기록하는 것이 설계(11장)이며 아직 하지 않았다.
- 6번 관절(도구 구동)의 데이터 의미는 HW·AI가 정한다. 기록기는 받은 그대로 쓴다.

## mqtt_bridge (실물 서버 지시 연결, 뼈대)

실물 로봇 `mm-01`이 MQTT 로 서버 지시(`order`)를 받아 실행하고 `state`·`event`를 돌려준다
([통신 규격](../../../Docs/spec/robot-server-protocol.md)). 시뮬 `sim_mission.py`(robot_isaac)와 같은 코어를 쓴다.

> **⚠️ 지금은 뼈대다. 단계 실행이 모두 stub 이라 아무것도 움직이지 않는다.** 단계마다 `stub_delay` 를 기다렸다가
> 보고하고, `STEP_FINISHED` 의 `detail` 에 `STUB` 을 남긴다. 결과 값은 MVP 시나리오(`Docs/spec/mvp-scenario.md` 3.1·3.2,
> 11/17 결정)를 따른다:
> - 점검(`CHECK_BOLT`): 마킹을 보지 않으므로 `torqueMark` `NOT_VISIBLE`. 점검 지시는 이상 이벤트를 믿고 `LOOSE_SUSPECTED`
>   (서버가 정비 지시를 낸다), 정비 지시 뒤는 `OK`.
> - 체결(`FASTEN`): 실물 체결이 아직 없어 첫 볼트에서 `FASTEN_RESULT` `NG`(회전 0, `stopReason` `STUB`) →
>   단계 `FAILED`(`FASTEN_FAILED`). 하지 않은 체결을 성공으로 남기지 않는다. 서버는 작업을 `HALTED` 로 둔다.
> 주행(`NAVIGATE` → Nav2 `navigate_to_pose`, 목표는 `~/maps/targets.yaml`)·팔·툴체인을 단계별로 바꿔 끼운다.

| 파일 | 하는 일 |
| --- | --- |
| `mqtt_bridge.py` | ROS 노드. 파라미터를 읽어 아래 셋을 잇는다 |
| `mission_link.py` | MQTT 연결 (ROS 없음, 시뮬 공용): 구독, `connection` ONLINE·OFFLINE·Last Will `CONNECTIONBROKEN`, `state` 1 Hz, 지시 대기열 |
| `mission_core.py` | 지시 수락·거절, 단계 순서 실행, 이벤트·`eventCount` (ROS·MQTT 없음, 시뮬 공용. robot_isaac 에서 옮겨 옴) |
| `mission_stub.py` | 단계 6개의 stub 처리기 |
| `teleop_core.py` | 원격 조작 서버 경로 (ROS·MQTT 없음, -207): 세션·모드·즉시 명령 응답, 명령 검사·옮기기, 서버 끊김, 터치 위치·공구 축·관절 값 |

| 파라미터 (`config/mqtt_bridge.yaml`) | 기본 | 뜻 |
| --- | --- | --- |
| `robot_id` | `mm-01` | 토픽 `mm/v1/{robot_id}/...`, MQTT 클라이언트 ID |
| `broker_host` · `broker_port` | `example.com` · `443` | 브로커 (infra/README "MQTT 브로커") |
| `transport` · `ws_path` · `tls` | `websockets` · `/dev/mqtt` · `true` | dev 브로커 wss. 운영은 `ws_path` `/mqtt` |
| `username` | `mm-01` | 비밀번호는 환경 변수 `MQTT_PASSWORD` (파일에 두지 않는다) |
| `stub_delay` | `2.0` | [s] 단계마다 기다리는 시간 (체결·점검은 볼트마다) |
| `known_bits` · `initial_bit` | `[HEX3, SKT7, PH2]` · `HEX3` | 규격 5.6. 모르는 비트 지시는 `UNKNOWN_BIT` 로 거절 |
| `teleop` | `true` | 원격 조작 서버 경로를 켠다 (아래 '원격 조작') |
| `teleop_stale` | `1.0` | [s] ⚠️ T_stale (사람이 정함, 0~5). 서버 `ts` 가 이보다 오래된 `teleop` 명령은 버린다. 두 시계 차이(NTP)보다 커야 한다 |

- 규격과 다르게 단순화한 것은 시뮬과 같다 (`mission_core.py` 머리): 실패 뒤 모드 `IDLE`, 즉시 명령은
  `teleopStart`·`teleopEnd` 말고는 `FAILED`(`NOT_SUPPORTED`). `state` 의 `pose` 는 아직 `null` 이다.
- 브로커 연결이 끊긴 동안의 이벤트는 메모리에 200개까지 쌓았다가 다시 붙으면 보낸다 (프로그램이 끝나면 잃는다).

### 원격 조작 (서버 경로, [원격 조작 규격](../../../Docs/spec/teleop-protocol.md) v0.7)

관제 웹 → 서버 → MQTT → 이 노드 → `teleop_node`·`touch_target` (팔 launch, `robot.launch.py`).
데드맨(`T_hold` 0.25 s 멈춤, 0 명령으로 재무장, `T_session` 5 s 세션 끝)과 범위·작업 공간 제한은 `teleop_node` 가 한다.
이 노드는 세션·모드·즉시 명령 응답을 맡고 명령을 옮기기만 한다.

| MQTT (`mm/v1/mm-01/…`) | 방향 | ROS | 하는 일 |
| --- | --- | --- | --- |
| `instantActions` `teleopStart` | 서버 → | `/teleop/start` (TeleopStart) | `IDLE`·지시 없음에서만. `actionStates` `RUNNING` → 답이 오면 `FINISHED`·`FAILED`(로봇 사유: `NOT_IDLE`, `DRIVER_NOT_READY`, `ARM_POWER_FAILED`, `EMPTY_SESSION_ID`). 실물 첫 시작은 팔 토크를 켜느라 몇 초 (최대 7 s 기다림). 모드 `TELEOP`, `TELEOP_STARTED` |
| `instantActions` `teleopEnd` | 서버 → | `/teleop/end` | 모드 `IDLE`, `TELEOP_ENDED` `REQUESTED`. `teleop_node` 가 답하지 않아도 4 s 뒤 닫는다 (명령을 더 넘기지 않으니 팔은 데드맨으로 선다) |
| `teleop` (JOINT·TCP·POINT) | 서버 → | `/teleop/command` (TeleopCommand) | 세션·`seq`·`ts`(⚠️ `teleop_stale`)를 보고 옮긴다. ⚠️ 형식이 틀리면 정지(모두 0) 명령 (T-10) |
| `teleop/locate` → `telemetry/teleop/locate` | 서버 → 로봇 → | `/teleop/locate` (touch_target) | 1 s 안에 답한다. 답이 없으면 `ok: false`, `NOT_READY` |
| `state.teleop` | → 서버 | `/teleop/state` | `holding`·`armed`·`reached` 가 바뀌면 바로, 아니면 1 Hz |
| `telemetry/teleop/aim` | → 서버 | `/teleop/aim` | 5 Hz 이하 |
| `telemetry/joints` | → 서버 | `/joint_states` | 10 Hz, 팔 관절 5개 (조작 중이 아니어도) |

- ⚠️ 서버 끊김 (`SERVER_LOST`): 서버 `connection` 이 `OFFLINE`·`CONNECTIONBROKEN` 이거나 브로커 연결이 끊기면
  `/teleop/end` 를 부르고 `TELEOP_ENDED` `SERVER_LOST` (끊긴 동안이면 다시 붙은 뒤 보낸다).
- `teleop_node` 가 스스로 세션을 끝내면(명령이 `T_session` 넘게 없음) `TELEOP_ENDED` `SESSION_TIMEOUT`, 모드 `IDLE`.
- 원격 조작 중이거나 시작 중(토크 켜는 동안)에 온 지시는 `MODE` 로 거절한다.
- 브로커 ACL 에 `teleop`·`teleop/locate` 구독이 있어야 한다 (규격 3장 T-12, `infra/app/emqx/acl.conf`).
  없으면 구독이 거절돼 명령이 오지 않는다 (지시·state 는 그대로 된다).
- 시뮬이 dev 브로커에 `mm-01` 계정으로 붙어 있으면(`sim_mission_dev.yaml`) 같은 시간에 띄우지 않는다.
  클라이언트 ID 가 같아 서로 끊고, 같은 지시를 둘 다 실행한다.

```bash
# Pi (paho-mqtt 가 있어야 한다: sudo apt install python3-paho-mqtt, 사람)
source ~/mm/current/robot/rpi/mm_env.sh
MQTT_PASSWORD=<mm-01 비밀번호> ros2 run mm_connectivity mqtt_bridge.py --ros-args \
  --params-file ~/mm/current/robot/install/mm_connectivity/share/mm_connectivity/config/mqtt_bridge.yaml
```

### 실물 시험 (Pi + PC, 사람)

먼저 PC 의 시험 브로커와 가짜 서버(`robot/tools/mock_server`)로 보고, 그다음 dev 서버에 붙인다.

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| 1 | Pi: `sudo apt install python3-paho-mqtt` (사람) | `python3 -c "import paho.mqtt"` 가 오류 없이 끝난다. 없이 띄우면 설치하라는 말을 내고 끝난다 |
| 2 | PC: `MQTT_BIND=<PC Tailscale 주소> robot/tools/mock_server/broker_up.sh` | `EMQX 준비됨`. 인증 없는 시험 브로커라 공인 IP 로 열지 않는다 |
| 3 | Pi: 위 명령에 `-p broker_host:=<PC Tailscale 주소> -p broker_port:=1883 -p transport:=tcp -p tls:=false -p "username:=''"` 를 붙여 띄운다 | `MQTT mqtt://...:1883 (client mm-01)`, `MQTT 연결: Success`, `뼈대: 단계 실행이 모두 stub` 경고 |
| 4 | PC: `python3 robot/tools/mock_server/run.py --broker localhost --robot-id mm-01 inspection` | `로봇 mm-01 ONLINE`, 지시 `COMPLETED`, 규격 검사 통과. 볼트마다 `INSPECTION_RESULT` `NOT_VISIBLE`·`LOOSE_SUSPECTED`, `STEP_FINISHED` detail 에 `STUB` |
| 5 | PC: 같은 명령으로 `flow` | 점검 → 판정 `LOOSE` → 정비 지시의 `FASTEN` 에서 `FASTEN_RESULT` `NG`, `STEP_FINISHED` `FAILED`(`FASTEN_FAILED`) → `!! 정비 뒤 확인 실패 (서버라면 HALTED)` 로 끝난다 (체결 기능이 없어서. 종료 코드 1) |
| 6 | Pi: Ctrl-C → PC: 4 를 다시 | `로봇 mm-01 연결 상태: OFFLINE` 으로 끝난다 (정상 종료, retain 된 값) |
| 7 | Pi: 다시 띄운 뒤 다른 터미널에서 `pkill -9 -f mqtt_bridge.py` → 10 s 뒤 PC: 4 를 다시 | `연결 상태: CONNECTIONBROKEN` (브로커가 낸 Last Will) |
| 8 | Pi: 위 명령 그대로 (dev 브로커, `MQTT_PASSWORD`) | 관제 화면에서 `mm-01` 이 연결됨. 시뮬이 dev 에 `mm-01` 로 붙어 있지 않을 때만 |

원격 조작 실물 시험 (-207, 사람 둘: 조작자와 모터 배터리를 뺄 사람. 팔 launch 가 같이 떠 있어야 한다:
`robot.launch.py` 또는 `teleop_real.launch.py hardware:=real camera:=true touch:=true` + 이 노드).
PC 시험 브로커로 먼저 보고(위 2·3과 같게), 그다음 dev 서버로 본다.

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| T1 | PC: `python3 robot/tools/mock_server/run.py --broker localhost --robot-id mm-01 teleop` (명령은 모두 0이라 팔이 움직이지 않는다) | `teleopStart: FINISHED` (실물 첫 시작은 토크를 켜느라 몇 초), `TELEOP_STARTED`, `state.teleop lastSeq 20`, `locate ok …`, `telemetry aim N개, joints N개`, `teleopEnd: FINISHED`, `TELEOP_ENDED REQUESTED`, `규격 검사 통과` |
| T2 | 팔: T1 동안 | 첫 시작 때 팔이 그 자세로 힘을 받는다 (튀지 않음). 끝난 뒤에도 힘을 유지한다 |
| T3 | PC: `… teleop --move` | ⚠️ 1초 동안 `shoulder_pan` 이 비율 0.2 로 돌고 마지막 0 명령에 선다. 지켜보는 사람이 준비된 뒤에만 |
| T4 | PC: T1 을 띄우고 3초 뒤 그 터미널을 닫는다(또는 `kill -9`) | Pi 로그 `서버 연결 상태: CONNECTIONBROKEN` → `event TELEOP_ENDED SERVER_LOST`. 팔은 그 자리에 선다 |
| T5 | Pi: T1 중 Pi 의 와이파이를 끊는다 (또는 브로커를 멈춘다) | `MQTT 끊김` 뒤 세션이 끝나고, 다시 붙으면 `끊긴 동안의 이벤트 N개를 보냄` (`TELEOP_ENDED SERVER_LOST`) |
| T6 | dev 서버: 관제 웹 원격 조작 화면(서버 모드)에서 세션 시작 → 관절 조그 → 영상 누르기 → 세션 끝 | 위와 같은 흐름. 브로커 ACL(T-12)이 dev 에 배포된 뒤에만 |
| T7 | T6 세션 중 서보 어댑터 USB 를 3 s 뽑았다 꽂는다 (`mm_teleop` README '다시 붙이기' 2) | Pi 로그 `event TELEOP_ENDED ARM_LOST`, 화면에 세션이 끝남. 2~4 s 뒤 팔이 다시 붙고 화면에서 다시 시작하면 켜진다 |

결과는 날짜와 함께 여기에 적는다. 2026-11-17 PC(Humble, 가짜 teleop 노드, 로컬 EMQX)에서 T1 통과
(4 s 늦게 답하는 시작도 `FINISHED`, 명령 20개 → `lastSeq` 20, 공구 축 약 5 Hz, 관절 값 약 10 Hz),
T4 통과 (가짜 서버 `kill -9` → `CONNECTIONBROKEN` → `/teleop/end` → `TELEOP_ENDED SERVER_LOST`). 실물은 아직이다.

결과는 날짜와 함께 여기에 적는다.
