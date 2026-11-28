# mm_bringup

실물 로봇 launch·설정 (software-architecture 6-6·10장). 실물 SLAM, 차체, Nav2 주행.

> **지금 상태: 11/13 실물에서 띄웠다. slam_toolbox 는 Pi(Jazzy)에서 activate 되고 지도가 나오지만, 오도메트리 없이(`odom:=none`)는
> 위치가 미끄러져 지도가 번진다 (아래 '실물 SLAM 시험 결과'). 차체 주행(`odom:=wheel`) 뒤 다시 본다.**
> 11/16: LiDAR 가 D1 이 아니라 D2 라서 드라이버 이름을 `d2_driver` 로, LiDAR 범위를 0.1~10 m 로 고쳤다 (`mm_drivers` README).
> 팔·차체에는 명령을 내지 않는다. LiDAR 에 시작·정지 명령만 보낸다 (`mm_drivers`).

## slam.launch.py

```
d2_driver ──/scan (lidar_link)──────────────────────┐
robot_state_publisher ── base_footprint → base_link → lidar_link (모델 고정 관절) ─┼─→ slam_toolbox ─→ /map, TF map → odom
odom:=none: 정적 TF odom → base_footprint (고정) ──────┘
```

| 인자 | 기본 | 뜻 |
| --- | --- | --- |
| `odom` | `none` | `none`: `odom → base_footprint` 를 고정하고 `config/slam_no_odom.yaml` 을 겹친다 (질문 29 (다)). `wheel`: `base.launch.py`(base_bridge)를 같이 띄워 바퀴 오도메트리로 낸다 (-50) |
| `base_port` | `/dev/base_mcu` | `odom:=wheel` 일 때 NUCLEO #2 포트 |
| `lidar` | `true` | `d2_driver` 를 같이 띄운다. 드라이버가 끝나면(포트 오류·끊김) launch 도 끝낸다 |
| `port` | `/dev/lidar` | LiDAR(D2) 포트 |
| `description` | `true` | `robot_state_publisher` 로 모델 TF 를 낸다. 팔 launch(`teleop_real`)가 이미 떠 있으면 `false` |
| `foxglove` | `false` | `foxglove_bridge`(:8765)를 같이 띄운다. PC 의 Lichtblick·Foxglove 로 지도가 자라는 걸 실시간으로 본다 (아래 '실시간으로 보기') |

설정

- `config/slam.yaml`: Isaac 설정(`robot_isaac/config/slam_isaac.yaml`, slam_toolbox 2.8.5 기본값 + LiDAR 0.2~8 m)과 같은 값에서 시작한다.
  지도 갱신(`map_update_interval`)을 5초 → 1초로 줄였다 (11/13 실물, 아래 결과).
  LiDAR 범위(`min_laser_range`·`max_laser_range`)는 `d2_driver` 기본값(D2 사양 0.1~10 m)과 같게 둔다 (11/16, 테스트가 확인).
- `config/slam_no_odom.yaml`: `odom:=none` 일 때 겹친다. 이동 문턱(`minimum_travel_distance`·`heading`)을 0 으로 해
  0.5초(`minimum_time_interval`)마다 스캔을 맞춰 넣는다. 고정 odom 으로는 움직였다는 값이 나오지 않아서다.

### odom:=none 에서 미는 법

slam_toolbox 는 0.5초마다 직전 위치에서 ±0.25 m, ±20° 안을 찾아 새 스캔을 맞춘다. 그보다 많이 움직이면 맞추기가 깨진다.

- **0.2 m/s, 20°/s 보다 천천히** 민다 (0.5초에 0.1 m, 10°).
- 벽 모서리·설비처럼 모양이 있는 곳이 정면 120° 시야에 계속 보이게 한다. 긴 민짜 벽만 보이면 앞뒤로 미끄러진다.
- 제자리 회전은 특히 천천히 (시야가 120° 라 회전하면 겹치는 부분이 빨리 줄어든다).
- 팔 launch 는 띄우지 않아도 된다 (`description:=true` 가 모델 TF 를 낸다).

## 실물 SLAM 시험 (Pi)

준비

