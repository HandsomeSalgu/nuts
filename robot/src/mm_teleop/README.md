# mm_teleop

관절·끝단(TCP) 공간 원격 조작과 손목 영상 터치 이동. 조종 화면이나 MQTT 브리지가 보낸
속도 비율 명령을 관절 목표로 바꿔 기존 조종 입구(`mm_connectivity`의 `joint_target_relay`)에 넘긴다.
명세: `Docs/spec/teleop-protocol.md` (터치 이동은 아직 명세에 없다, T-13).

> **지금 상태: 관절 1~4 를 관절 조작(질문 0~5, 7~10, 11/10 실물 확인), TCP 조작(질문 11~17, 11/10 실물 확인),
> 터치 이동(질문 18~26, 볼트 위로 공구를 수직으로 세워 다가감. PC 스모크 시험만. 실물 확인 전)으로 움직인다. 주축(관절 5)은 아직 움직이지 않는다 (질문 6).**
> 실물 시험은 작업대에서 팔만 놓고 한다 (질문 5-1, 7 의 운영 규칙). 차체에 단 뒤에는 `mount:=vehicle` 로 띄운다 (질문 24).
> `teleop_deadman.py`(끊김 처리), `teleop_motion.py`(속도·범위·앞섬 제한), `teleop_ik.py`(TCP → 관절, 작업 공간),
> `teleop_point.py`(터치 이동 목표와 한 주기), `teleop_node.py`는 안전 코드다. MR 에 리뷰어 2명을 지정한다.
> `touch_locate.py`·`touch_target.py`(화소 → 점)는 팔에 명령을 내지 않는다.

## 경로

```
조종 화면 / (나중) MQTT 브리지
  → /teleop/command (TeleopCommand, 속도 비율 -1 ~ 1)
  → teleop_node: 세션, 끊김 처리, 속도 상한, 비율 → 목표       ← 이 패키지
      TCP 명령은 IK(teleop_ik)로 관절 속도를 구한 뒤 같은 제한을 건다
  → /teleop/joint_target (JointState, rad)                      ← 녹화기가 '행동'으로 기록한다
  → joint_target_relay: 범위 자르기, 제어기별로 나누기          ← mm_connectivity
  → arm_controller (관절 1~4) / wrench_controller (관절 5) → so101_hardware
```

예전 TCP 경로(-160 조종 페이지 → MoveIt Servo → `servo_to_joint_target`, `input:=tcp`)는 그대로 있다.
이 노드의 TCP 조작은 그 경로를 쓰지 않는다 (질문 12).

터치 이동 (질문 18~26, `teleop_real.launch.py camera:=true touch:=true`):

```
손목 D405: 색 640×480 + 색에 맞춘 깊이 (/wrist/aligned_depth_to_color/*)
  → touch_target: /teleop/locate (화소 → 팔 받침 기준 점, 갈 수 있는지), /teleop/aim (공구가 향한 곳)
조작 화면: 영상을 누른다 → /teleop/locate → "이동"을 누르고 있는 동안
  → /teleop/command (space = SPACE_POINT, point, speed)
  → teleop_node: 점 바로 위 3 cm, 공구는 아래(−90°)를 목표로 직선으로 가면서 기울기도 함께 바꿈
    (TCP 조작과 같은 IK·제한을 지남) → reached 에서 멈춤
  → 그다음 TCP 앞(w)으로 다가간다
```

## 인터페이스

| 이름 | 종류 | 내용 |
| --- | --- | --- |
| `/teleop/start` | 서비스 `mm_interfaces/srv/TeleopStart` | 세션 시작. 지금 측정한 관절 1~5 위치를 첫 목표로 잡는다. 같은 세션을 다시 시작하면 그대로 받는다. 거부: `NOT_IDLE`(다른 세션 진행 중), `DRIVER_NOT_READY`(관절 측정값이 없거나 0.1 s 넘게 오래됨, 또는 관절 범위를 아직 모름), `EMPTY_SESSION_ID`, `ARM_POWER_FAILED`(실물: 팔을 켜지 못함, 질문 27). ⚠️ 실물(`hardware_component` 를 줄 때)은 새 세션을 받기 전에 팔 토크와 관절 제어기를 켠다 (질문 27) |
| `/teleop/end` | 서비스 `mm_interfaces/srv/TeleopEnd` | 세션 끝. 거부: `NOT_TELEOP`(세션 없음), `SESSION_MISMATCH`(다른 세션) |
| `/teleop/command` | 구독 `mm_interfaces/msg/TeleopCommand` (best effort, depth 1) | 세션 밖, 다른 세션, 마지막 번호 이하인 명령은 버린다. 최신 명령 하나만 쓴다. 형식이 틀리면 정지로 처리한다. `space` 가 `SPACE_JOINT` 면 `joint`, `SPACE_TCP` 면 `tcp`(공구 접근 방향 기준 앞·왼쪽·위·기울기), `SPACE_POINT` 면 `point`(터치한 점, 팔 받침 기준 m, 절댓값 1 m 이하)와 `speed`(빠르기 비율 0~1, 0 이면 정지 명령)를 쓴다. 쓰지 않는 필드는 0 이어야 한다 |
| `/teleop/joint_target` | 발행 `sensor_msgs/JointState` | 관절 1~4 목표 [rad]. 세션 동안 50 Hz. 세션이 끝나면 멈추고, 팔은 마지막 목표에 선다 |
| `/teleop/state` | 발행 `mm_interfaces/msg/TeleopState` (transient local) | 세션, 마지막 번호, `holding`, `armed`, `limited`, `reached`(터치 이동이 목표에 닿고 팔도 따라옴), 세션이 없을 때 스스로 끝낸 사유 `ended_reason`(`SESSION_TIMEOUT`, `ARM_LOST`. 요청으로 끝났으면 ""). 바뀔 때 바로, 그 밖에는 1 Hz |
| `/joint_states` | 구독 `sensor_msgs/JointState` | 세션 시작 자세, 앞섬 제한. 관절마다 받은 시각을 따로 보고, 0.1 s 넘게 오래된 관절은 옮기지 않는다 |
| `/robot_description` | 구독 `std_msgs/String` (transient local) | 관절 1~4 의 URDF 범위와 `arm_base_link` → `gripper_frame_link`(TCP) 관절 사슬. 범위를 읽기 전에는 세션을 시작하지 않는다. 사슬을 못 읽으면 TCP 명령으로는 움직이지 않는다(`limited` 에 `tcp_unavailable`) |

