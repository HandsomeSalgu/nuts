# robot_isaac

모바일 매니퓰레이터를 Isaac Sim 6.2에 올리고 MoveIt으로 움직이는 장면 스크립트와 실행 파일. **시뮬 전용**이라 실기(Pi)에는 설치하지 않는다.
로봇 모델·메쉬는 [robot_description](../robot_description/README.md), MoveIt 설정은 [robot_moveit_config](../robot_moveit_config/README.md)를 그대로 쓴다.

| 파일 | 내용 |
| --- | --- |
| `isaac/isaac_moveit.py` | Isaac Sim 컨테이너 안에서 실행: URDF 가져오기, 공장 월드, PhysX, ros2_control 그래프(ControllerManager가 Isaac 안에서 돈다), 화면 스트리밍 |
| `isaac/wheel_odom.py` | 바퀴 관절 각도를 적분해 `/odom/wheel` (실기 `base_bridge`의 오도메트리 대신). 임시로 `/odom`·TF `odom → base_footprint`도 냄 |
| `isaac/scan_crop.py` | Isaac의 한 바퀴 스캔(`/isaac/scan_full`)에서 정면 ±60°만 잘라 `/scan` (실기 `d2_driver` 대신) |
| `isaac/world_markers.py` | 같은 SDF를 `/world_markers`(MarkerArray)로 내보낸다. Foxglove·웹 관제에서 공장 배치 표시 (launch 기본 켜짐) |
| `isaac/sdf_world.py` | Gazebo 월드 SDF를 USD 장면으로 옮긴다. 단독 실행하면 `.usda` 파일로 저장 |
| `isaac/sim_mission.py` | MQTT 지시를 받아 팔로 실행하고 `state`·`event`를 돌려준다 (이번 주 MVP, 아래 [MQTT 지시 실행](#mqtt-지시-실행-이번-주-mvp)). 지시 처리(`mission_core.py`)·MQTT 연결(`mission_link.py`)은 실물 `mqtt_bridge`와 공용이라 `mm_connectivity`에 있다 |
| `isaac/auto_demo.py` | 자동 시연 플래너: 사람 조종 없이 체결 시연을 반복 녹화 (아래 [자동 시연](#자동-시연-플래너)) |
| `isaac/demo_core.py` | 궤적 30 Hz 재표본, 무작위화 표본, 체결 회전, 차체 되돌리기 속도 (ROS 없음, `test/test_demo_core.py`) |
| `config/sim_mission.yaml` | 브로커 주소, 설비·볼트 → 월드 모델, 팔 접근 거리, 판정 시험용 `loose_bolts` |
| `launch/moveit_isaac.launch.py` | VM에서 실행: robot_state_publisher + 제어기 spawner + move_group (`ros2_control_node` 없음) + wheel_odom + scan_crop + world_markers. 선택: `rosbridge:=true`(9090), `foxglove:=true`(8765) |
| `launch/slam_isaac.launch.py` | slam_toolbox 지도 작성 (`config/slam_isaac.yaml`) |
| `launch/nav_isaac.launch.py` | 저장한 지도(`maps/factory.yaml`)로 Nav2 + AMCL (`config/nav2_isaac.yaml`) |
| `scripts/isaac_up.sh` | URDF·메쉬·제어기 YAML을 `~/isaac_robot`에 모으고 Isaac 컨테이너를 (재)생성 (`--restart unless-stopped`) |
| `scripts/moveit_up.sh` | Isaac의 `/clock`을 기다렸다가 tmux 세션 `isaac` 창 0에서 MoveIt 실행 |
| `scripts/install_autostart.sh` | 부팅 시 `moveit_up.sh` 자동 실행 (systemd `isaac-moveit`) |

```
plan_check.py / reach_demo.py → move_group (VM) → FollowJointTrajectory
  → Isaac 안의 ControllerManager (arm_controller, gripper_controller) → PhysX 팔 → /joint_states
```

## 공장 월드

월드 원본은 Gazebo와 같은 `robot_description/worlds/factory.sdf` 하나다. Isaac 장면을 만들 때마다 `sdf_world.py`가 SDF의 상자·원통·구를 USD로 옮기므로, SDF만 고치면 Gazebo 백업과 Isaac의 배치가 같이 바뀐다 (USD는 저장소에 두지 않는다).

- 정적 모델의 collision은 정적 충돌체, 정적이 아닌 모델(도구)은 SDF의 질량·관성을 가진 강체가 된다. visual은 SDF의 diffuse 색으로 그리고, collision은 화면에 그리지 않는다.
- 바닥(`plane`), 조명, 플러그인, 물리 설정은 옮기지 않는다. 바닥과 조명은 장면 스크립트가 따로 만들고, 물리 간격은 Isaac 장면 값(1/60 s)을 쓴다 (Gazebo는 2 ms).
- mesh 형상이나 `relative_to`가 붙은 pose처럼 옮기지 못하는 내용이 있으면 조용히 틀리지 않도록 오류로 멈춘다.
- **겉모양 USD:** 링크에 `<a201:usd uri="..."/>`(SDF 사용자 정의 요소, `<sdf xmlns:a201=...>`)가 있으면 그 USD를 링크 아래 `usd_visual`로 참조하고, 그 링크의 visual은 Isaac에 만들지 않는다. 같은 모델의 다른 링크와 collision·위치는 그대로 SDF에서 온다. 모델에 두면 오류로 멈춘다. Gazebo·RViz(`world_markers`)·MoveIt 도달성 검사는 이 요소를 무시하고 프리미티브를 쓴다.
- **체결 지점:** 설비(`station_N`)의 `*_target_link` 충돌 형상 중심이 체결 지점이고, 그 링크의 +x가 공구 접근 방향이다. 링크에 회전이 없으면 설비 +x다. `station_2`는 링크를 돌려 위에서 아래로 들어간다.
- 로봇은 Gazebo와 같이 월드 원점에 둔다. 다른 월드는 `isaac_moveit.py --world <--root 기준 경로>`, 월드 없이 로봇만 띄우려면 `--world ""`.

변환 결과만 따로 보려면 컨테이너 안에서 `./python.sh /tmp/robot/sdf_world.py <입력.sdf> <출력.usda>`.

## 실행 환경

GCP VM `g2-standard-8` (NVIDIA L4 24GB, RT 코어 있음), Ubuntu 24.04, 드라이버 `nvidia-driver-595`, Docker + NVIDIA Container Toolkit, ROS 2 Jazzy + MoveIt.
Isaac Sim은 RT 코어가 있는 GPU가 필요해서 H200 서버에서는 돌지 않는다 ([SIMULATOR.md](../../../Docs/SIMULATOR.md)).

| 항목 | 값 |
| --- | --- |
| Isaac Sim | 컨테이너 `nvcr.io/nvidia/isaac-sim:6.2.0` (추가 ROS 라이브러리 없음, `isaacsim.ros2.control` 내장) |
| 화면 | Isaac Sim WebRTC Streaming Client 2.0 → VM 외부 IP. 방화벽: TCP 49100, UDP 47998 (내 IP만) |
| ROS 통신 | 컨테이너 `--network=host`, 양쪽 `FASTDDS_BUILTIN_TRANSPORTS=UDPv4` |

## 처음 설정

```bash
sudo apt install ros-jazzy-moveit ros-jazzy-ros2-controllers ros-jazzy-controller-manager \
  ros-jazzy-ros2controlcli ros-jazzy-pick-ik ros-jazzy-xacro ros-jazzy-rosbridge-suite   ros-jazzy-foxglove-bridge build-essential tmux
sudo docker pull nvcr.io/nvidia/isaac-sim:6.2.0

cd ~/ws && colcon build --base-paths src/nuts/robot/src \
  --packages-select robot_description robot_moveit_config mm_interfaces mm_connectivity robot_isaac
S=~/ws/install/robot_isaac/share/robot_isaac/scripts
$S/isaac_up.sh            # Isaac 컨테이너 (재부팅 시 자동 재시작)
$S/moveit_up.sh rosbridge:=true foxglove:=true           # MoveIt + 원격 확인 (tmux attach -r -t isaac 로 보기)
$S/install_autostart.sh rosbridge:=true foxglove:=true   # 다음 부팅부터 같은 인자로 자동 실행
```

작업 공간이 `~/ws`가 아니면 `ROS_WS=<경로>`로 실행한다.

## 확인

```bash
export FASTDDS_BUILTIN_TRANSPORTS=UDPv4
ros2 control list_controllers                     # 3개 active
ros2 run robot_moveit_config plan_check.py plan   # 10/29: 9/9 성공
```

## 원격 확인

`rosbridge:=true foxglove:=true`로 띄우면 VM 밖에서 ROS 상태를 보고 토픽을 주고받을 수 있다. 두 포트 모두 TCP라서 UDP가 막힌 망에서도 Tailscale(또는 SSH 터널)로 닿는다. GCP 방화벽은 열지 않는다.

| 경로 | 주소 | 용도 |
| --- | --- | --- |
| Foxglove | `ws://<VM Tailscale IP>:8765` | Lichtblick/Foxglove에서 `/joint_states`, TF, 로봇 모델, 공장 월드(`/world_markers`) 확인 |
| rosbridge | `ws://<VM Tailscale IP>:9090` | roslibpy·roslibjs 등 외부 클라이언트의 토픽·서비스 (rosapi 포함) |

- 공장 월드는 `world_markers.py`가 Isaac 장면과 같은 SDF·파서로 만든 마커(약 6 KB, 한 번만 보내고 남겨 둠)다. 프레임은 `odom`(로봇이 월드 원점에서 출발하므로 월드와 같음). SLAM이 들어오면 `map`으로 바꾼다. 도구는 처음 위치로만 그린다.
- foxglove_bridge 3.x는 WebSocket 하위 프로토콜 `foxglove.sdk.v1`만 받는다. 예전 `foxglove.websocket.v1`만 쓰는 클라이언트는 연결 직후 끊긴다 (Lichtblick은 둘 다 지원).
- 10/30 확인 (학교망 → Tailscale 중계 hkg, 약 100 ms): rosbridge로 `/rosapi/topics`·`/joint_states` 수신, Foxglove로 `/joint_states` 약 32 Hz 수신, `/world_markers` 25개 수신.

## 차체 주행

실기 설계(`Docs/hardware_docs/docs/software-architecture.md` 4-4, 6장, 8장)의 경계를 그대로 두고, 아래층만 Isaac으로 바꾼다.

```
실기: /cmd_vel → base_bridge(좌·우 목표 속도) → base_fw(속도 PI) → 바퀴 → 엔코더 → base_bridge → /odom/wheel → EKF → /odom
시뮬: /cmd_vel → Isaac 그래프(DifferentialController → 바퀴 속도 구동) → 바퀴 각도 → wheel_odom.py → /odom/wheel (+ 임시 /odom·TF)
```

- `/odom/wheel`은 Isaac의 실제 차체 위치가 아니라 바퀴 각도를 실기와 같은 차동 구동 공식으로 적분한 값이다. 바퀴가 미끄러지면 실기처럼 오차로 남는다. Isaac은 연속 관절 각도를 2π마다 되감아 내므로 스텝마다 넘침을 푼다 (실기 엔코더 카운터 넘침 풀기와 같은 일).
- `/sim/ground_truth`(nav_msgs/Odometry)는 Isaac의 실제 차체 위치다. 오도메트리 오차를 재는 데만 쓰고 실기에는 없다.
- 바퀴는 ros2_control이 맡지 않는다. Isaac의 `IsaacSimSystem`은 구동이 있는 관절을 모두 명령 관절로 잡는데, Isaac에는 `forward_command_controller`·`diff_drive_controller`가 없어 바퀴를 ros2_control로 돌릴 수 없다. 그래서 하드웨어를 만들 때 바퀴를 상태만 보고하는 관절로 바꿔 끼운다 (`keep_wheels_out_of_ros2_control`, ⚠️ 확장 내부 함수 `urdf_synth._detect_command_kind`를 바꾸므로 Isaac 버전을 올리면 확인).
- USD 회전 구동 이득은 **도(deg) 단위**다. 바퀴 감쇠는 N·m·s/rad로 적고 넣을 때 바꾼다 (가져오기 도구도 강성 1000 → 17.45로 넣는다).

10/30 확인 (`/cmd_vel` 직접 발행, 실제 위치와 비교):

| 시험 | 결과 |
| --- | --- |
| 직진 0.8 m (실제 824.6 mm) | `/odom/wheel` 위치 오차 0.1 mm, 방향 오차 0.00° (Gazebo 기록 1.7 mm) |
| 제자리 회전 0.5 rad/s | 위치 오차 1.5 mm, 방향 오차 1.38° (캐스터 마찰로 바퀴가 미끄러짐) |
| 주행 직후 정지 10 s | 실제 이동 0.0 mm |
| 팔 회귀 `plan_check.py plan` | 9/9, 끝 오차 최대 3.2 mrad |

**정지 중 밀림 (해결):** 캐스터 마찰을 0(Gazebo와 같음)으로 두면 명령이 없어도 차체가 0.2~0.3 mm/s로 밀렸다. 바퀴 감쇠·최대 토크, 가감속 제한, 바퀴 명령 노드, ros2_control, 월드, MoveIt을 하나씩 빼도 그대로였고, 물리 주기·솔버 반복을 올려도 줄기만 했다 (120 Hz·32/4 1.9 mm/11 s, 240 Hz·64/8 0.5 mm). 캐스터 마찰 0.01에서 0이 되어 그 값을 쓴다 (0.02·0.05도 0이지만 회전 오도메트리 오차가 1.75°·2.85°로 커짐).

### 나중에 확인할 것 (임시값)

| 항목 | 지금 값 | 어디 | 누구·무엇으로 |
| --- | --- | --- | --- |
| 바퀴 반지름·간격 | 0.03375 m, 0.247 m | `isaac_moveit.py`, `wheel_odom.py` 파라미터 | `robot_description/urdf/base.xacro`의 실물 CAD 값. 조립 후 실측으로 확인 (차체 담당) |
| 속도·가속 한계 | 0.3 m/s, 1.0 rad/s, 0.5 m/s², 2.0 rad/s² | `isaac_moveit.py` `BASE_MAX_*` | 실기 `mm_bringup/config/robot.yaml`이 생기면 그 값 (차체 담당) |
| 바퀴 속도 추종 | 감쇠 100 N·m·s/rad, 최대 2 N·m | `WHEEL_DAMPING`, `WHEEL_MAX_TORQUE` | 바퀴 모터 사양·base_fw PI 이득 (차체 담당) |
| 명령 타임아웃 정지 | **없음** (마지막 명령 유지, Gazebo와 같음) | — | 실기는 base_fw 타임아웃. 통신 단절 정지 로직이라 사람이 값과 동작을 정해 넣는다 (CLAUDE.md) |
| `/odom` 출처 | `wheel_odom.py`가 임시로 `/odom`·TF 발행 | `publish_odom_alias` | 실기처럼 EKF(바퀴 + IMU)가 내야 한다. IMU(`/imu/data`) 시뮬과 EKF 설정이 들어오면 끈다 |
| 오도메트리 주기 | 약 50 Hz (물리 1/60 s, 실시간 약 0.8배) | `PHYSICS_DT` | 실기 `/odom/wheel` 100 Hz. Nav2·EKF 튜닝에 영향이 있으면 물리 주기를 올린다 |
| 질량·마찰 | 차체 3 kg 등 URDF 가정값, 바퀴 마찰 기본값, 캐스터 0.01 | URDF, `CASTER_FRICTION` | 실측 질량, 실제 캐스터(볼 캐스터) 구름 저항 |
| Gazebo 토픽 | Gazebo는 아직 `/odom`만 냄 (30 Hz) | `robot_gazebo/urdf/base.gazebo.xacro` | Isaac처럼 `/odom/wheel`로 맞출지 팀이 정한다 |
| `reach_demo.py` | `world → base_footprint` TF를 직접 내서 주행 TF(`odom → base_footprint`)와 부딪친다 | `robot_moveit_config/scripts/reach_demo.py` | 실제 주행(`/cmd_vel`)을 쓰도록 고친다 |
| 확장 내부 함수 교체 | `urdf_synth._detect_command_kind` | `keep_wheels_out_of_ros2_control` | Isaac Sim 버전을 올릴 때 동작 확인 |

## LiDAR `/scan`

CygLiDAR D1 2D 모드를 Gazebo(`robot_gazebo/urdf/sensors.gazebo.xacro`)와 같은 사양으로 흉내 낸다: 수평 120°(±60°), 0.75° 간격 161점, 0.2~8 m, 15 Hz, 프레임 `lidar_link`.

```
Isaac RTX LiDAR (차체 링크 아래 URDF의 lidar_link 위치, 채널 1개 회전형, 한 바퀴 480점)
  → /isaac/scan_full (360°) → scan_crop.py (정면 ±60°, 음수 → inf) → /scan
```

- LiDAR는 NVIDIA 예제 `Example_Rotary_2D` 자산을 불러와 속성을 덮어쓴다. 새 OmniLidar prim에는 Core 속성이 없어 바로 쓸 수 없었다.
- 점 간격은 `patternFiringRateHz`(= 360° × 15 Hz / 0.75° = 7200)로 정해진다. `reportRateBaseHz`만 바꾸면 LaserScan 간격이 그대로다.
- **시야는 센서가 아니라 `scan_crop.py`에서 자른다.** 유효 방위각을 360°보다 좁히면(0°~120°, 300°~60°, 오프셋 0·300°) Isaac 6.2 LaserScan이 한 번도 나오지 않았다.
- 센서 틱을 15 Hz로 두면 스캔이 세 번에 한 번 빠져 10 Hz가 됐다. 30 Hz에서 15.00 Hz다.
- LiDAR 뒤쪽(±180° 부근)은 차체·팔이 최소 거리보다 가까워 음수로 나온다. 잘라 내는 범위 밖이다.

10/30 확인 (로봇 원점, 정면 +x):

| 항목 | 결과 |
| --- | --- |
| `/scan` | 161점, −60°~+60°, 0.75°, 0.2~8 m, 시뮬 시간 15.00 Hz (벽시계 약 9.8 Hz, 아래 참고) |
| 정면 0° | 1.160 m (station_2 볼트 앞면까지 SDF 기하 계산값 1.160 m), 60회 표준편차 4.5 mm |
| ±30° | 2.62~2.65 m (동쪽 벽 계산값 2.633 m) |
| ±45° | 2.78~2.80 m (북·남 벽 계산값 2.793 m) |
| ±60° | 2.28~2.29 m (북·남 벽 계산값 2.280 m) |
| 회귀 | 주행 0.8 m odom 오차 0.1 mm, `plan_check` 9/9 (끝 오차 최대 2.5 mrad) |

Gazebo의 실제 `/scan` 값은 이번에 다시 띄워 재지 않았다. 같은 SDF 기하에서 계산한 거리와 비교했다.

### 나중에 확인할 것 (LiDAR)

| 항목 | 지금 | 누구·무엇으로 |
| --- | --- | --- |
| 장착 위치 | `lidar_link` (0.1425, 0, 0.1535) m, 차체 CAD 값 | 조립 후 실측으로 확인. URDF만 바꾸면 Isaac도 따라간다 (`fixed_frame_offset`) |
| 센서 모델 | 시뮬은 D1 값 (`LIDAR_RANGE_M` 0.2~8 m) | 실물은 D2로 확정 (11/16, 0.1~10 m). 시야는 같다. 거리 범위를 D2 값으로 바꿀지는 SLAM·Nav2 조정(-131)과 같이 정한다 |
| 거리 잡음 | `rangeAccuracyM` 0.01 → 측정 표준편차 4.5 mm (Gazebo는 표준편차 10 mm 가정) | 실기 D1 측정 후 맞춘다. RTX 속성이 표준편차와 같은 뜻이 아니다 |
| 모서리 빈 점 | ±31~35°에서 설비 모서리를 스치는 광선이 스캔 60개 중 39개에서 최대 4점 inf | Gazebo에는 없다. SLAM·Nav2에서 문제가 되는지 131에서 본다 |
| 실시간 배율 | LiDAR를 넣고 약 0.8배 → 0.62배 (`/clock` 37 Hz, 물리 1/60 s) | 벽시계 기준 도구(`ros2 topic hz`)는 약 9.8 Hz로 보인다. 모든 노드는 시뮬 시간을 쓴다 |
| 시야 자르기 | `scan_crop.py` 우회 | Isaac Sim 버전을 올리면 센서 유효 방위각으로 직접 자를 수 있는지 다시 본다 |

## SLAM·Nav2 사전 튜닝

설계 문서의 프레임(`map → odom → base_footprint`)과 토픽(`/scan`, `/odom`, `/cmd_vel`)을 그대로 쓴다. 결과는 실기 전 참고용이다 (차체·속도 값이 임시값).

```bash
# 지도 작성: MoveIt 이 떠 있는 상태에서
ros2 launch robot_isaac slam_isaac.launch.py
# /cmd_vel 로 작업 구역을 돌린 뒤 저장
ros2 run nav2_map_server map_saver_cli -f <robot_isaac>/maps/factory --ros-args -p use_sim_time:=true
# 주행: Isaac 을 다시 띄워 로봇이 원점에 있을 때
ros2 launch robot_isaac nav_isaac.launch.py
```

- 설정은 Jazzy 기본값(`nav2_bringup` 1.3.13 `nav2_params.yaml`, `slam_toolbox` 2.8.5 `mapper_params_online_async.yaml`)에서 바꾼 곳만 파일 머리에 적었다: 차체 사각형 footprint, 2D obstacle layer, LiDAR 0.2~8 m, 속도 0.3 m/s·1.0 rad/s, 정차 허용 오차 5 cm·5°, AMCL 초기 위치 원점. `collision_monitor`는 정지 동작이라 기본값 그대로 둔다.
- `maps/factory.{pgm,yaml}`: 10/30 원점에서 출발해 (0.6, 1.55) → (2.1, 1.55) → (2.1, −1.55) → (0.6, −1.55) → 원점을 돌며(지점마다 제자리 한 바퀴) 만든 지도. 83 × 82칸, 5 cm. 벽 네 면과 설비 세 대가 보이고 설비 뒷면 일부는 비어 있다.

10/30 Nav2 정차 시험 (지도 원점 = 월드 원점, 실제 위치 `/sim/ground_truth`와 목표 비교):

| 목표 (map) | 결과 | 시간 | 위치 오차 | 방향 오차 |
| --- | --- | --- | --- | --- |
| station_1 정차 구역 (1.025, 1.0, 0°) | 성공 | 103 s | 26 mm | 11.9° |
| station_2 (1.025, 0.0, 0°) | 성공 | 23 s | 76 mm | −4.0° |
| station_3 (1.025, −1.0, 0°) | 성공 | 22 s | 87 mm | −4.2° |
| 원점 | 성공 | 27 s | 25 mm | 6.8° |

- 한 바퀴 뒤 바퀴 오도메트리는 실제와 **27 cm** 어긋났고 AMCL 추정은 약 3 cm였다. 직진·회전 단독 시험(0.1 mm)과 달리 MPPI의 잦은 가감속·제자리 회전에서 바퀴가 미끄러지는 것으로 보인다. 정차 오차는 정차 허용 오차(5 cm·5°)에 AMCL 오차가 더해진 값이다.

### 나중에 확인할 것 (SLAM·Nav2)

| 항목 | 지금 | 다음 |
| --- | --- | --- |
| 바퀴 미끄럼 | Nav2 주행 한 바퀴에 오도메트리 27 cm 어긋남 | 바퀴 마찰(지금 기본값)·최대 토크·가속 한계를 실측값으로 맞춘 뒤 다시 잰다 |
| 정차 정확도 | 2.5~9 cm, 4~12° | 정차는 도킹(태그, `docking_server`)으로 마무리하는 설계라 Nav2 단독 목표는 아니다. AMCL 입자·빔 수, 정밀 goal checker 조정 여지 |
| EKF | 없음 (`/odom` = 바퀴 오도메트리 임시) | IMU 시뮬과 `robot_localization` 이 들어오면 실기와 같이 EKF 가 `/odom` 을 낸다 |
| 첫 목표 시간 | station_1 까지 103 s | AMCL 초기 수렴·경로 재계획으로 보인다. 원인 미확인 |
| collision_monitor | 기본값 | 실기 정지 거리·동작은 사람이 정한다 |

## MQTT 지시 실행 (이번 주 MVP)

서버(지금은 [mock_server](../../tools/mock_server/README.md))가 MQTT로 보낸 지시를 시뮬 로봇 `sim-01`이 받아 실행하고 결과를 돌려준다. 메시지는 [통신 규격](../../../Docs/spec/robot-server-protocol.md) v0.4 그대로다. 이번 주 범위는 **주행·툴체인 없이 팔로 하는 단순 수리**라서 로봇을 처음부터 설비 앞에 둔다.

```
mock_server ──order──▶ EMQX ──▶ sim_mission.py ──/move_end_effector──▶ ee_goal_server ─▶ MoveIt ─▶ Isaac 팔
            ◀─state·event──     ◀──────────────────────────────────────────────────────────────────┘
```

```bash
~/ws/src/nuts/robot/tools/mock_server/broker_up.sh          # EMQX (한 번)
ISAAC_SPAWN=0.925,0,0 ISAAC_PUBLIC_IP=$(tailscale ip -4) $S/isaac_up.sh   # 로봇을 station_2 앞 정차 위치에 (주행 없음)
$S/moveit_up.sh rosbridge:=true foxglove:=true mission:=true spawn:=0.925,0,0
python3 ~/ws/src/nuts/robot/tools/mock_server/run.py --broker localhost flow
```

**시연 모형 설비 (11/16).** `station_2`는 시연에 쓸 모형 설비(리드 스크류 직선 이송 장치, 623.6 × 200 × 155.6 mm, 바닥에 둠)다. 조립 모델(`설비.stl`·`설비.usdz`, 11/16)에서 본체 충돌 형상 상자·원기둥 22개를 뽑았고(체결 나사·진동 센서는 따로, 조립 모델 꼭짓점 99.1 %가 1 mm 안에 듦), Isaac 화면은 같은 조립 모델을 설비 좌표(m, z 위)로 돌린 `robot_description/meshes/visual/equipment/demo_equipment.usdz`가 그린다.

- 설비를 z 축으로 180° 돌려 놓아 **끝 지지대(설비 +x 쪽)가 로봇을 본다**. **체결 대상은 끝 지지대 꼭대기 누름판의 볼트 하나**(로봇에서 볼 때 왼쪽, 설비 좌표 x 290.8, y -14 mm)다. M4 냄비머리 십자 볼트로 가정했다(머리 지름 8 mm·높이 3.1 mm, 머리 윗면이 바닥에서 147.1 mm). 누름판 볼트 구멍(Ø4.5)은 지지대 옆 너트 홈(바닥에서 119.7~123.2 mm)의 M4 너트로 이어진다. 그래서 볼트는 25~30 mm여야 하고, 20 mm는 너트까지 닿지 않는다.
- 공구는 위에서 아래로 들어간다. 체결 대상 링크(`station_2_target_link`)의 +x를 접근 방향으로 보는 규칙(`sdf_world.station_targets`, `reach_check.load_stations`)에 맞춰 링크를 y 축으로 90° 돌렸다. 다른 설비는 링크에 회전이 없어 예전처럼 설비 +x로 들어간다.
- 볼트가 y 0, 정차 위치 0.925에서 0.21 m 앞(x 1.135)에 오게 설비를 놓았다(설비 pose x 1.4258, y -0.014, yaw π). 5축 팔이라 볼트가 멀면 비트를 수직으로 세우지 못한다. 그때 비트(110 mm)로 충돌 없이 기구학만 계산하면(`solve`, 5회), 볼트까지 0.20~0.22 m에서 닿기 지점(볼트 머리 중심 6 mm 위)은 2.2~2.9°, 접근 지점(2 cm 위)은 7.5~7.9°였다. 접근 지점을 5 cm 위에 두면 17°로 허용(10°)을 넘어서 `approach_standoff`·`view_standoff`를 0.05에서 0.02로 줄였다. 지금 비트(58 mm, 11/17)로 같은 계산을 하면 0.18~0.22 m에서 닿기·접근(2·3 cm) 지점 모두 0.0°, 5 cm 위는 5.0~5.3°다. 위치와 2 cm는 그대로 둔다.
- 끝 지지대 발판의 M5 구멍 4개(바닥판 밑 육각 홈)는 쓸 수 없다. 기둥·누름판에서 11~13 mm밖에 안 떨어져 있어, 도구 머리 굵은 부분(Ø41.6~44)이 2~9 mm 걸린다.
- 정차 구역(`station_2_stop_zone`, 0.4 m)은 중심을 0.904로 옮겨, 설비 앞 끝(x 1.114)보다 1 cm 앞에서 끝나게 했다.
- 진동 센서(`station_2_vibration_sensor_link`)는 `Docs/hardware_docs/docs/vibration-measurement.md`의 S_A 자리(모터 브래킷 세로판 바깥면, 윗줄 나사 사이)에 두었다. 설비를 돌려서 이제 로봇 반대쪽에 있다. 보정 마커는 끝 지지대 기둥 바깥면(로봇 쪽)에 둔 가정값이다.
- Isaac은 조립 모델 USD를 본체 링크(`station_2_link`)에만 쓴다. 조립 모델에 없는 볼트 머리·마커·센서는 프리미티브로 그린다.
- ⚠️ 저장된 주행 지도(`maps/factory`)는 예전 상자 설비로 만든 것이고, 그 뒤 설비 방향도 바뀌었다. 다만 설비 대부분이 LiDAR 평면(153.5 mm)보다 낮아 모터·지지대 윗부분만 스캔에 걸린다.

**공구: PH2 십자 비트 (11/17).** 툴체인저 끝 공구의 기본값은 실물에 끼운 십자 비트다(`robot_description` xacro 인자 `tool:=phillips_ph2`).
- 도구 머리 육각 구멍(깊이 15 mm)에 끝까지 들어가지 않고 중간쯤 끼워져, 머리 끝에서 58 mm 나온다(실측).
- 작업점(TCP)은 비트 끝이고, 혼 바깥면에서 132.1 mm다. 소켓(116.1 mm)보다 16 mm 멀다.
- 11/16에는 110 mm 비트(95 mm 나옴, TCP 169.1 mm, -199)였다. 아래 11/16 확인 결과는 그 비트로 한 것이다.
- `touch_standoff`는 0.006이다(풀린 볼트 조이기를 끈 `loose_turns:=0.0`일 때만 쓴다). 비트 끝이 볼트 머리 윗면에서 4.5 mm 위에 선다.
- 겉모양은 `phillips_bit_ph2.stl`(1/4" 육각 몸통·목·PH2 십자 끝 근사 모델, -203·-206, 구멍 안 7.5 mm는 가정)이다. 충돌 형상은 원기둥 그대로다.
- 소켓 모델은 `tool:=hex_socket_8mm`으로 남아 있다.

11/16 VM 2차 확인 (꼭대기 볼트·십자 비트, 대기 위치 0.425에서 시작):
- `plan_check.py plan` 9/9 (끝 오차 최대 12.2 mrad).
- `auto_demo.py episodes:=2 seed:=300 scene:=true`(기본값) 2/2 성공 (닿기 오차 0.2 mm, 0.2 mm).
- 한 번 더 돌려 관절 상태로 계산하니 닿는 순간 비트는 수직에서 2.5° 기울었다. 측면·손목 카메라로 비트가 볼트 위에 선 것을 봤다.
- 물리 뷰 오류 0건.
- `reach_check.py --station 2 --step 0.05 --yaw 0 --no-plan --no-realign`: 정차 구역 81곳 중 22곳에서 닿는다(접근 방향 오차 최대 8.1°). 닿는 곳은 정차 x 0.854~1.004 띠이고, 0.925는 그 가운데다.
- `gz sdf -k factory.sdf`는 Valid다 (링크 안 `a201:usd` 포함).
- ⚠️ `sim_mission` 정비 흐름은 아직 돌려 보지 않았다.

**풀린 볼트 조이기 (11/16).** 실물 시연처럼 볼트를 2바퀴 풀어 두고 십자 비트로 조인다 (`auto_demo.py` 기본값).
- 녹화 전에 볼트(`station_2_target_link`)를 `/set_entity_state`로 풀린 자리(머리가 1.39 mm 뜬 곳)에 두고, 홈 방향을 닿을 때의 비트 날개에 맞춘다. 주축은 위쪽 끝(+2π − 0.05)으로 돌려 둔다.
- 비트 끝을 볼트 머리 윗면 2 mm 아래(PH2 홈, `engage_depth`)에 넣고, 주축을 아래쪽 끝까지 조인다(−12.46 rad = 1.98바퀴). 볼트는 잰 주축 각도를 따라 돌면서 한 바퀴에 0.7 mm(M4 피치) 내려가고, 팔도 같은 비율로 안착 자리까지 내려간다. 끝나면 볼트 남은 높이가 0.1 mm 안이어야 성공이다.
- 나사산 물리는 없다. 볼트 움직임은 주축 각도로 계산한다. Isaac에서는 공구 강체(`gripper_link`)와 체결 대상 충돌 형상 사이 충돌만 끈다(`isaac_moveit.py` `filter_tool_vs_targets`, 비트가 홈에 들어가므로).
- 볼트 겉모양은 `bolt_m4_pan_ph2.usdc`(십자 홈 냄비머리 근사 모델)다. Gazebo·RViz는 원기둥 그대로다.
- 시뮬 주축 범위가 ±2π라 한 에피소드에 2바퀴(1.98)까지만 조일 수 있다. 실물은 ±20바퀴라 상관없다.
- 110 mm 비트로는 비트를 홈에 넣는 자세의 손목 굽힘(`wrist_flex`)이 한계(±1.658 rad)에 가까웠다(지금 58 mm 비트는 약 1.39 rad). IK가 한계에 딱 붙은 해를 고르면 시뮬 관절이 한계를 조금 넘어 다음 MoveIt 계획이 `Start state out of bounds`로 실패했다. 그래서 IK는 한계에서 0.01 rad 띄운 안에서 풀고, 홈에 넣는 IK는 위치 허용을 0.3 mm로 좁혔다(기본 2.5 mm면 방향을 위해 위치를 포기해 비트가 1 mm 더 내려갔다).
- 주축을 빨리 돌리면 시뮬 어깨·팔꿈치가 처진다. 허공에서 재면 평균 1.5 rad/s에서 shoulder_lift 32 mrad, 비트 끝이 7 mm 내려갔고, 0.75 rad/s에서는 멈춰 있을 때와 같은 2 mrad·0.4 mm였다. 그래서 `spin_speed`를 0.75로 둔다(2바퀴 약 17 s). 팔 게인이 임시값(-146)이라 생기는 일로 보고, 원인은 아직 모른다. 예전 체결 흉내(2 s에 −3 rad)도 같은 처짐이 있었지만 볼트 위 허공이라 드러나지 않았다.

11/16 VM 확인 (대기 위치 0.425에서 시작, 기본값):
- `plan_check.py plan` 9/9 (끝 오차 최대 12.3 mrad).
- `auto_demo.py episodes:=3 seed:=300 scene:=true` 3/3 성공. 닿기 오차 0.3·0.2·0.2 mm, 매번 볼트 1.98바퀴 조임, 남은 높이 0.00 mm.
- 조이는 동안 볼트 높이는 146.9 → 145.55 mm(안착)로 내려가고, 홈 방향은 주축을 따라 돌았다. 비트 끝은 계획대로 146 → 145.5 mm를 따라가고, 수직에서 1.0~1.2° 기울었다.
- 물리 뷰 오류 0건, MoveIt `outside bounds` 0건.

11/17 VM 확인 (58 mm 비트로 바꾼 뒤, 대기 위치 0.425에서 시작, 기본값):
- `plan_check.py plan` 9/9 (끝 오차 최대 3.4 mrad).
- `auto_demo.py episodes:=3 seed:=300 scene:=true` 3/3 성공. 닿기 오차 0.4·0.6·0.4 mm, 매번 볼트 1.98바퀴 조임, 남은 높이 0.00 mm.
- 조이는 동안 볼트 높이는 146.9 → 145.55 mm로 내려가고, 비트는 수직에서 0.2~0.4° 기울었다(110 mm 비트 때 1.0~1.2°).
- 물리 뷰 오류 0건, MoveIt `outside bounds` 0건.

**시연 대기.** 자동 시연(`auto_demo.py`)은 기본으로 정차 위치보다 0.5 m 뒤(`spawn` 0.425)에서 기다리다가, 첫 에피소드 녹화 전에 `/cmd_vel`로 0.5 m 전진해 정차 위치(0.925)에 선다(`stop_offset` 기본 `[0.5, 0, 0]`). Isaac도 `ISAAC_SPAWN=0.425,0,0`으로 띄운다. MQTT 지시 실행(`sim_mission`)에는 주행이 없어 `ISAAC_SPAWN=0.925,0,0`에서 시작한다. Isaac을 정차 위치에 띄우고 자동 시연을 돌리려면 `spawn:=0.925,0,0 stop_offset:=[0.0,0.0,0.0]`.

11/16 VM 1차 확인 (모터 끝면 나사·소켓, 지금은 바뀜): 대기 위치에서 띄워 제어기 3개 active, `auto_demo.py episodes:=2 seed:=300 scene:=true`(기본값) 2/2 성공(닿기 오차 1.0·1.4 mm, 전진 0.496 m), 정차 위치에서 `plan_check.py plan` 9/9(끝 오차 최대 3.9 mrad), 물리 뷰 오류 0건.

**이전 기록: 정차 위치 0.925 (실물 차체부터, 11/13, 수평으로 들어가던 예전 볼트 기준).** 실물 차체 모델은 팔이 94 mm 뒤, 18 mm 위에 있다. 그래서 0.875에서는 팔이 모자라고, 더 가까이 서야 닿는다. 정차 x마다 닿기 지점(볼트 1.5 cm 앞)과 접근 지점(5 cm 앞)의 IK를 충돌 없이 기구학만으로 풀어 보면(`reach_check.py`의 `solve`, 초기값 60개씩 3회):

| 정차 x | 닿기 지점 | 접근 지점 |
| --- | --- | --- |
| 0.825 | 불가 (51.5 mm 모자람) | 불가 (17.2 mm) |
| 0.850 | 불가 (27.0 mm) | 0° |
| 0.875 (예전) | 불가 (2.7 mm, 11°) | 0° |
| 0.900 ~ 0.975 | 0° | 0° |
| 1.000 | 0° | 5.1° |
| 1.025 | 2.6° | 불가 (10.7°) |

둘 다 풀리는 범위는 0.90 ~ 1.00이다. VM에서 `auto_demo.py`(`episodes:=1 seed:=300 scene:=true`)는 0.90(닿기 오차 2.0 mm), 0.925(1.0 mm), 0.95(1.1 mm)에서 성공했고 0.875 이하는 `IK 해 없음`으로 실패했다. 양쪽으로 25 mm 여유가 확인된 0.925를 골랐다. `plan_check.py plan`은 9/9(끝 오차 최대 4.4 mrad). ⚠️ `sim_mission`(`mission:=true`)의 정비 흐름은 새 위치에서 아직 돌려 보지 않았다.

⚠️ **실행 중에 로봇 프림에 `/get_entity_state`를 부르지 않는다.** 11/13 VM에서 `/World/mobile_manipulator`와 그 아래 `base_footprint`를 조회하자 물리 뷰가 무효가 되어(`physics.tensors simulationView was invalidated`) 팔과 바퀴가 차체에서 떨어졌다. 차체 위치는 `/sim/ground_truth`로 본다. 볼트·조명처럼 로봇 밖의 프림 조회(`auto_demo.py scene:=true`)는 문제없다.

**이전 기록: 정차 위치 0.875 (툴체인저 v1, 11/04, 상자 차체 모형).** 예전 0.925는 TCP가 2~3 cm 길어진 툴체인저 v1에서 볼트 5 cm 앞 접근 지점의 해가 LiDAR와 닿아 정비가 실패했다(`FASTEN_FAILED … 해가 모두 충돌 (lidar_link-wrist_link)`). 볼트 높이(차체 기준 z 0.15 m)가 LiDAR 중심 높이와 같아 손목이 LiDAR 바로 위를 지나야 해서다. `reach_check.py --station 2 --step 0.05 --yaw 0 --no-realign --no-plan` (정차 방향 0°, dy 0):

| 정차 x | 닿기 지점(볼트) | 접근 지점(5 cm 앞) |
| --- | --- | --- |
| 0.825 | 0° | 0° |
| 0.875 | 0° | 0° |
| 0.925 (예전) | 0° | 9.3° (허용 10°, 해가 LiDAR와 닿음) |
| 0.975 | 9.3° | 15° (도달 불가) |

VM(Isaac 6.2, 툴체인저 v1)에서 0.925는 `maintenance` `FAILED`, 0.875는 `maintenance` `COMPLETED`(FASTEN 22.6 s)와 `flow`(점검 `COMPLETED` → `NO_ISSUE` → 복귀 → `DISMISSED`). 실기 정차 거리(주행·도킹)도 같은 이유로 볼트 앞 여유가 필요하다.

| 단계 | 시뮬에서 하는 일 |
| --- | --- |
| `CHANGE_BIT` | 움직이지 않고 성공, `BIT_CHANGE_RESULT` OK (처음부터 `HEX3`가 달려 있다고 본다) |
| `NAVIGATE`, `DOCK`, `UNDOCK` | 움직이지 않고 성공. 대상 설비가 `docked_equipment`(스폰한 설비)가 아니면 `NAV_FAILED`·`DOCK_FAILED` |
| `FASTEN` | 볼트마다 접근(2 cm) → 닿기(6 mm, 비트 끝이 볼트 머리 4.5 mm 위) → 2초 대기 → 물러나기, 끝나면 팔 접기. `FASTEN_RESULT`는 `revolutions: 0`, `stopReason: SIMULATED` |
| `CHECK_BOLT` | 볼트마다 보기 자세(2 cm)로 옮기고 `INSPECTION_RESULT` `ALIGNED`·`OK`. 점검 지시에서 `loose_bolts`의 볼트는 `MISALIGNED`·`LOOSE_SUSPECTED` |

- 체결 지점은 월드 SDF에서 계산한다(`sdf_world.station_targets`, reach_check와 같은 규칙: `*_target_link` 충돌 형상 중심, 접근 방향은 설비 +x). 월드에는 설비마다 체결 대상이 하나라 `eq-lin-01-b01~b03`이 같은 지점을 쓴다.
- 차체 위치는 `spawn` ∘ `/sim/ground_truth`다. `IsaacComputeOdometry`는 시작 자세 기준이라 스폰해도 (0, 0)에서 시작한다 (11/02 확인). launch는 `world → odom` 고정 TF(스폰 자세)를 내고 월드 마커를 `world`로 낸다.
- `state`는 1 Hz와 변화가 있을 때 retain으로 낸다. `pose`는 월드(= 지도 원점) 좌표다. 연결 시 `connection` `ONLINE`(retain), Last Will `CONNECTIONBROKEN`.
- 판정 경로 시험: `ros2 param set /sim_mission loose_bolts "[eq-lin-01-b01]"` (재시작 없이 바뀐다).

규격과 다르게 단순화한 것 (MVP):

| 항목 | 규격 | 지금 |
| --- | --- | --- |
| 단계 실패 뒤 모드 | `FAULT` (5.3) | `IDLE`. `FAULT`에서 돌아오는 방법(D-16)이 없어 다음 지시를 받을 수 없게 된다 |
| 즉시 명령 `pause`·`resume`·`cancel`·`stop` | 4.5 | 모두 `actionStates` `FAILED`(`NOT_SUPPORTED`). 움직이는 팔을 멈추는 동작은 사람이 정한다 (CLAUDE.md) |
| 이벤트 로컬 대기열 | SQLite, PUBACK 뒤 삭제 (소프트웨어 11-2) | 없음. 끊긴 동안의 이벤트는 잃는다 |
| 설비 인터록 `NG_EQUIPMENT_RUNNING` | 설비 `DISABLED` 확인 (5.2) | 설비 시뮬이 없어 보지 않는다 |
| 로봇 접속 | MQTT over WebSocket, 장치별 계정 (7장) | 같은 VM의 EMQX에 TCP, 익명. `transport: websockets`·`username`(+ 환경 변수 `MQTT_PASSWORD`)은 넣어 두었고 시험하지 않았다 |

11/02 결과는 [mock_server README](../../tools/mock_server/README.md#1102-확인-gcp-vm-isaac-62-로봇-station_2-앞-스폰)에 있다. 보기 자세를 8 cm로 두면 IK 해가 모두 LiDAR와 충돌했다 (`lidar_link-lower_arm_link`, 알려진 제약의 LiDAR 위치 문제).

## 자동 시연 플래너

ACT용 시뮬 데이터를 사람 조종 없이 만든다. 조종 클라이언트와 **같은 입구** `/teleop/joint_target`으로 관절 목표를 보내므로, 녹화·변환 결과가 사람 조종 에피소드와 형식이 같다 (`action` = 보낸 목표). 나중에 사람 시연만 / 시뮬만 / 합쳐서 학습한 결과를 비교한다 (평가는 실물 팔).

```bash
ISAAC_SPAWN=0.425,0,0 ISAAC_SIDE_CAMERA=1 ISAAC_PUBLIC_IP=$(tailscale ip -4) $S/isaac_up.sh   # 정차 위치 0.5 m 뒤에서 대기
$S/moveit_up.sh teleop:=true spawn:=0.425,0,0          # relay·recorder (mission 과 같이 못 켬)
ros2 run robot_isaac auto_demo.py --ros-args -p episodes:=5 -p seed:=300 -p spawn:=0.425,0,0   -p rand_start_joint:=0.15 -p rand_speed:=0.1 -p rand_dwell:=0.5 -p "rand_stop_xy:=[0.01,0.0]" -p rand_stop_yaw:=0.02
~/venvs/a201-dataset/bin/python robot/tools/dataset/convert.py ~/episodes/<이번 에피소드들> --repo-id ... --out ...
```

```
[녹화 전] 차체를 정차 위치로 (/cmd_vel) → 시작 자세
[녹화 전] 볼트를 loose_turns 바퀴 풀린 자리에 (scene:=true), 주축을 위쪽 끝으로
[녹화]   접근(2 cm) → 비트를 볼트 홈에 넣기 → 조이기(볼트가 따라 돌며 내려가고 팔도 따라 내려감) → 물러나기 → 준비 자세(손목 회전 유지)
각 이동: IK(reach_check.solve) → 충돌 검사 → MoveIt 계획만 → 30 Hz 관절 목표로 나눠 /teleop/joint_target → joint_target_relay → JTC
```

| 파라미터 | 기본 | 내용 |
| --- | --- | --- |
| `episodes`, `seed` | 5, 0 | 에피소드 `i`는 `seed + i`로 무작위 값을 뽑는다 (같은 seed = 같은 시연). 뽑은 값은 `episode.json` `notes`에 남는다 |
| `task`, `split`, `record` | `fasten_bolt`, `train`, true | 녹화기에 넘기는 값. `record:=false`면 녹화 없이 돌린다 |
| `speed_scale`, `dwell`, `fasten_turn` | 0.3, 2.0 s, -3.0 rad | MoveIt 속도 배율, 체결 최소 시간, 회전량 (조이기 = 감소, 11/03 실물 확인). 시뮬 wrist_roll 범위(±2π, 아래) 안에서 자른다. `fasten_turn`은 `loose_turns:=0.0`일 때만 |
| `loose_turns`, `screw_pitch` | 2.0, 0.7 mm | **풀린 볼트 조이기** (아래). 녹화 전에 풀어 두는 바퀴 수와 나사 피치(M4). 0이면 예전 흉내(`touch_standoff`에서 `fasten_turn`) |
| `engage_depth`, `spin_speed` | 2 mm, 0.75 rad/s | 비트 끝이 볼트 머리 윗면 아래로 들어가는 깊이(PH2 홈), 조이는 주축 평균 속도 |
| `pos_tol`, `ang_tol_deg` | 5 mm, 10° | 닿기 성공 판정 (실제 관절값으로 잰 TCP 오차) |
| `rand_start_joint` | 0 | 시작 자세 관절별 ± [rad] |
| `stop_offset` | [0, 0, 0] | 정차 위치 고정 오프셋 (x, y, yaw) [m, rad], 스폰 자세 기준. 녹화 전에 차체를 실제로 옮긴다. |
| `rand_stop_xy`, `rand_stop_yaw` | 0 | 정차 위치 오프셋 ± [m, rad]. `stop_offset`에 더한다 |
| `rand_speed`, `rand_dwell` | 0 | 속도 배율 ±, 체결 시간 ± [s] |
| `scene` | false | **장면 무작위화**. 녹화 전에 Isaac 장면의 볼트(`bolt_entity`, 기본 `/World/factory/<station>/<station>_target_link`)를 `rand_target_xyz`만큼 옮기고 태양광(`light_entity`, 기본 `/World/Sun`)을 돌린다. 끝나면(예외 포함) 원래대로 되돌린다. Isaac `sim_control` 확장의 `/get_entity_state`·`/set_entity_state`를 쓴다 |
| `rand_target_xyz` | 0 | 체결 지점 오프셋 ± [m, **월드 기준**]. `scene:=true`면 장면의 볼트도 같이 옮겨 영상과 맞는다. `false`면 팔 목표만 옮겨 영상과 맞지 않으니 쓰지 않는다 |
| `rand_light_yaw`, `rand_light_pitch` | 0 | 태양광 기울기 ±pitch [rad] 뒤 월드 z 둘레 ±yaw [rad] (`scene:=true`일 때만). 태양광은 원래 바로 위에서 비추므로 pitch 없이 yaw만 주면 바뀌지 않는다 |
| `rand_approach_yaw/pitch` | 0 | 접근 방향 기울기 ± [rad]. 팔 목표만 바꾼다 |

- **차체 되돌리기가 필요한 이유:** 시뮬 차체는 팔이 움직일 때마다 약 1 mm 밀린다. 되돌리지 않으면 몇 번 만에 볼트가 도달 범위 밖으로 나가 IK가 실패했다 (11/03: 그간 조종으로 13.5 cm 밀려 있었고, 연속 5회 실패하며 가장 가까운 해가 4.0 → 8.3 mm로 커짐). 되돌리기는 차동 구동이라 돌고 → 가고 → 방향을 맞춘다 (허용 5 mm, 0.01 rad). 시뮬 차체는 `/cmd_vel`이 끊겨도 마지막 명령을 유지하므로 끝나거나 예외가 나면 0을 보낸다.
- **손목 회전을 되감지 않는 이유:** 실물 5번 관절은 끝없이 도는 주축이라 조인 뒤 풀지 않는다. 시뮬 관절은 범위가 있어 다음 에피소드 시작 자세로 갈 때(녹화 밖) 되감는다.
- **시뮬 주축 범위 ±2π:** 시뮬 모델(`robot_moveit_config` `mobile_manipulator.urdf.xacro`)은 xacro 인자 `spindle_turns:=1`로 wrist_roll 범위를 ±154°에서 ±2π로 넓힌다. 실물 조종 모델(`mobile_manipulator_real`)은 ±20바퀴, `robot.urdf.xacro` 기본(0)은 원래 범위다. `continuous`로 하지 않는 이유: Isaac(PhysX)은 회전 관절 위치 목표를 ±2π까지만 받고(`setDriveTarget() only supports target angle in range [-2Pi, 2Pi]`), MoveIt은 continuous 관절 현재값이 ±π를 넘으면 `Start state out of bounds`로 계획을 거부한다 (11/04 VM).
- **IK와 주축:** 주축 각도는 TCP 자세를 바꾸지 않는다. 그래서 IK는 주축을 한 바퀴 안(±π)에서만 고르고(넓게 두면 접근에서 -5.4 rad를 골라 회전 여유가 없어졌다), 손목 회전을 고정한 IK가 실패해 풀어서 다시 풀 때도 주축은 요청한 값으로 되돌린다(안 그러면 체결 뒤 물러나기에서 녹화 중에 주축이 -3.1 → +5.9 rad로 풀렸다).
- **지금 데이터는 형식 확인용이다.** 학습용 데이터셋을 만들기 전에 남은 일:
  - 설비·볼트 형상. TCP 길이는 11/17 실측 비트로 맞췄다(-206). 손목 카메라 장착 위치는 확정(11/02 조립 STL), 시야만 실물 `camera_info`로 맞춘다
  - 장면 무작위화: 볼트 위치와 태양광 방향은 바꿀 수 있다 (`scene:=true`, 아래). 조명 밝기·색, 설비 재질·배경은 아직 못 바꾼다. 범위 값은 형상(-80)이 정해진 뒤 AI 파트와 정한다
  - 5번 관절: 실물은 구동할 때 회전 제한을 풀기로 했다 (11/03 합의, 끝없이 도는 주축). 시뮬은 ±2π까지 (위). 그래서 한 에피소드에 조일 수 있는 양은 약 2바퀴(1.98바퀴)까지다 (풀린 볼트 조이기, 아래)

11/03 확인 (VM, Isaac 6.2, station_2 앞 스폰, 위 명령):

| 항목 | 결과 |
| --- | --- |
| 자동 반복 | 5개 중 5개 성공, 닿기 오차 0.4~0.8 mm, 에피소드당 시뮬 15~21 s (차체 되돌리기 포함) |
| 녹화 | 에피소드당 `/teleop/joint_target` 약 300~400개 (30 Hz), `/joint_states`, 손목 영상 |
| 변환 (`tools/dataset/convert.py`) | 5개 → 1718프레임 30 fps, 4.2 MB. `LeRobotDataset`으로 다시 읽어 state·action (6,), 영상 (3, 480, 640) 확인 |
| 내용 | action−state 평균 차이 0~3° (회전 중 wrist_roll이 가장 큼). wrist_roll은 시작 ±8° → 체결 -154° → 끝까지 유지 |
| 영상 간격 | 최대 83 ms (시뮬 실시간 배율 0.6에서 손목 카메라 프레임이 가끔 빠짐) |

11/04 확인 (주축 ±2π, 같은 명령에 `-p fasten_turn:=-5.0`): 5개 중 5개 성공, 닿기 오차 0.3~0.8 mm, 회전 -5.00 rad. 변환(잠정 형식)하면 주축이 매번 0°에서 시작해 -281~-294°까지 가고, 녹화 중 거꾸로 풀린 양은 최대 0.2°.
11/04 장면 무작위화 확인 (`-p scene:=true -p "rand_target_xyz:=[0.01,0.01,0.01]" -p rand_light_yaw:=0.8 -p rand_light_pitch:=0.3 -p rand_start_joint:=0.1`, seed 700): 4개 중 4개 성공 (닿기 오차 0.4~1.1 mm). 끝난 뒤 볼트는 원래 위치로 돌아왔다. 따로 볼트를 10 cm 옮기고 빛을 0.9 rad 기울여 찍으면 측면뷰에서 볼트 위치와 바닥·벽 음영이 바뀐다.
- 자동 시연은 MoveIt 계획 장면에 설비를 넣지 않고 로봇 자기 충돌만 본다 (전부터 그렇다). 그래서 볼트를 옮겨도 계획 쪽은 바꿀 것이 없지만, 팔이 설비에 닿는지는 검사하지 않는다.

- **툴체인저 v1(!73)과 정차 위치:** TCP가 2~3 cm 길어져, 스폰 0.925에서는 접근 지점(볼트 5 cm 앞)의 해가 거의 모두 LiDAR와 닿았다(`lidar_link`↔`lower_arm_link`·`wrist_link`, 3개 중 0개). `reach_check.py --station 2 --step 0.05 --yaw 0 --no-realign --no-plan`으로 보면 정차 x 0.925는 접근 지점 방향 오차 9.3°(허용 10°)로 겨우 닿고, 0.875는 닿기·접근 모두 0°다. 그래서 처음에는 `stop_offset:=[-0.05,0.0,0.0]`로 5 cm 물려 확인했고, 지금은 스폰 기본값과 sim_mission 정차 위치가 0.875라 오프셋 없이 같다. !73 모델 + 주축 ±2π + 장면 무작위화(`scene:=true`, 볼트 ±1 cm, 빛 yaw 0.8·pitch 0.3) + `fasten_turn:=-5.0`으로 5개 중 5개 성공, 주축은 매번 0 → -286.5°, 녹화 중 풀림 ≤ 0.2°.
- 접근 단계도 주축을 지금 각도로 고정한다. 풀어 두면 IK가 고른 값으로 미리 돌아가 체결 회전 양이 에피소드마다 달라졌다(-170~-286°).

## 운영

- **VM을 켜면** Isaac 컨테이너와 MoveIt이 자동으로 뜬다 (1~3분). 로봇 모델이나 장면 스크립트를 바꿨으면 빌드한 뒤 `isaac_up.sh` → `moveit_up.sh`.
- **Isaac이 재시작되면 `moveit_up.sh`를 다시 실행한다.** 제어기는 그때 떠 있던 Isaac에 올라가므로, Isaac만 다시 뜨면 제어기가 없어 MoveIt이 관절 상태를 받지 못한다.
- 컨테이너 상태가 `unhealthy`로 보이는 것은 이미지 기본 상태 검사가 스트리밍 앱 문구를 찾기 때문이다. 동작과는 관계없다.
- `isaac_up.sh`는 셰이더·DerivedData 캐시(약 600 MB)를 `~/isaac_cache`에 남긴다. 캐시가 없으면 컨테이너를 새로 만들 때마다 첫 렌더링까지 5~6분 동안 화면이 검고 `/clock`도 나오지 않는다 (10/30: 캐시 유지 후 약 65초).
- **UDP가 막힌 망에서 화면을 볼 때**는 VM과 내 PC를 Tailscale에 넣고 `ISAAC_PUBLIC_IP=$(tailscale ip -4) isaac_up.sh`로 띄운 뒤 클라이언트에 VM의 Tailscale IP를 넣는다. Isaac이 알리는 영상 주소가 클라이언트에서 닿지 않으면 접속은 돼도 화면이 검다.
- 쓰지 않을 때는 VM을 중지한다 (요금). 고정 IP는 VM을 지울 때 함께 해제한다.

## 알려진 제약

- **팔 관절 게인(강성 1000, 감쇠 10)은 실물 값이 아니다.** 실물 측정 전까지 명령을 거의 그대로 따라가게 둔 값이다. 실물 게인은 STS3215 응답을 측정한 뒤 맞춘다 (`isaac_moveit.py --joint-stiffness/--joint-damping`으로 바꿔 볼 수 있다).
  - 관절 속도 상한은 Gazebo와 같이 STS3215 C018 사양 4.7 rad/s (그리퍼 포함 6개 관절, PhysX `maxJointVelocity`).
  - 10/30 `plan_check.py plan` 끝 오차 최대 (0.5 s 뒤): 100/10 30.8 mrad, **1000/10 2.2 mrad**(다시 실행 2.7), 1000/40 10.6, 10000/100 2.1. 강성을 더 올려도 줄지 않아 1000/10을 골랐다.
  - `reach_demo.py --touch 3` 완료 (접근·닿기·1 mm 누르기·물러나기·원위치). 이때는 차체를 원점에 고정했고 주행은 TF로만 옮겼다. 차체 주행 이후에는 TF가 부딪치므로 `reach_demo.py`를 고쳐야 한다 (위 확인 목록).
- URDF의 프레임 링크(`base_footprint`, `deck_link`, `ee_rack_link`, `ee_slot_*_link`, `ee_mount_link`)는 질량이 없다. 실물이 아닌 좌표 프레임이라 맞는 모델이고, Isaac은 고정 관절을 합쳐(`merge_fixed_joints`) 가져온다 (`Docs/SIMULATOR.md` 6장). 합친 프레임은 Isaac 장면에서 이름이 사라지므로, 프레임에 무언가를 달 때는 `fixed_frame_offset()`으로 URDF 위치를 읽는다 (LiDAR가 이렇게 `lidar_link` 위치를 쓴다). 캐스터도 이름이 사라져 구 형상으로 찾는다.
- MoveIt 시작 자세 충돌(LiDAR-어깨)은 #130의 LiDAR 위치 수정이 있어야 없어진다.