1. `mm_drivers` README '실물 시험'(방향·거리)을 먼저 통과한다. 점 순서가 거꾸로면 지도가 뒤집힌다 (11/13 통과).
2. `robot/rpi/deploy.sh` 로 배포한다 (`mm_bringup` 이 빌드된다). Pi 에 `ros-jazzy-slam-toolbox`, `ros-jazzy-nav2-map-server` 가 있어야 한다 (11/13 설치).
3. LiDAR 가 차체에 고정된 상태에서, 차체를 손으로 천천히 밀 수 있게 한다. `mkdir -p ~/maps`

```bash
# Pi 터미널 1
source ~/mm/current/robot/rpi/mm_env.sh
ros2 launch mm_bringup slam.launch.py foxglove:=true

# Pi 터미널 2
source ~/mm/current/robot/rpi/mm_env.sh
ros2 run tf2_ros tf2_echo map base_footprint      # 밀면 위치가 따라오는지
```

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| 1 | 터미널 1 시작, PC 에서 Foxglove 연결 (아래) | `CygLiDAR D2 응답`, `/scan 발행 시작`, slam_toolbox 가 activate 됨. Foxglove 에 스캔 점과 첫 지도가 보인다 |
| 2 | 5초 그대로 둔다 | `ros2 topic hz /map` 에 1초마다 1번. `tf2_echo` 위치가 0 근처 |
| 3 | 앞으로 1 m 천천히 민다 (줄자) | `tf2_echo` x 가 1.0 근처. 차이를 적는다 |
| 4 | 제자리에서 90° 천천히 돈다 | yaw 가 90° 근처 (왼쪽으로 돌면 +) |
| 5 | 방을 한 바퀴 돌아 시작점에 둔다 | 위치가 0 근처로 돌아온다 (루프 닫힘). 차이를 적는다 |
| 6 | `ros2 run nav2_map_server map_saver_cli -f ~/maps/room_<날짜>` | `.pgm`·`.yaml` 이 생긴다. PC 로 `scp` 해서 그림을 본다 |
| 7 | `top` | `async_slam_toolbox_node`·`d2_driver` CPU % 를 적는다 |
| 8 | 터미널 1 에서 Ctrl-C | `정지 명령 보냄` |

### 실시간으로 보기 (Foxglove)

`foxglove:=true` 로 띄우면 Pi 의 `foxglove_bridge` 가 8765 포트를 연다. TCP 라 Tailscale 중계로도 닿는다.

1. 시험하는 PC 에 Lichtblick(또는 Foxglove 데스크톱)을 연다.
2. Open connection → Foxglove WebSocket → `ws://<Pi Tailscale 주소>:8765`
3. 3D 패널: Display frame `map`, 토픽 `/map`(지도)·`/scan`(스캔 점)을 켠다. TF 로 `base_footprint`·`lidar_link` 가 보인다.
4. 밀면서 `/map` 이 1초마다 넓어지는지, 스캔 점이 지도 벽과 겹치는지 본다. 어긋나기 시작하면 더 천천히 민다.

팔·바퀴 관절은 `joint_states` 가 없어 모델 일부가 안 그려질 수 있다 (고정 관절인 `lidar_link` 까지는 나온다).

### 실물 SLAM 시험 결과 (11/13, `odom:=none`)

사람이 Pi 에서 띄우고 Foxglove 로 봤다. **갱신이 느리고(5초) 지도가 실제 모양으로 보이지 않았다** (벽이 30~50 cm 두께로 번짐).
Claude 가 Pi 에서 `/scan` 을 받아 기록하고(받기만 함), 그 기록을 PC(Humble)에서 다시 틀어 원인을 나눴다.

| 본 것 | 결과 |
| --- | --- |
| 서 있을 때 센서 | 이웃 스캔 차이 중앙 4 mm, 유효 점 161 중 82~87, 가장 먼 점 약 2.4 m (이 방). 서 있는 데이터만으로 만든 지도는 벽이 1~2칸 두께로 가늘다 → **번짐은 센서 잡음이 아니다** |
| 서 있을 때 위치 | slam_toolbox 는 로봇이 서 있어도 0.5초마다 스캔을 이어 붙여 위치가 흐른다: 5분에 14 cm, 4° |
| 제자리 360° 회전 (35초) | 돌고 나서 출발점과 어긋난 거리: 아래 표. 120° 시야라 회전이 가장 어렵다 |