| 매개변수 | 기본값 | 뜻 |
| --- | --- | --- |
| `max_velocity` | 0.3 rad/s | 비율 1 일 때 관절 속도. 0.45 를 넘으면 노드가 뜨지 않는다 (서보 자체 한계 0.46 rad/s) |
| `max_lead` | 0.1 rad | 목표가 측정 위치보다 앞설 수 있는 거리 |
| `joint_min`, `joint_max` | `[-inf ×4]`, `[inf ×4]` | 관절 1~4 순서의 범위 [rad]. URDF 범위를 더 좁힐 때만 쓴다 (넓힐 수는 없다). 실물에서 잰 값을 넣는다 (질문 5-1) |
| `max_linear_velocity` | 0.05 m/s | TCP 비율 1 일 때 축마다 직선 속도. 0.1 을 넘으면 노드가 뜨지 않는다 (질문 14) |
| `max_pitch_velocity` | 0.3 rad/s | TCP 비율 1 일 때 기울기 속도. 0.45 를 넘으면 노드가 뜨지 않는다 (질문 14) |
| `tcp_min_z`, `tcp_min_radius` | 0.02 m, 0.10 m | TCP 작업 공간: 팔 받침 바닥면 위 높이 하한, 베이스 회전축 거리 하한 (질문 16). `config/teleop.yaml` 에 있고 작업대에서 재서 고친다. 차체에 달면 높이 하한은 바닥 2 cm 위(−0.09 m, `config/mount_vehicle.yaml`, 질문 24) |
| `tcp_keepout` | `[0.0 ×6]` (없음) | TCP 가 들어가면 안 되는 축 정렬 상자 [m], 팔 받침 기준. 상자마다 `x_min, x_max, y_min, y_max, z_min, z_max` 를 이어 붙인다. 부피 0 인 상자는 뺀다. 작업대에는 없고, 차체에 달면 차체 몸체와 LiDAR 두 상자 (`config/mount_vehicle.yaml`, 질문 24) |
| `point_standoff` | 0.03 m | 터치 이동의 목표 TCP 를 터치한 점 바로 위 이만큼에 둔다 (질문 25). 0.01~0.1 m. `config/teleop.yaml` |
| `hardware_component` | `""` (켜지 않음) | ⚠️ 첫 세션 시작 때 켤 ros2_control 부품 (질문 27). 실물 `teleop_real.launch.py hardware:=real` 이 `So101Arm` 을 준다. 비어 있으면 지금처럼 아무것도 켜지 않는다 (mock·읽기 전용·시뮬) |
| `activate_controllers` | `arm_controller`, `wrench_controller` | 부품을 켠 뒤 켤 제어기 |
| `controller_manager` | `/controller_manager` | 위 둘을 켜는 서비스의 이름공간 |
| `auto_rejoin` | `true` | ⚠️ 오류 난 팔 다시 붙이기 (질문 28). `hardware_component` 가 있을 때만. 끄면 전처럼 서비스를 다시 띄워야 한다 |

터치 이동의 빠르기는 `speed` × `max_linear_velocity` (직선 빠르기)다. 마지막 걸음은 목표를 넘지 않게 줄인다.
`config/teleop.yaml` 은 `/**` 로 적혀 있어 `touch_target` 도 같은 범위·작업 공간·standoff 로 갈 수 있는지 본다.

`touch_target` (팔에 명령을 내지 않는다):

| 이름 | 종류 | 내용 |
| --- | --- | --- |
| `/teleop/locate` | 서비스 `mm_interfaces/srv/TeleopLocate` | 색 영상 화소 (u, v) → 팔 받침 기준 점, 카메라 거리, 갈 수 있는지(`reachable`, 못 가면 `unreachable` 사유)와 목표 TCP. 거부 사유는 srv 주석 (질문 21). 부를 때마다 로그에 결과를 남긴다 |
| `/teleop/aim` | 발행 `mm_interfaces/msg/TeleopAim` | 공구 축(TCP 앞 0~0.30 m)을 영상에 투영한 점들과, 축이 깊이 영상의 표면과 만나는 곳(`hit`)의 화소와 거리. 5 Hz |
| `/wrist/aligned_depth_to_color/image_raw`, `.../camera_info` | 구독 | 색 영상에 맞춘 깊이 (16UC1 mm 또는 32FC1 m)와 K. 0.5 s 넘게 끊기면 `STALE_IMAGE` |
| `/joint_states` | 구독 | 깊이 영상 0.5 s 전부터 팔이 서 있었는지 (`ARM_MOVING`), 갈 수 있는지 볼 때의 시작 자세 |
| `/robot_description`, TF | 구독 | 관절 범위·TCP 사슬, 카메라 → `arm_base_link` 와 `gripper_frame_link` → 카메라 (robot_state_publisher) |

| 매개변수 | 기본값 | 뜻 |
| --- | --- | --- |
| `joint_min`, `joint_max`, `tcp_min_z`, `tcp_min_radius`, `tcp_keepout`, `point_standoff` | 위와 같음 | teleop_node 와 같은 설정 파일 (`mount:=vehicle` 이면 `mount_vehicle.yaml` 을 덮음). 목표가 금지 상자 안이면 `TCP_KEEPOUT` |
| `depth_topic`, `info_topic` | `/wrist/aligned_depth_to_color/image_raw`, `.../camera_info` | |
| `aim_rate` | 5 Hz | `/teleop/aim` 주기 |
| `aim_min_distance` | 0 m | TCP 에서 이보다 가까운 곳은 표면으로 보지 않는다. 공구 자신이 영상에 비쳐 십자가 공구 끝에 붙어 있으면 키운다 (작업대에서 확인) |

TCP 조작에서 관절 속도 상한은 `max_velocity` 다. IK 가 구한 관절 속도가 이를 넘으면 모든 관절을 같은 비율로 줄인다 (질문 14).

목표는 URDF 범위와 `joint_min`/`joint_max` 가 겹치는 구간 안에 둔다. 범위 끝에 닿은 관절은 `limited` 로 알린다.
이미 범위 밖인 관절은 안으로 끌어당기지 않고 더 밖으로만 못 가게 한다 (relay 와 같은 규칙).
드라이버(-172)는 별도로 보정 범위에서 10° 안쪽, URDF 범위에서 0.03 rad 안쪽으로 한 번 더 자른다.

```bash
ros2 launch robot_moveit_config teleop_real.launch.py   # mock 하드웨어, input:=joint (기본) 이라 teleop_node 가 뜬다
ros2 service call /teleop/start mm_interfaces/srv/TeleopStart "{session_id: tp-1}"
ros2 service call /teleop/end mm_interfaces/srv/TeleopEnd "{session_id: tp-1}"
```

명세와 다른 점: 터치 이동(`SPACE_POINT`, `TeleopState.reached`, `/teleop/locate`, `/teleop/aim`)은 명세에 없다.
로봇 쪽을 먼저 만들고 관제 웹·서버 연동 때 명세에 넣는다 (T-13, 질문 23). `EMPTY_SESSION_ID`는 명세 4.1 에 없다. 기본값으로 만든 명령(세션 ID "")이 세션에 붙지 않게 막는다.
`TeleopState.armed`도 명세 4.3 에 없다. 화면이 "손을 뗐다가 다시 누르세요"를 띄우는 데 쓴다 (질문 3-2).
명세의 `STOPPED`·`FAULT`, 지시 실행 중의 `NOT_IDLE`은 로봇 모드를 아는 쪽(나중의 로봇 에이전트)이 정한다.
스스로 끝낸 세션(명세 4.4 `TELEOP_ENDED` `SESSION_TIMEOUT`, `ARM_LOST`)은 `/teleop/state`의 빈 세션과 `ended_reason`으로 알린다. 서버 경로에서는 MQTT 브리지가 이 사유로 `TELEOP_ENDED`를 보낸다 (-207).

## 설계 기록

질문마다 HW(이승민)가 정한다. 정하면 날짜와 함께 아래 표로 옮긴다.

| # | 질문 | 결정 | 날짜 |
| --- | --- | --- | --- |
| 0 | 기존 조종 입구를 쓸지 | 쓴다. 이 노드는 `/teleop/joint_target` 을 내고, 범위 자르기와 제어기 전송은 relay 가 한다. 녹화기·TCP 경로와 같은 토픽을 쓰고, relay 가 제어기 바로 앞의 마지막 관문이 된다 | 2026-11-09 |
| 1 | 제어기에 명령을 주는 방식 | 짧은 궤적을 JTC 에 계속 보낸다. 목표를 50 Hz 로 조금씩 옮기고(목표 += 비율 × 최대 속도 × 주기), relay 가 점 하나짜리 궤적으로 넘긴다. 명령이 멈추면 팔은 마지막 목표에 선다. 제어기 전환은 없고 MoveIt 과 같은 제어기를 쓴다. 충돌 검사는 하지 않고 관절 범위만 본다 | 2026-11-06 |
| 2 | 언제 명령을 받을지 | `/teleop/start` 부터 `/teleop/end` 까지만. 시작할 때 측정한 관절 위치가 첫 목표다. 세션 밖이나 다른 세션의 명령은 버린다 | 2026-11-09 |
| 3 | 명령이 끊겼을 때 | 노드가 명령을 받은 시각(단조 시계)으로 판단한다. `T_hold` 0.25 s 넘게 없으면 멈춘다(`holding`, 세션은 유지). 멈춘 뒤와 세션 시작 직후에는 모든 값이 0 인 명령을 한 번 받아야 움직인다(재무장). `T_session` 5 s 넘게 없으면 세션을 끝낸다. 형식이 틀린 명령(명세 T-10)은 정지로 처리하고 무장도 푼다. 보완(리뷰): 제어 주기 자체가 `T_hold` 넘게 밀려도(실행기 멈춤) 똑같이 멈춘다 | 2026-11-09 |
| 4 | 속도 상한과 목표 도달 시간 | 비율 1 일 때 모든 관절 0.3 rad/s (서보 자체 한계 0.46 rad/s 보다 낮게). 도달 시간은 relay `min_duration` 0.05 s 그대로. 목표가 측정 위치보다 0.1 rad 넘게 앞서게 되면 그 관절은 더 나아가지 않고 `limited` 로 알린다. 보완(리뷰): 관절 측정값이 0.1 s 넘게 오래되면 그 관절은 옮기지 않는다. 세션 시작도 같은 기준이라, 첫 목표가 옛 자세여서 시작하자마자 팔이 끌려가는 일이 없다 | 2026-11-09 |
| 9 | relay 의 실물용 안전망 | 실물 구성(`teleop_real.launch.py`)에서만 켠다. 범위로 자른 목표가 측정 위치에서 0.2 rad 넘게 먼 관절이 하나라도 있으면(측정값이 없어도) 목표 전체를 버린다(`max_jump`). 이동 시간 계산용 `max_velocity` 를 2.0 에서 0.45 rad/s 로 낮춘다. Servo 경로에도 똑같이 걸린다. 시뮬은 그대로 | 2026-11-09 |
| 10 | 막힌 팔에서 손을 뗐을 때 (리뷰 지적: 목표가 최대 0.1 rad 앞선 채 남아 서보가 장애물을 계속 민다) | 관절의 비율이 0 이 아니다가 0 이 되는 순간(끊김으로 멈출 때 포함)과 세션이 끝날 때, 목표가 측정 위치에서 0.05 rad 넘게 떨어져 있으면 측정 위치로 당긴다. 평소 따라가는 차이(약 0.02 rad)는 그대로 둔다(매번 당기면 중력 때문에 팔이 내려앉는다). 손을 뗀 순간에만 하므로 가만히 있는 팔을 밀어도 목표는 따라가지 않는다 | 2026-11-09 |
| 5 | 부딪히지 않게 관절 범위를 따로 좁힐지 | 5-1: 첫 실물 시험은 드라이버 범위 그대로, 느린 속도와 사람 감시로 하면서 관절별로 닿기 시작하는 각도를 잰다. 지금은 팔이 차체에 붙지 않은 작업대 시험이라 작업대·손목 카메라·팔끼리의 간섭만 잰다. **차체가 완성돼 팔을 장착하면 다시 재서 값을 바꾼다.** 5-2: 범위를 거는 틀을 지금 넣는다 (URDF 범위 ∩ `joint_min`/`joint_max`). 범위 끝에서 목표가 앞서 나가던 것(반대로 누를 때 약 0.33 s 늦음)도 없어졌다. MoveIt 충돌 검사(관절 조합)는 다음 단계 | 2026-11-09 |
| 7 | 정지(STOP)를 받았을 때 | 첫 시험은 운영 규칙으로 한다: 조작자가 손을 떼면 멈춘다. 지켜보는 사람이 멈추라고 하면 `/teleop/end`. 위급하면 배터리 담당이 모터 배터리를 뺀다. 노드의 STOP 처리(정지 상태 유지, 해제 전까지 시작 거부)는 명세 T-7 을 정할 때 로봇 에이전트와 함께 만든다 | 2026-11-09 |
| 8 | 조종 입구에 두 입력(이 노드, Servo 경로)이 함께 들어올 때 | `teleop_real.launch.py` 의 `input` 인자로 하나만 띄운다. `joint`(기본)는 이 노드만, `tcp` 는 Servo 경로(move_group, Servo, servo_to_joint_target)만. 실행 중에 바꿔 쓰는 것은 로봇 에이전트가 모드를 관리할 때 다시 본다 | 2026-11-09 |
| 11 | 끝단(TCP) 6방향 조작의 기준 좌표계 | 공구 접근 방향 기준. 앞/뒤 = 공구가 향한 방향(접근축), 위/아래 = 접근축에 수직이며 팔이 서 있는 수직면 안, 좌/우 = 수평이며 접근축에 수직. 주축(wrist_roll)은 빼고 본다(계속 도는 렌치라 그리퍼 좌표를 쓰면 방향이 같이 돈다). 손목 카메라 화면과 거의 같은 방향이다 | 2026-11-10 |
| 12 | TCP 조작을 어디에 만들지 | 이 노드에 넣는다. 세션·끊김·앞섬·범위·relay 를 관절 조작과 같이 지난다. IK 는 -148 `ee_twist_to_joint.py` 의 감쇠 최소제곱과 URDF 순기구학을 `teleop_ik.py` 로 옮겨 쓴다. Pi 에 MoveIt 을 띄우지 않는다. 충돌 검사는 없다(질문 16 의 작업 공간 제한으로 보완, MoveIt 충돌 검사는 다음 단계). 예전 Servo 경로는 그대로 둔다 | 2026-11-10 |
| 13 | 접근 기울기(pitch) | 6방향으로 움직이는 동안은 기울기를 지키고, 기울기를 바꾸는 키 2개를 따로 둔다(입력 8개). 기울기 키는 TCP 위치를 그대로 두고 방향만 바꾼다. 좌우로 기울이는 키는 없다(5축 팔) | 2026-11-10 |
| 14 | 속도 상한 | 비율 1 일 때 직선 0.05 m/s(축마다), 기울기 0.3 rad/s. IK 결과에서 한 관절이라도 `max_velocity`(0.3 rad/s)를 넘으면 모든 관절을 같은 비율로 줄인다(방향 유지). 첫 시험은 속도 1~3 | 2026-11-10 |
| 15 | TCP 조작 중 한 관절이 범위 끝·앞섬 제한에 걸릴 때 | 관절마다 이번 주기에 갈 수 있는 몫을 구해 가장 작은 몫을 모든 관절에 똑같이 건다(`advance_coordinated`). 서보가 늦으면 같은 방향으로 느려지고, 범위 끝에 닿으면 그 방향으로는 전체가 멈춘다. 끝단이 엉뚱한 방향(예: 작업대 쪽)으로 가지 않는다. 걸린 관절은 `limited` | 2026-11-10 |
| 16 | 작업 공간 | TCP(툴체인저 소켓 축, 입구에서 7 mm 안쪽, URDF `gripper_frame_link`) 한 점에 높이 하한 `tcp_min_z`(팔 받침 바닥면 위)와 베이스 회전축 거리 하한 `tcp_min_radius`. 한계 쪽으로 가는 걸음만 같은 비율로 줄여 멈추고 멀어지는 쪽은 그대로. 처음 값 0.02·0.10 m 는 가정값이라 작업대에서 재서 고친다. 다 뻗은 자세(특이점)는 감쇠(λ 0.02)와 질문 14 의 속도 줄임으로 느려지게 둔다. 팔꿈치·카메라·소켓 옆면은 보지 않는다. 보완(리뷰): 한계에 붙어 수평으로 갈 때 계산 오차로 서 버리지 않게 0.5 mm 여유를 둔다(`WORKSPACE_SLACK`). 높이 0 은 `arm_base_link` 원점이고 메시상 받침 바닥은 그보다 2.4 mm 아래다. TCP 가 주축 축 위에 있다고 보고 계산한다(툴체인저는 맞음, 기본 그리퍼는 약 8 mm 어긋남). 특이점 가까이에서는 감쇠 때문에 속도뿐 아니라 방향도 조금 틀어질 수 있다(작업 공간 제한은 실제 걸음으로 보므로 그대로 지켜진다) | 2026-11-10 |
| 17 | 명세 | `Docs/spec/teleop-protocol.md` v0.2: `tcp` 를 `base_footprint` 축에서 공구 접근 방향 기준으로 바꾸고 `limited` 에 작업 공간 한계를 더함. T-11 정함. 메시지 형식(`TeleopCommand.tcp` 4칸)은 그대로 | 2026-11-10 |
| 18 | 손목 영상 터치 이동 (-68): 움직이는 방식 | 누르고 있는 동안만 다가간다. 영상을 눌러 목표를 고르고 "이동"을 누르고 있는 동안만 움직이며, 손을 떼면 다른 조작과 같이 멈춘다(끊김 처리·재무장·손 뗄 때 당기기 그대로). 한 번 누르면 끝까지 가는 방식은 나중에 새 이슈로 바꾼다 | 2026-11-10 |
| 19 | 목표 자세 | **질문 25 로 바뀜(11/12).** 터치한 점에서 공구 접근 방향 반대로 3 cm(`point_standoff`) 앞에 TCP. 접근 방향 = 베이스 회전축에서 점을 향하는 수평 방향을 지금 지키는 기울기만큼 숙인 것(5축 팔이 낼 수 있는 공구 방향). 목표에 서면 공구 축이 점을 지나고, 그다음은 TCP 앞(`w`)으로 다가간다. 화면에는 공구 축이 표면과 만나는 곳을 십자로 그린다(`/teleop/aim`) | 2026-11-10 |
| 20 | 어디에 만들지 | 둘로 나눈다. 점 찾기는 `touch_target` 의 `/teleop/locate`(화소 → 팔 받침 기준 점, 거리, 갈 수 있는지와 사유. 팔은 움직이지 않음). 움직임은 이 노드의 `SPACE_POINT`(TeleopCommand `point`, `speed`): 목표를 질문 19 대로 잡고, 접근 방향 기준 TCP 비율로 바꿔 TCP 조작과 같은 IK·제한(관절 속도 상한, 작업 공간, 범위, 앞섬)을 지나 직선으로 간다. 목표 관절 값이 목표에서 1 mm 안이면 멈추고, 팔(측정값)이 관절마다 0.05 rad 안으로 따라오면 `reached`(보완(리뷰): 목표는 측정보다 0.1 rad 까지 앞서므로, 목표 기준으로만 알리면 그때 손을 뗀 팔이 질문 10 의 당김으로 못 미친 채 섰다). `point_standoff` 는 1~10 cm(0 은 깊이 오차만큼 공구가 물체를 밀어 거부). 갈 수 있는지는 반복 IK 로 목표에서만 본다(가는 길이 한계에 걸리면 움직일 때 `limited`) | 2026-11-10 |
| 21 | 깊이와 거부 기준 | D405 깊이 1280×720 30fps(최대), 색 640×480 30fps(-82 데이터셋 약속 그대로), 깊이를 색 영상에 맞춘다(`align_depth`, 결과는 색 해상도, Pi 에서 코어 하나 정도). 화소 둘레 7×7 의 유효 깊이 중앙값. 거부: 유효 50 % 미만, 7~50 cm 밖, 깊이 퍼짐 1 cm 초과, 팔이 움직이는 중. 구현하며 정한 것(확인 필요): 퍼짐은 튀는 화소 몇 개로 거부하지 않게 10~90 백분위 차로 본다. 움직임은 순간 속도 0.02 rad/s 대신 깊이 영상 0.5 s 전부터 지금까지 관절마다 움직인 폭 0.01 rad(= 0.02 rad/s × 0.5 s)로 본다. 순간 속도는 서보 한 눈금(0.0015 rad) 떨림에도 넘고, 0.5 s 는 사람이 본 화면 영상의 지연을 덮는다. 바뀜(11/17, -207 Pi CPU): 깊이 848×480 30fps. 1280×720 과 화각이 같고 맞춘 결과는 그대로 640×480 이라 화소 간격은 거의 같다. 스테레오 깊이 잡음은 가로 화소 수에 반비례해 약 1.5배가 되니, 50 cm 쪽에서 '깊이가 고르지 않음'이 늘면 되돌린다 | 2026-11-10 |
| 22 | 카메라 자세 정확도 | CAD(URDF) 값으로 시작하고 작업대에서 두 단계로 잰다: (1) 작업대 면 여러 점을 눌러 높이가 고르게(약 −2 mm, 질문 16) 나오는지, (2) 표시한 점으로 이동한 뒤 TCP 앞으로 다가가 빗나간 거리. 5 mm 이하면 그대로, 넘으면 손-눈 보정을 따로 한다. 엔드이펙터 끝 설계가 바뀌면 URDF `gripper_frame_link` 만 고친다 | 2026-11-10 |
| 23 | 화면 | 작업대 콘솔을 먼저 만든다(-117, rosbridge 9090 + web_video_server 8080 에 바로 붙음). 바뀜(같은 날, -117 질문 5): 따로 콘솔을 두지 않고 관제 웹 원격 조작 화면(`frontend/src/pages/Teleop.tsx`, `#/robots/mm-01/teleop`)으로 만들고 전송만 갈아 끼운다. 지금은 개발 서버에서 rosbridge 직접, 서버·MQTT 경로와 명세의 POINT 명령·위치 요청·영상 경로(T-13)는 작업대 확인 뒤 FE·BE 와. `frontend/README.md` '원격 조작 화면', 실물 시험은 아래 '터치 이동 실물 시험' | 2026-11-11 |
| 24 | 차체에 단 뒤 작업 공간 | 차체에 달면 팔 받침이 상판(바닥 위 0.110 m) 위라 그보다 아래까지 닿아야 한다(HW). 관절 범위로는 팔 받침 아래 약 0.24 m 까지 닿는다(축에서 10~20 cm). 높이 하한 하나를 내리면 팔을 옆·뒤로 돌려 내려갈 때 TCP 가 차체 안으로 들어가므로 (가) 바닥 평면 + 금지 상자로 막는다: 높이 하한은 바닥 2 cm 위(−0.09 m), 차체 몸체(바퀴 포함)와 차체 앞으로 튀어나온 LiDAR(받침 포함)는 TCP 가 들어가면 안 되는 축 정렬 상자(여유 2 cm). 상자 쪽으로 가는 걸음만 줄이고(면을 따라서는 감, 0.5 mm 여유는 질문 16 과 같음), 직선 경로가 상자 면에 닿는 비율을 정확히 구한다. 위치 찾기는 목표가 상자 안이면 `TCP_KEEPOUT`. 작업대(`mount:=bench`, 기본)는 상자 없이 높이 하한 0.02 그대로, 차체는 `mount:=vehicle`(`config/mount_vehicle.yaml`). 구현하며 정한 것(확인 필요): LiDAR 는 팔 바로 앞(팔 받침 기준 x 0.115, 상판 위 0.04 m)에 있어 같이 막는다. 그래서 정면으로 내려가려면 축에서 11.5 cm 넘게, 아니면 옆으로 약 20° 돌아야 한다. 툴 랙은 공구를 바꿀 때 TCP 가 들어가야 해서 넣지 않았다. 값은 URDF 가정값(차체 치수, `arm_x`, `lidar_x`·`lidar_h`)에서 구했으니 조립 뒤 재서 고친다. 엔드이펙터 끝이 TCP 보다 튀어나오면 그만큼 여유를 더한다. TCP 한 점만 본다(팔꿈치·손목 카메라가 상판 모서리에 닿는지는 지켜보는 사람) | 2026-11-11 |
| 25 | 볼트에 수직으로 다가가기 | 나사를 조이려면 비트가 볼트·너트에 수직이어야 한다(HW). 설비 볼트는 모두 M4 머리가 위다(하드웨어 구조 4-3, 5-2: 수직 접근하려고 그렇게 정함). 그래서 (가) 터치 이동은 늘 수직으로 다가간다: 목표 TCP 는 터치한 점 바로 위 3 cm(`point_standoff`), 공구는 정확히 아래(기울기 −90°, `APPROACH_PITCH`). 도착하면 TCP 앞(`W`)이 볼트 축을 따라 내려가는 방향이다. 5축 팔은 공구 축이 늘 베이스 회전축을 지나는 수직면 안이라 아래 방향은 닿는 곳 어디서든 낼 수 있다. 위치 찾기의 '갈 수 있는지'도 이 목표 자세로 본다. 깊이 영상의 표면 법선으로 정하는 안(나)은 M4 머리(약 7 mm, 20 cm 에서 화소 10여 개)에서 흔들리고 팔이 낼 수 없는 방향을 따로 다뤄야 해서, 화면 버튼으로 먼저 숙이는 안(다)은 두 단계라 뺐다. 닿는 범위(실물 URDF, 공구 수직): 팔 받침 위로는 TCP 약 4~7 cm 까지(회전축에서 8~24 cm), 28 cm 에서 1 cm, 32 cm 부터는 없음. 목표가 점보다 3 cm 위라 작업대에서는 볼트 머리가 팔 받침 높이 근처여야 한다. 차체에 달면(질문 24) 아래로 약 0.24 m 까지 | 2026-11-12 |
| 26 | 기울기를 언제 바꿀지 | (가) 직선으로 가면서 함께 바꾼다. 남은 거리와 남은 각도가 동시에 끝나게 오래 걸리는 쪽(거리 ÷ 비율 × `max_linear_velocity`, 각도 ÷ 비율 × `max_pitch_velocity`)에 맞춰 나누고 매 주기 다시 계산한다. 위치 1 mm, 기울기 1° 안이면 목표에 닿은 것(`reached` 는 질문 20 과 같이 팔이 따라온 뒤). 먼저 제자리에서 숙이는 안은 손목·카메라가 TCP 둘레로 크게 휘둘려, 다가간 뒤 숙이는 안은 볼트 바로 옆에서 휘둘러 뺐다. 기울기를 바꾸는 동안 한 걸음의 선형 근사로 TCP 가 몇 mm 밀렸다가 끝에서 맞는다(TCP 기울기 키와 같음, 11/10 실물 17° 에 1.1 mm). 둘을 함께 하면 관절 속도 상한(질문 14)에 더 자주 걸려 전체가 같은 비율로 느려진다 | 2026-11-12 |
| 27 | 실물 팔을 언제 켤지 (-207 자동 시작) | ⚠️ 안전 로직 (사람 검토 대상). Pi 를 켜면 로봇 전체를 자동으로 띄우므로(-207), 그때 팔이 힘을 받지 않게 **부팅·launch 때는 끄고 첫 세션 시작 때 켠다**(HW 결정). `hardware:=real input:=joint` 는 부품 `So101Arm` 을 토크 없이(inactive) 띄우고 `arm_controller`·`wrench_controller` 도 꺼 둔다. inactive 부품도 읽기는 하므로 `/joint_states` 는 나온다. 새 세션의 `/teleop/start` 가 `list_hardware_components`·`list_controllers` 로 상태를 보고, 부품(토크 켬, 드라이버가 지금 자세를 목표로 잡음) → 제어기(켜질 때 지금 자세를 잡음) 순서로 켠 뒤 켠 다음의 관절 측정값을 받고 세션을 시작한다. 전체 4 s 안(화면·키보드 응답 대기 5 s 보다 짧게)에 못 하면 `ARM_POWER_FAILED`. 이미 켜져 있으면(두 번째 세션부터) 건드리지 않는다. 세션이 끝나도 끄지 않는다(끄면 팔이 떨어진다). 끄는 것은 launch 종료뿐이고 지금처럼 토크가 꺼진다. 켜는 동안 겹친 시작 요청은 같은 결과를 기다린다. 드라이버 오류 뒤(부품이 unconfigured)면 켜지 않고 거부한다(질문 28 이 다시 붙인 뒤에 켠다). `input:=tcp`(Servo 경로)는 예전처럼 launch 때 켠다. `ARM_POWER_FAILED` 는 명세 teleop-protocol v0.6 4.1 에 넣었다 | 2026-11-17 |
| 28 | 오류 난 팔을 다시 붙이기 (-207 임시 조치) | ⚠️ 안전 로직 (사람 검토 대상). 11/17 Pi 에서 서보 어댑터가 있는 USB 허브 USB2 쪽이 1시간에 14번 끊겼고, 드라이버가 읽기 오류를 내 부품이 unconfigured 로 빠지고 controller_manager 가 그 부품을 쓰는 제어기(joint_state_broadcaster 포함)를 껐다. 팔은 서비스를 다시 띄울 때까지 쓸 수 없었다. 사용자 결정(11/17 "오류 난 팔을 알아서 다시 붙이게, 임시 조치"): teleop_node 가 2 s 마다 팔 관절 측정값을 보고, 1 s 넘게 끊겼으면 부품 상태를 본다. unconfigured 면 (1) 세션이 있으면 끝낸다 (관절 제어기가 꺼져 조종이 되지 않는다. 다시 시작하면 질문 27 대로 다시 켠다) (2) 부품을 다시 설정한다(unconfigured → inactive, 토크는 건드리지 않음: 드라이버 on_error 가 토크를 그대로 두어 서보는 마지막 목표에 서 있고, on_configure 는 서보 설정이 다를 때만 토크를 끄고 쓴다) (3) joint_state_broadcaster 를 다시 켠다 (모든 인터페이스를 내는 설정이라 켜질 때 있던 부품만 낸다. 켜져 있으면 껐다 켠다. Humble 은 한 번에 끄고 켜기를 받지 않아 두 번 부른다). 부품이 켜져 있는데(active) 측정값만 끊기면 세션은 두고 broadcaster 만 다시 켠다. 부팅 중 spawner 와 겹치지 않게 `/joint_states` 를 한 번 받은 뒤부터 본다. 시작 요청과 같은 묶음(한 번에 하나)이라 팔 켜기와 겹치지 않는다. 같은 길로 Pi 가 서보 전원보다 먼저 켜진 경우도 붙는다: 실물 launch 가 `shutdown_on_initial_state_failure: false` 라 부품 설정이 실패해도 controller_manager 가 남는다 (사용자 결정 11/17). finalized·controller_manager 가 죽은 경우는 서비스를 다시 띄운다. 허브 끊김 자체는 서보 어댑터를 Pi 에 바로 꽂아 푼다 (`hardware-architecture.md` 4-2) | 2026-11-17 |