같은 기록(6분: 5분 정지 + 제자리 360°)으로 비교했다 (PC 오프라인, 위치 = TF `map → base_footprint`):

| 방식 | 서 있던 5분 동안 흐름 | 360° 뒤 출발점과 차이 | 지도 |
| --- | --- | --- | --- |
| slam_toolbox 지금 설정 | 14 cm, 4° | 1.07 m, 6° | 벽 두껍고 튀는 점 많음 |
| slam_toolbox 칸 2.5 cm + `occupancy_threshold` 0.25 + `min_pass_through` 3 + `scan_buffer_size` 30 | 27 cm, 6° | 0.89 m, 9° | 벽 얇고 깨끗, 위치는 더 흐름 |
| Cartographer 칸 5 cm (오도메트리·IMU 없음) | 3 cm, 3° | 0.32 m, 15° | 윤곽 또렷 |
| Cartographer 칸 2.5 cm | 1 cm, 1° | 0.60 m, 22° | 모서리가 직각으로 또렷 |

정리

- 지도가 번지는 주원인은 **오도메트리 없이 스캔만 맞추며 위치가 미끄러지는 것**이다. 다음은 차체 주행(바퀴 오도메트리)을 먼저 하고
  `odom:=wheel` 로 다시 본다 (11/13 사람 결정).
- Cartographer 는 서 있을 때 훨씬 안정적이었다 (PC 에만 있음, Pi 에는 없음: 새 라이브러리라 쓰려면 사람 확인).
  움직인 데이터가 35초뿐이라 아직 고르지 않았다. 방을 따라 도는 기록으로 다시 비교한다.
- 지도 갱신은 1초로 바꿨다 (`config/slam.yaml`).

## robot.launch.py (로봇 전체)

팔(`teleop_real.launch.py hardware:=real`, 카메라·터치·머리 카메라, web_video_server, rosbridge), 차체(`base.launch.py`),
서버 MQTT 브릿지를 한 번에 띄운다. Pi 부팅 때 사용자 서비스 `mm-robot` 이 이것을 띄운다
(설치와 통합 확인은 `robot/rpi/README.md` '자동 시작과 통합 확인').

- 인자: `arm` `base` `mqtt` (모두 `true`), `mount` (`vehicle`, 작업대면 `bench`).
- 모델 TF 는 팔 launch 의 robot_state_publisher 하나가 낸다 (차체·센서까지 든 전체 모델). 팔을 빼면 차체 launch 가 낸다.
- 차체는 `exit_on_bridge_error:=false` 로 띄운다. base_bridge 가 끝나도 팔 launch 를 끄지 않는다 (들고 있던 팔이 힘을 잃는다).
- 부팅 때 차체 MCU 는 `DISABLED`, 팔은 토크 없음 (⚠️ 첫 조종 세션 시작 때 켠다).
- LiDAR·SLAM·Nav2 는 아직 넣지 않는다 (-65·-66 실물 시험 뒤).

## base.launch.py (차체)

`base_bridge` (mm_drivers) + 모델 TF. 설정은 `config/base.yaml` (바퀴 값, `mcu.*` 펌웨어 설정).

| 인자 | 기본 | 뜻 |
| --- | --- | --- |
| `port` | `/dev/base_mcu` | NUCLEO #2 포트. 가짜 MCU 는 `fake_base_mcu.py` 가 찍은 `/dev/pts/N` |
| `description` | `true` | `robot_state_publisher`. 팔 launch 가 이미 내면 `false` |
| `foxglove` | `false` | `foxglove_bridge` (:8765) |

브리지가 오류로 끝나면(포트 오류·끊김) launch 도 끝낸다. 시험 절차는 `mm_drivers` README 'base_bridge' 의 시험 1·2.

```bash
ros2 launch mm_bringup base.launch.py                       # 차체만
ros2 launch mm_bringup slam.launch.py odom:=wheel           # 차체 + LiDAR + SLAM
ros2 run mm_drivers base_teleop_key.py                      # 다른 터미널: 키보드 조종 (e 로 ENABLE)
```