정할 것:

| # | 질문 | 지금 제안 |
| --- | --- | --- |
| 6 | 주축(관절 5) 조그 속도와 조이는 방향의 부호 | 스텝 모드 전환(-165) 뒤에 정한다 |

## 첫 작업대 시험 (팔만, 차체 미장착)

실물을 움직이는 일이라 사람이 한다 (CLAUDE.md). 사람 둘: 조작자, 그리고 팔 옆에서 지켜보며 모터 배터리를 바로 뺄 수 있는 사람.

준비:
1. 보정 파일: 4번 영점이 바뀌었다(11/09, Homing_Offset -1945). 이 값은 `robot/config/arm_calibration.yaml` 에 들어 있다. 드라이버는 EEPROM 과 이 파일이 다르면 시작을 거부하므로, 영점을 다시 바꾸면 이 파일도 같이 고친다.
2. 5번 서보: 지금 스텝 모드(3)라 드라이버(-172, 속도 모드 1 기대)가 시작을 거부한다. 드라이버가 모드 3 을 지원하기 전까지는 165 인수인계(`robot/rpi/README.md` '5번 스텝 모드')대로 모드 1 로 되돌린다. 주축은 이 조작에서 쓰지 않는다.
3. 드라이버의 ⚠️ 사람 확인 값: `so101_real.ros2_control.xacro`(서보 속도·가속, 범위 여유, 목표 이동 상한), `ros2_controllers_real.yaml`(5번 PID).
4. 배포 (PC): `robot/rpi/deploy.sh` (커밋된 내용을 Pi 의 `~/mm/releases/<커밋>` 에 풀고 빌드, `~/mm/current` 로 바꿈).
5. 장치 이름 (Pi): `ls -l /dev/servo_bus` 가 `ttyACM*` 를 가리켜야 한다. launch 는 기본으로 이 이름을 연다(`port:=`).
   없으면 `robot/rpi/README.md` '장치 이름 고정'대로 규칙을 설치한다. `ttyACM0` 을 직접 쓰지 않는다(꽂는 순서에 따라 NUCLEO 일 수 있다).