## nav.launch.py (Nav2 주행)

저장한 지도 위에서 AMCL 로 위치를 잡고, 이름 붙은 목표(설비 앞 대기 위치 등)까지 간다. 지금은 사람이 `nav_target.py` 로 보낸다.
지시 실행기(서버 `NAVIGATE target`)는 같은 목표 파일·같은 `navigate_to_pose` 액션을 쓰게 된다.

```
d2_driver (/scan) ─┬→ AMCL (map → odom) ──────────────┐
base_bridge (/odom/wheel, TF odom → base_footprint) ──┼→ planner → controller(RPP) ─→ cmd_vel_nav
map_server (지도) ─┘                                   │   behavior(spin·wait)  ─────→ cmd_vel_nav
                                    velocity_smoother → cmd_vel_smoothed → collision_monitor → cmd_vel → base_bridge
```

| 인자 | 기본 | 뜻 |
| --- | --- | --- |
| `map` | (필수) | 지도 yaml. `slam.launch.py odom:=wheel` 로 만들고 `map_saver_cli` 로 저장 |
| `base` · `base_port` | `true` · `/dev/base_mcu` | `base.launch.py` (base_bridge) |
| `lidar` · `port` | `true` · `/dev/lidar` | `d2_driver`. 오류로 끝나면 launch 도 끝낸다 |
| `description` | `true` | `robot_state_publisher` |
| `foxglove` | `false` | `foxglove_bridge` (:8765): 경로, 비용 지도, 충돌 구역(`polygon_stop`·`polygon_slowdown`) |

설정 (`config/nav2.yaml`, Isaac 사전 튜닝 -131 에서 시작. 바꾼 점은 파일 머리)

- 오도메트리 `/odom/wheel`, LiDAR 0.1~10 m, 차체 외곽 = CAD 충돌 상자(-193) + 1 cm, 제어기 Regulated Pure Pursuit (0.2 m/s).
- **후진 없음** (LiDAR 가 앞 120° 만 본다): velocity_smoother 최소 직진 0, RPP `allow_reversing: false`,
  회복 동작에서 BackUp 을 뺀 행동 트리(`config/bt/navigate_no_backup.xml`), behavior_server 는 spin·wait 만.
- ⚠️ **충돌 감시 (collision_monitor, AI 초안 — 사람 검토 필수, 11/16 사용자 허용)**: 차체 앞면(x 0.155)에서
  0.15 m 안 = 정지, 0.40 m 안 = 30% 감속, `/scan` 이 1 s 끊기면 정지. 키보드 조종(`base_teleop_key`)은 `/cmd_vel` 로 바로
  가서 충돌 감시를 거치지 않는다 (사람이 보고 몬다).

목표 (`nav_target.py`, 파일은 Pi `~/maps/targets.yaml`, 지도 옆)

```bash
ros2 run mm_bringup nav_target.py save home             # 지금 위치 (map → base_footprint)
ros2 run mm_bringup nav_target.py save eq-lin-01.dock   # 키보드로 설비 앞 대기 위치까지 몰고 가서
ros2 run mm_bringup nav_target.py list
ros2 run mm_bringup nav_target.py go eq-lin-01.dock     # Ctrl-C = 목표 취소
```

### 실물 주행 시험 (Pi, 사람)

준비: 차체 펌웨어 첫 구동 시험(`firmware/base_fw/README.md`)과 오도메트리 보정을 마친 뒤. 처음엔 넓은 곳, 사람이 옆에서.

1. **지도:** `ros2 launch mm_bringup slam.launch.py odom:=wheel foxglove:=true` + `ros2 run mm_drivers base_teleop_key.py` 로
   home 에서 출발해 천천히 한 바퀴 → `ros2 run nav2_map_server map_saver_cli -f ~/maps/room` (home 에서 시작한 지도라 원점 = home)
2. **주행:** `ros2 launch mm_bringup nav.launch.py map:=$HOME/maps/room.yaml foxglove:=true` (home 에 두고 켠다)

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| 1 | launch 시작, Foxglove 연결 | `lifecycle_manager_navigation` 이 모두 active. 스캔 점이 지도 벽과 겹친다 (안 맞으면 Foxglove 2D Pose Estimate) |
| 2 | `ros2 service call /base/enable std_srvs/srv/Trigger` → `nav_target.py save home` | `home 저장` |
| 3 | 키보드로 설비 앞 대기 위치까지 몰고 → `nav_target.py save eq-lin-01.dock` (키보드는 끈다) | 저장 |
| 4 | 로봇을 home 근처로 옮기고 `nav_target.py go eq-lin-01.dock` | 경로가 보이고 0.2 m/s 이하로 가서 선다. **도착 위치를 줄자로 잰다** (FR-10, 목표 0.05 m · 0.1 rad) |
| 5 | 4 를 3번, 다른 출발점에서 | 정차 오차를 적는다 |
| 6 | 가는 길에 상자를 놓는다 | 앞 0.4 m 에서 느려지고 0.15 m 에서 선다 (⚠️ 충돌 감시). 상자를 치우면 다시 간다 |
| 7 | 가는 중 `go` 를 Ctrl-C | 목표 취소, 선다 |
| 8 | `nav_target.py go home` | home 으로 돌아온다 |

결과는 날짜와 함께 여기에 적는다. 정차 오차가 크면 goal checker·RPP·AMCL 을 손본다 (나중에 확인할 것).

## 테스트

```bash
make check   # robot/src/mm_bringup/test: 프레임·토픽, LiDAR 범위가 드라이버 기본값과 같은지, odom:=none 겹침, 배포 대상,
             # launch 가 띄우는 패키지 = exec_depend, base.yaml 의 mcu.* 이름
             # test_nav_config: 오도메트리·프레임, 후진 없음, 명령 흐름, 충돌 구역, 차체 외곽 ⊇ CAD, LiDAR 범위, 목표 파일
```

## 나중에 확인할 것

| 항목 | 지금 | 확인 |
| --- | --- | --- |
| `odom:=wheel` | base_bridge 가 생겼다 (-50, PC 가짜 MCU 로 확인). 펌웨어 대기 | 실물 펌웨어 뒤 키보드로 몰며 지도. 이동 문턱이 slam.yaml 값(0.5 m, 0.5 rad)으로 돌아간다 |
| LiDAR 장착 위치 | CAD 값 (`lidar_x` 0.1425 m, `lidar_h` 0.1535 m, 팔 `arm_x` −0.014 m) 에서 모델에 들어감 | 실물에서 줄자로 한 번 확인한다 |
| 설정 튜닝 | Isaac 값에서 갱신만 1초 | `odom:=wheel` 실물 지도를 보고. 칸 2.5 cm·튀는 점 거르기는 위치가 흐르지 않을 때 효과가 있다 (위 결과) |
| SLAM 방식 | slam_toolbox | 오도메트리가 있어도 회전·좁은 시야에서 어긋나면 Cartographer 와 같은 기록으로 비교한다 (위 결과) |
| 지도 저장 위치 | Pi `~/maps` (저장소 밖) | 시연 지도를 저장소에 둘지 (`robot_isaac/maps` 처럼) |
| 프레임 이름 | 모델의 `lidar_link` | `Docs/spec/frames.md` 는 `laser_link` (⏳). 확인 중 |
| Nav2 제어기 | RPP 0.2 m/s (Pi 부하) | 실물 정차 오차·흔들림을 보고 MPPI(Isaac 설정)와 비교. CPU 를 `top` 으로 |
| 정차 오차 (FR-10) | goal checker 0.05 m · 0.1 rad | 실물 5번 시험 값으로 정한다. 부족하면 마지막 접근을 천천히 (DOCK 단계) |
| ⚠️ 충돌 감시 값 | 정지 0.15 m · 감속 0.40 m (AI 초안) | 사람 검토 + 6단계 실물 시험으로 확정 |
| 지시 실행기 연결 | `nav_target.py` 로 사람이 보냄 | `NAVIGATE target` → 같은 목표 파일·`navigate_to_pose` (임무 실행기 작업) |
| 웹에서 지도 보기 | 지금은 Foxglove 로만 본다 | 웹 관제 화면에 지도를 띄운다 (다음 단계). 로봇 → 서버 → 웹 경로와 형식은 명세(`Docs/spec`)에 아직 없어 정해야 한다 |