순서 (Pi, tmux 창 둘. SSH 가 끊겨도 키 입력이 끊기면 멈춘다):

```bash
source ~/mm/current/robot/rpi/mm_env.sh
ros2 launch robot_moveit_config teleop_real.launch.py                          # 1) mock: 키보드까지 경로 확인
ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real_readonly  # 2) 읽기만: /joint_states 가 실제 자세와 맞는지
ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real           # 3) 실물 조작
ros2 run mm_teleop teleop_keyboard.py                                          # 다른 창에서. q/a w/s e/d r/f (윗줄 들어 올림 -, 아랫줄 숙임 +), m TCP, h 시작 자세, 1~9 속도, x 끝
```

- 시작 자세(`h`): 누르고 있는 동안만 관절 1~4 를 시작 자세 쪽으로 조그한다. 키보드가 `/joint_states` 를 읽어 관절마다 방향을 정하고, 남은 차이가 0.2 rad 안이면 줄여서(최소 비율 0.05), 0.01 rad 안이면 0 을 보낸다. 다른 키와 같은 관절 비율 명령이라 위 안전 규칙이 그대로 걸린다. 자세 값은 `keyboard_jog.py` 의 `HOME_POSE` (ACT v2 시연 공통 시작 자세, 11/16 차체 위에서 잼. lift 는 h 로 실제 도착하는 -1.66). 바꿀 때: `ros2 run mm_teleop teleop_keyboard.py --ros-args -p home_pose:="[0.0, -0.8, -0.14, 1.5]"`.

- 3) 은 토크 없이 뜬다(질문 27). 키보드가 세션을 시작할 때 토크가 켜지고, 그때 범위 밖에 있던 관절(접은 자세의 2번 등)은 드라이버가 0.2 rad/s 로 범위 안으로 끌어온다. 조작과 관계없이 팔이 조금 움직인다.
- 속도 비율은 1~3(0.03~0.09 rad/s)으로 시작한다.
- 범위 재기(질문 5-1): 관절마다 천천히 끝까지 가 보고, 작업대·손목 카메라·팔끼리 닿기 직전의 `/joint_states` 값을 적는다. 여유를 두고 `config/teleop.yaml` 의 `joint_min`/`joint_max` 에 넣는다. 차체에 장착하면 다시 잰다.
- 정지(질문 7): 손을 떼면 멈춘다. 지켜보는 사람이 멈추라고 하면 키보드에서 `x`(세션 끝). 위급하면 배터리를 뺀다.

11/10 첫 시험 (작업대, 팔만). mock 에서는 드러나지 않던 두 가지를 고친 뒤 관절 1~4 가 속도 3(0.09 rad/s)을 따라갔다:

| 증상 | 원인 | 고친 곳 |
| --- | --- | --- |
| elbow 가 접힌 자세에서 펴지지 않음 (목표가 0.195 rad 앞서도 1틱도 안 움직임) | JTC 가 새 궤적마다 측정 위치에서 보간을 다시 시작해, 50 Hz 로 보내는 목표가 서보에 측정 위치로만 갔다 | `ros2_controllers_real.yaml` `interpolate_from_desired_state: true` |
| lift 를 올릴 때 0.059 rad/s 에서 막힘 | 서보 가속 20 이 50 Hz 목표 스트리밍과 맞지 않음 (≈ 20×100 step/s² × 0.02 s) | `so101_real.ros2_control.xacro` `acceleration` 254 |

고친 뒤: elbow 를 1.54 → 1.20 rad 로 펴고 다시 접음, 측정 위치와 목표 차이 0.035 rad 이하, `limited` 없음.
접은 자세(쉬는 자세)에서 elbow 는 1.70 rad 로 드라이버 범위(1.522)보다 바깥이라, 시작할 때마다 범위 안으로 끌려 들어온다.

TCP 조작 첫 시험 (질문 11~17, 같은 준비와 사람 둘):
- 키보드에서 `m` 으로 TCP 조작으로 바꾼다. `w/s` 앞/뒤(공구가 향한 쪽), `a/d` 왼쪽/오른쪽, `r/f` 위/아래,
  `t/g` 공구를 위/아래로 기울임. 속도는 1~3 (0.5~1.5 cm/s).
- 먼저 관절 조작으로 팔을 접은 자세에서 조금 펴 둔다. 접은 자세는 특이점에 가까워 앞/뒤가 느리다.
- 방향마다 짧게 눌러 보고 끝단이 그 방향으로만 가는지, 기울기가 그대로인지 본다.
- 11/10 첫 TCP 시험 결과 (`129025b`, 속도 2): 앞뒤·좌우·기울기 모두 누른 방향으로만 갔다. 측정 위치로 본 끝단 이동은
  뒤 43 mm, 오른쪽 41 mm 일 때 다른 축 3.4 mm 이하, 기울기 유지 0.5° 이하. 기울기를 17° 바꾸는 동안 TCP 는 1.1 mm 움직였다.
  `limited` 는 한 번도 걸리지 않았다. Pi 5 에서 TCP 한 주기 계산 약 2 ms.
- 작업 공간 하한(`tcp_min_z` 0.02 m, `tcp_min_radius` 0.10 m)은 가정값이다 (차체에 단 뒤의 값은 질문 24). 소켓 끝을 천천히 작업대 쪽, 팔 기둥 쪽으로
  보내 보고 닿기 전에 멈추는 값을 재서 `config/teleop.yaml` 에 넣는다. 팔꿈치·카메라는 이 제한이 보지 않으니
  지켜보는 사람이 본다.

터치 이동 실물 시험 (질문 18~24, 관제 웹 원격 조작 화면 -117). 사람 둘(조작자, 팔 옆에서 지켜보며 모터 배터리를 바로 뺄 수
있는 사람)이 하고, 준비 1~3 과 5(장치 이름)는 위 '첫 작업대 시험'과 같다. 팔은 작업대 위에 두고 `mount` 인자는 주지 않는다(기본 `bench`.
`mount:=vehicle` 은 차체에 단 뒤에만, 질문 24).

준비 (PC):
1. 배포: `robot/rpi/deploy.sh mm-01 <커밋>`. Pi 에서 빌드하고 `~/mm/current` 만 바꾼다(띄우거나 다시 시작하지 않는다).
   Pi 에서 `readlink ~/mm/current` 로 확인한다.
2. 화면: `cd frontend && npm ci` (처음 한 번).
3. Pi 주소: 같은 망이면 Wi-Fi 주소(`robot/rpi/README.md` 첫 표). 밖에서는 Tailscale 주소를 쓰는데, 중계로 붙으면(11/11 이 PC 에서
   약 75 ms) 명령이 늦어 '명령 끊김으로 멈춤'이 뜨기 쉽다. 팔을 움직이는 2단계는 같은 망에서 한다.
4. 표시점(볼트 머리 대신) 자리: 공구를 수직으로 세워 점 바로 위 3 cm 로 가므로(질문 25) 점은 팔 받침 높이 근처(많아야 약 4 cm 위),
   회전축에서 약 8~24 cm 안에 둔다. 그보다 높거나 멀면 '고른 점'에 못 감(팔이 닿지 않음 등)이 나온다.

1단계, 읽기만 (질문 22-1, 토크를 켜지 않는다):

```bash
# Pi
source ~/mm/current/robot/rpi/mm_env.sh
ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real_readonly camera:=true touch:=true
# PC
cd frontend && VITE_TELEOP_SOURCE=rosbridge npm run dev
```

- Pi 로그에 `작업 공간: 높이 하한 0.02 m, 축 거리 하한 0.1 m, 금지 상자 0개` 가 나와야 한다(teleop_node, touch_target 둘 다).
  금지 상자가 있으면 차체용 설정이다.
- 브라우저 `http://localhost:5173/#/robots/mm-01/teleop` (로봇 상세 → "원격 조작") → rosbridge `ws://<Pi 주소>:9090`,
  영상 `http://<Pi 주소>:8080` → "연결". 손목 영상이 나오고 오른쪽 '관절 측정값'이 실제 자세와 맞는지 본다.
- 세션 없이 영상을 누르면 '고른 점'에 팔 받침 기준 점, 카메라 거리, 갈 수 있는지가 나온다(팔은 움직이지 않는다).
  화면 없이 `ros2 service call /teleop/locate mm_interfaces/srv/TeleopLocate "{u: 320, v: 240}"` 로도 된다.
  - 작업대 면의 여러 곳(가운데와 네 귀퉁이 쪽)을 눌러 점 z 가 모두 약 −2 mm 로 고른지 본다. 한쪽으로 기울면 카메라 자세(URDF)
    오차다. 팔을 손으로 두세 자세로 옮겨 같은 표시점을 눌러 점이 같은지도 본다.
  - 카메라 거리가 자로 잰 카메라 앞면 ~ 면 거리와 맞는지 본다 (깊이 단위 확인).
  - D405 의 색·깊이 원점은 앞면 가운데가 아니라 왼쪽 이미저(기선 18 mm 의 한쪽 끝)일 수 있다. URDF 의
    `wrist_camera_optical_frame` 은 앞면 가운데라, 점이 영상 가로 방향으로 약 9 mm 어긋나 나오면 이것부터 본다.
  - 영상의 노란 십자(공구 축이 표면과 만나는 곳, `/teleop/aim`)가 공구 끝 바로 앞(몇 mm)에 붙어 있으면 공구 자신이 비친 것이다.
    `aim_min_distance` 를 키운다.
  - Pi 에서 `top` 으로 CPU 를 본다. 11/17 깊이 1280×720 일 때 `realsense2_camera_node` 41 %, `touch_target` 40 %
    (코어 하나 기준). 848×480(질문 21 바뀜)에서는 realsense 쪽이 줄어야 한다.
  - 작업대 면의 먼 곳(카메라에서 40~50 cm)을 몇 번 눌러 `NOT_FLAT`(깊이가 고르지 않음)이 자주 나오는지 본다.
    자주 나오면 Pi 의 install 쪽 `~/mm/current/robot/install/robot_moveit_config/share/robot_moveit_config/launch/teleop_real.launch.py`
    에서 `depth_module.depth_profile` 을 `1280,720,30` 으로 바꿔 다시 띄워 비교하고 담당자에게 알린다 (src 쪽은 빌드 때만 복사된다).

2단계, 실물 이동 (질문 22-2):

```bash
# Pi: 1단계 launch 를 Ctrl-C 로 끄고
ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real camera:=true touch:=true
```

- launch 만으로는 토크가 켜지지 않는다. "세션 시작" 때 켜지고(질문 27), 그때 범위 밖에 있던 관절은 드라이버가 0.2 rad/s 로 범위 안으로 끌어온다 (위 '순서' 3) 과 같음).
- 화면에서 "끊기" → "연결" → "세션 시작". '로봇'이 '움직일 수 있음'이면 된다. 속도 비율은 0.1~0.3 으로 시작한다.
- 접은 자세는 특이점에 가까우니 먼저 관절 조그(`Q/A W/S E/D R/F` 또는 화면 버튼)로 조금 펴 둔다.
- 작업대에 표시한 점을 영상에서 누른다 → '갈 수 있음' → 스페이스바(또는 "이동" 버튼)를 누르고 있는다. 팔은 직선으로 가면서
  공구를 아래로 숙인다(질문 26) → '도착'이 뜨면 뗀다. 공구가 수직으로 점 3 cm 위에 서고, 공구 축 십자가 표시점 위에 와야 한다.
- `M` 으로 TCP 조작으로 바꾸고 `W`(앞 = 공구가 향한 아래쪽, 볼트 축을 따라)로 천천히 내려가 소켓 중심과 표시점의 어긋남을 잰다.
  5 mm 를 넘으면 손-눈 보정을 따로 한다. 수직은 도착 때의 기울기(−90°)를 TCP 조작이 이어서 지킨다.
- 끝: "세션 끝" → Pi 에서 Ctrl-C.

멈춤과 화면 표시:
- 키·버튼을 떼면 선다. 창이 포커스를 잃거나, 탭이 가려지거나, 연결이 끊겨도 명령이 끊겨 0.25 s 안에 선다.
  지켜보는 사람이 멈추라고 하면 손을 떼고 "세션 끝". 위급하면 배터리를 뺀다.
- '명령 끊김으로 멈춤': 명령이 0.25 s 넘게 안 왔다(망 지연을 본다). '손을 뗐다가 다시 누르세요': 0 명령을 기다린다(재무장).
  '제한': 범위 끝·앞섬·작업 공간 한계에 걸린 관절이나 한계 이름. 못 가는 점의 사유는 '고른 점'에 나온다.
- TCP 조작의 앞뒤·위아래는 공구 기준이다 (질문 11). 공구를 아래로 숙이면 '앞'(`W`)이 아래쪽이고 '아래'(`F`)는 팔 쪽 수평에 가깝다.

11/11 PC 스모크 시험 (실물 없음, `touch_target` + `teleop_node` + robot_state_publisher, 실물 URDF, 가짜 팔과 카메라 앞
0.20 m 가짜 평면): 영상 가운데 locate 가 TF 로 계산한 점과 0.1 mm 안으로 같았고 갈 수 있음. 영상 밖은 `OUT_OF_IMAGE`.
`SPACE_POINT` 를 누르고 있자 1.33 s 만에 `reached`, `limited` 없음, 공구 축이 점에서 0.22 mm, 점이 TCP 앞 30.5 mm,
기울기 −0.2000 → −0.2028 rad. 손을 떼자 `reached` 가 풀렸다. `/teleop/aim` 은 TCP 앞 75 mm 에서 면과 만남.

## 첫 세션에 팔 켜기 실물 시험 (질문 27, -207) ⚠️ 이 시험을 통과하기 전에는 머지하지 않는다

실물을 움직이는 일이라 사람이 한다. 사람 둘(조작자, 팔 옆에서 지켜보며 모터 배터리를 바로 뺄 수 있는 사람).
준비는 위 '첫 작업대 시험' 1~5 와 같다. 팔은 접은 자세(elbow 가 범위 밖 1.70 rad)로 두고 시작해 끌어오기도 같이 본다.

```bash
# Pi 창 1
source ~/mm/current/robot/rpi/mm_env.sh
ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real
# Pi 창 2
source ~/mm/current/robot/rpi/mm_env.sh
ros2 control list_hardware_components     # So101Arm: inactive, So101ArmPlaceholders: active
ros2 control list_controllers             # joint_state_broadcaster active, arm_controller·wrench_controller inactive
ros2 topic hz /joint_states               # 약 50 Hz
```

1. launch 뒤: 팔을 손으로 살짝 밀어 힘이 없는지(토크 꺼짐) 보고, 손으로 움직인 만큼 `/joint_states` 가 바뀌는지 본다.
   teleop_node 로그에 `팔 So101Arm 은 토크 없이 떠 있고 첫 세션 시작 때 켠다` 가 나와야 한다.
2. 창 2 에서 `ros2 run mm_teleop teleop_keyboard.py` (세션 시작). teleop_node 로그 `⚠️ 팔 토크를 켬` → `팔을 켬` → `start ...: 받음`.
   - 팔이 그 자세에서 바로 힘을 받고 튀지 않아야 한다. 범위 밖이던 elbow 는 0.2 rad/s 로 범위 끝까지 천천히 들어온다.
   - 시작부터 응답까지 1~2 s 안이어야 한다 (`start` 로그 시각). 4 s 를 넘으면 `ARM_POWER_FAILED`.
   - 창 3 에서 `ros2 control list_controllers` → arm_controller·wrench_controller active, `list_hardware_components` → So101Arm active.
3. 키보드로 관절 1~4 를 조금 움직여 따라오는지 본다 (속도 1~3).
4. 키보드 `x`(세션 끝): 팔은 마지막 자세에서 계속 힘을 받고 있어야 한다 (떨어지면 바로 배터리를 뺀다).
5. 키보드를 다시 띄워 두 번째 세션: 로그에 `⚠️ 팔 토크를 켬` 이 **다시 나오지 않고** 바로 `받음`. 팔도 움찔하지 않는다.
6. 창 1 Ctrl-C: 지금처럼 `Disabling torque; the arm will go limp` 가 나오고 팔이 힘을 잃는다 (팔을 받쳐 둔다).
7. 실패 경로: 모터 배터리를 뺀 채 launch 한다. 드라이버가 서보를 못 찾아 부품 설정에 실패한다
   (`shutdown_on_initial_state_failure: false` 라 controller_manager 는 남고 So101Arm 은 unconfigured).
   세션 시작이 `ARM_POWER_FAILED`(화면 '팔을 켜지 못함')로 거부되고 로그에 까닭이 나와야 한다.
   관제 웹 원격 조작 화면에서도 같은 문구가 '시작 거부' 로 보이는지 본다. 배터리를 꽂은 뒤는 아래 '다시 붙이기' 4.
8. `hardware:=real_readonly` 는 바뀌지 않았다: 세션 시작이 토크 없이 받아들여지고 아무것도 켜지 않는다.

## 오류 난 팔 다시 붙이기 실물 시험 (질문 28, -207) ⚠️ 이 시험을 통과하기 전에는 머지하지 않는다

사람 둘(위와 같음). 로봇 서비스(`mm-robot`)나 위 창 1 launch 가 떠 있을 때. 창 2 에서 `journalctl --user -u mm-robot -f`
(손으로 띄웠으면 창 1)로 teleop 로그를 보고, 창 3 에서 `ros2 control list_hardware_components`·`ros2 topic hz /joint_states` 를 본다.
서보 어댑터 USB 를 뽑는 것으로 허브 끊김을 흉내 낸다 (서보 전원은 배터리라 그대로다).

1. 세션 없이: 어댑터 USB 를 3 s 뽑았다 꽂는다.
   - 뽑는 동안 `팔 관절 측정값이 끊김, 다시 붙이지 못함: 다시 설정하지 못함` (10 s 에 한 번).
   - 꽂은 뒤 2~4 s 안에 `⚠️ 팔 So101Arm 이 오류로 빠져 있어 다시 설정함` → `관절 값을 다시 받게 함`.
     So101Arm `inactive`, `/joint_states` 약 50 Hz 에 팔 관절 5개.
   - 로그에 `Updating servo settings: torque is disabled` 가 나오면 팔이 처질 수 있다 (나오면 안 된다. 나오면 적는다).
2. 세션 중: 세션을 시작해 팔을 조금 든 자세로 두고 어댑터 USB 를 3 s 뽑았다 꽂는다.
   - 팔은 그 자세에서 힘을 유지한다 (드라이버가 오류 때 토크를 끄지 않는다). 처지면 바로 배터리를 뺀다.
   - 로그 `⚠️ 팔 So101Arm 이 켜져 있지 않아 세션을 끝냄` → 1 과 같이 다시 붙음. 키보드·화면에 세션이 끝난 것이 보인다.
   - 다시 세션 시작: `⚠️ 팔 토크를 켬` → `받음`. 팔이 튀지 않는다. 관절 조그가 된다.
3. 한 번 더 2 를 해서 되풀이해도 같은지 본다 (세 번째 세션까지).
4. 서보 전원이 늦은 경우: 모터 배터리를 뺀 채 서비스를 다시 띄운다(`systemctl --user restart mm-robot`).
   `ros2 node list` 에 `/controller_manager` 가 있고 So101Arm `unconfigured`, 세션 시작은 `ARM_POWER_FAILED`.
   배터리를 꽂으면 2~4 s 안에 1 과 같이 붙는다. 세션 시작이 켜진다 (서비스를 다시 띄우지 않는다).
5. `auto_rejoin:=false` 는 시험하지 않아도 된다 (전과 같다: 서비스를 다시 띄운다).

## 테스트

`pytest -q robot/src/mm_teleop/test` (ROS 없이). `make check` 의 robot 단계에 들어 있다.
