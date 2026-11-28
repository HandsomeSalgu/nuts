# mm_drivers

드라이버 층 (software-architecture 6-2, 장치 하나 = 노드 하나).

- `d2_driver`: CygLiDAR D2 2D → `/scan`
- `base_bridge`: 차체 MCU(NUCLEO #2) ↔ `/odom/wheel`·`/cmd_vel`·`/base/status` (아래 'base_bridge')
- `mjpeg_camera`: MJPEG USB 카메라(머리 카메라 C920) → JPEG 그대로 `/head_camera/image_raw/compressed` (아래 'mjpeg_camera')

> **지금 상태: 11/13 실물에서 원시 바이트를 받아 2D 형식을 맞췄고 (아래 '2D 형식'), 실물 시험에서 `/scan` 15 Hz,
> 방향(왼쪽 +), 거리, CPU 를 확인했다 (아래 '실물 시험 결과').**
> **11/16: 센서가 D1 이 아니라 D2 다 (사람 확인).** 그래서 이름을 `d2_driver` 로 바꾸고 거리 범위를 D2 값(0.1~10 m)으로 고쳤다.
> 11/16 실물: 0.15 m 물체가 0.17 m 로 잡혀 0.1~0.2 m 도 보인다. 거리는 앞 창이 아니라 센서 안쪽 원점에서 잰 값이다 (아래 '실물 시험 결과 (11/16)').
> 팔·차체에는 명령을 내지 않는다. LiDAR 에 시작·정지 명령만 보낸다.

## d2_driver

| 항목 | 값 |
| --- | --- |
| 발행 | `/scan` (sensor_msgs/LaserScan, 센서용 QoS = best effort), 프레임 `lidar_link` |
| 시야 | 정면 120°: −60°(오른쪽) ~ +60°(왼쪽), 0.75° 간격 161점 |
| 거리 | `range_min` 0.1 m, `range_max` 10.0 m (제조사 D2 SDK 의 2D 범위 `DISTANCE_MIN_VALUE_2D`·`MAX`). 측정 실패 코드는 `inf` |
| 시각 | 패킷을 다 받은 시각 − `latency` (0.048 s). D2 제조사 드라이버는 패킷 앞의 시각값(실물 44 ms)과 받는 데 걸린 시간을 뺀다. 거의 같아 고정값으로 둔다 |

파라미터: `port` (`/dev/lidar`), `baud` (3000000, 센서 기본값), `frame_id` (`lidar_link`), `range_min`, `range_max`, `latency`.

동작

1. 포트를 열고 0.5초 뒤 장치 정보를 묻는다. 답이 오면 펌웨어·하드웨어 버전을 로그로 남긴다 (`/dev/lidar` 가 정말 LiDAR 인지 확인).
   열자마자 물으면 답이 없었다 (11/16).
2. 답이 오거나 3초가 지나면 2D 모드를 요청하고, 받은 2D 패킷마다 `/scan` 을 낸다.
   밀린 패킷이 한 번에 읽히면 모두 같은 시각으로 찍히므로 가장 새 것만 낸다.
3. 2D 모드 요청 뒤(또는 마지막 스캔 뒤) 3초 넘게 스캔이 없으면 오류 로그를 남기고 2D 모드를 다시 요청한다
   (센서가 다시 켜졌거나 명령을 놓친 경우). 버린 패킷(체크섬 틀림, 길이 이상)이 생기면 경고.
4. 포트를 못 열거나 읽다가 끊기면 오류를 남기고 종료 코드 1로 끝난다 (`/scan` 없이 떠 있지 않게).
5. Ctrl-C·SIGTERM 이면 센서에 정지 명령을 보내고 끝난다. 정리 중에 오는 두 번째 신호는 무시한다.

패킷 형식은 `nodes/d2_core.py` 머리 주석에 있다. 실물 SLAM 은 `mm_bringup` 의 `slam.launch.py` 가 이 드라이버를 같이 띄운다.

### 2D 형식 (11/13 실측 = 제조사 D2 SDK)

첫 실물 실행에서 2D 패킷을 하나도 받지 못했다 (`길이 이상 1424개`). 그때는 센서를 D1 으로 알고 D1 SDK 형식(앞 4바이트 없이
322바이트, MSB 먼저)으로 읽었기 때문이다. 원시 바이트를 받아 보니 2D 페이로드는 327바이트였다:
종류 1 + **앞 4바이트** + 161점 × 2바이트 **LSB 먼저**. LSB 먼저로 읽으면 0.7~2 m 값과 실패 코드 16000·16008 이 나오고,
31 패킷 동안 늘 유효한 점 38개의 표준편차 중앙값이 12.5 mm 였다.

11/16 에 이것이 **제조사 D2 SDK 형식과 같다**는 것을 확인했다 (`CygLiDAR-ROS/cyglidar_d2` 의 `distance_processor.cpp`).
앞 4바이트는 시각 [µs] 2바이트 + 온도 2바이트이고(받아 둔 패킷은 시각 44440 µs), 점 순서 뒤집기와 10000 mm 이상을 `inf` 로 내는 것도
같다. 받은 패킷 하나를 `test/d2_2d_packet.hex` 로 두고 테스트한다.

| 11/13 원시 바이트 (2초) | 결과 |
| --- | --- |
| 명령 전 | 아무것도 안 옴 (센서는 명령을 받아야 보낸다) |
| 장치 정보 요청 | 응답 1개, 펌웨어 0.3.5, 하드웨어 0.2.2 → **`/dev/lidar`(PL2303)가 LiDAR 다** |
| 2D 시작 뒤 2초 | 2D 패킷 30개 (15 Hz), 체크섬 모두 맞음 |
| 정지 뒤 | 보내던 패킷 하나가 마저 오고 멈춤 |

### 제조사 드라이버를 쓰지 않는 이유 (질문 28, 11/13)

11/13 에는 D1 드라이버 [`CygLiDAR-ROS/cyglidar_d1`](https://github.com/CygLiDAR-ROS/cyglidar_d1)
(ROS2-v0.3.0, BSD-3, 2024-01 이후 갱신 없음) 의 코드를 읽고 정했다.

- 쉬지 않고 도는 스레드가 2개다 (`future.wait_for(0s)` 반복). 4코어 Pi 에서 코어 약 2개를 계속 쓸 것으로 보였다 (코드만 읽음, 실측 안 함).
- 포트를 못 열어도 오류 한 줄만 남기고 떠 있다.
- 2D 만 쓰는데 PCL·`pcl_ros` 를 Pi 에 새로 깔아야 한다. `package.xml` 에 ROS 1 의존(`tf`)이 남아 rosdep 이 실패한다.

D2 드라이버 [`CygLiDAR-ROS/cyglidar_d2`](https://github.com/CygLiDAR-ROS/cyglidar_d2) 도 2D 만 쓰려면 3D·PCL 코드를 함께
빌드해야 한다. 이 노드는 실물에서 15 Hz·방향·거리·CPU 를 이미 확인했으므로 그대로 쓴다 (11/16).
pyserial(`python3-serial` 3.5)은 Pi 에 이미 있다. 3D(`/lidar/points`, 160×60 깊이)는 쓰는 곳이 생기면 더한다 (같은 틀, 종류 0x08).

## scan_nearest (실물 시험용)

`/scan` 에서 가장 가까운 점의 방향(왼쪽 +)·거리와 초당 스캔 수를 1초마다 찍는다.

## 실물 시험 (Pi)

준비

1. `robot/rpi/deploy.sh` 로 배포한다 (이 패키지도 빌드된다).
2. `ls -l /dev/lidar` 가 `ttyUSB*` 를 가리키는지 본다. 없으면 `robot/rpi/README.md` '장치 이름 고정'.
3. LiDAR 앞 1 m 안을 비우고, 상자 같은 물체 하나와 줄자를 준비한다.

```bash
# Pi 터미널 1
source ~/mm/current/robot/rpi/mm_env.sh
ros2 run mm_drivers d2_driver.py

# Pi 터미널 2
source ~/mm/current/robot/rpi/mm_env.sh
ros2 run mm_drivers scan_nearest.py
```

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| 1 | 터미널 1 시작 | `CygLiDAR D2 응답: 펌웨어 0.3.5, 하드웨어 0.2.2` 뒤 `/scan 발행 시작`. 버전 없이 `/scan 발행 시작` 만 나오면 장치 정보 요청을 놓친 것이다 (스캔에는 영향 없음, 결과에 적는다). 둘 다 없으면 `/dev/lidar` 가 LiDAR 가 아니거나 baud 가 다르다 |
| 2 | 터미널 2 시작 | `… 스캔/초` 가 15 근처 (2D 만 켜서 더 빠를 수 있다. 값을 적는다) |
| 3 | 물체를 LiDAR 정면 0.5 m 에 둔다 | `+0°` 근처, `0.5 m` 근처 |
| 4 | 물체를 LiDAR 가 보는 방향 기준 왼쪽(약 30°)으로 옮긴다 | 각도가 **+** 쪽으로 커진다. **−** 로 가면 점 순서가 거꾸로다 (`d2_core.ranges_2d` 의 뒤집기를 고친다) |
| 5 | 0.5 m, 1 m, 2 m 에서 줄자 값과 비교한다 | 차이를 적는다 |
| 6 | 물체를 LiDAR 앞 창에서 0.15 m 에 둔다 (11/16 추가) | `0.16~0.17 m` 근처. 거리는 앞 창보다 안쪽의 센서 원점에서 잰다 (CAD 의 `lidar_link` = 몸통 중심 = 앞 창 12.5 mm 뒤). 안 나오면 이 거리에서 센서가 실패 코드를 내는 것이다 |
| 7 | `top -p $(pgrep -f d2_driver.py)` | CPU % 를 적는다 (제조사 드라이버를 쓰지 않은 이유라 확인해 둔다) |
| 8 | 터미널 1 에서 Ctrl-C | `정지 명령 보냄` |

### 실물 시험 결과 (11/13, 사람)

이때는 이름이 `d1_driver` 였고 `range_min` 이 0.2 m 였다.

| 단계 | 결과 |
| --- | --- |
| 2 스캔 수 | 15 스캔/초 |
| 3·4 방향 | 맞음 (왼쪽으로 옮기면 +). 점 순서는 지금대로 둔다 |
| 5 거리 | 줄자와 대체로 맞음 (단계별 차이 수치는 적지 않음) |
| 거리 하한 | 0.2 m 안쪽은 잘 안 잡혔다. 그때 `range_min` 이 0.2 라 `scan_nearest`·slam_toolbox 가 그 안쪽 값을 쓰지 않았다. D2 범위(0.1 m~)로 고친 뒤 단계 6 으로 다시 본다 |
| 7 CPU | 아주 넉넉함 (사람 확인, 수치는 적지 않음) |

### 실물 시험 결과 (11/16, 사람, `d2_driver` 첫 실행)

| 단계 | 결과 |
| --- | --- |
| 1 | `/scan 발행 시작` 은 나왔지만 펌웨어·하드웨어 버전은 안 나옴. 포트를 열자마자 보낸 장치 정보 요청을 센서가 놓친 것으로 본다 (11/13 원시 캡처는 0.5초 기다린 뒤 물어 답을 받았다). 0.5초 기다린 뒤 묻게 고친 뒤(7cd3622) **버전 로그가 나온다 (11/16 다시 확인)** |
| 6 | 앞 창에서 약 0.15 m 인 물체가 **0.17 m** 로 나옴. 0.1~0.2 m 도 잡힌다 (11/13 의 "0.2 m 안쪽 안 잡힘"은 `range_min` 0.2 로 자른 탓) |

**거리 +2 cm 는 고치지 않는다.** 센서는 앞 창이 아니라 몸통 안쪽의 원점에서 거리를 잰다. CAD 는 `lidar_link` 를 D2 몸통 중심(앞 창 12.5 mm 뒤)에 둔다.
그러니 `lidar_link` 를 그 자리에 두면 TF 로 바꾼 점 위치가 맞는다. 남은 약 0.75 cm 는 이 거리의 잡음(11/13 표준편차 중앙값 12.5 mm) 안이다.
드라이버에서 2 cm 를 빼면, `lidar_link` 를 몸통 중심에 둘 때 오히려 점이 2 cm 가까워진다.
여러 거리에서 늘 같은 만큼 차이 나는지(원점 차이)와 가까울 때만 차이 나는지(근거리 오차)는 단계 5 를 숫자로 적어 나눈다.


## base_bridge (차체)

NUCLEO #2(차체 MCU)와 ROS 2 사이 브리지 (software-architecture 8장). 속도 루프·명령 타임아웃 정지·워치독은 펌웨어가 하고,
이 노드는 계산과 중계만 한다. 프레임·메시지는 `interfaces/mcu/messages.yaml` (README 같은 폴더).

```
NUCLEO #2 ── BASE_ODOM 100 Hz (카운터 u16 ×2 + µs) ──→ base_bridge ──→ /odom/wheel, TF odom → base_footprint
          ── BASE_STATUS 10 Hz · BASE_INFO · CONFIG_ACK ─→            ──→ /base/status (mm_interfaces/BaseStatus)
          ←─ BASE_CMD 50 Hz (바퀴 목표 mrad/s, 하트비트) ── base_bridge ←── /cmd_vel (geometry_msgs/Twist)
          ←─ BASE_CTRL (ENABLE·DISABLE·고장 해제) ──────── base_bridge ←── /base/enable·disable·clear_fault (std_srvs/Trigger)
          ←─ BASE_CONFIG (켜질 때, DISABLED 일 때) ─────── config/base.yaml 의 mcu.*
```

| 항목 | 값 |
| --- | --- |
| 오도메트리 | 카운터 넘침을 이어 붙여 차동 구동 중점 적분. 속도는 최근 5 프레임(50 ms) 차이. 바퀴 반지름 0.03375 m, 간격 0.247 m (CAD), 1320 카운트/바퀴 (11 × 4 × 30) |
| 시각 | MCU µs → Pi 시각: 도착 시각 − MCU 시각의 최근 500개 최솟값을 오프셋으로 (지연이 가장 짧았던 프레임 기준, 진동 기준 구현과 같은 방법). MCU 가 다시 켜지면(시각이 뒤로) 기준을 새로 잡고 설정을 다시 보낸다 |
| TF | IMU·EKF 없음 (-50 결정): `odom → base_footprint` 를 이 노드가 낸다 (`publish_tf`). EKF 를 넣으면 false |
| 명령 | `/cmd_vel` (v, w) → 바퀴 각속도. 한쪽이 `max_wheel_speed`(15 rad/s ≈ 0.5 m/s)를 넘으면 두 바퀴를 같은 비율로 줄여 곡률을 지킨다 |
| 포트 | `/dev/base_mcu` 를 배타적으로 연다 (브리지가 둘 뜨면 두 번째는 끝난다). 끊기면 오류를 남기고 종료 코드 1 |

⚠️ **사람 검토 대상 (CLAUDE.md 정지 로직)**: Pi 쪽 정지 동작 세 곳은 AI 가 쓴 초안이다. MR 리뷰에서 사람이 확인한다.
- `/cmd_vel` 이 `cmd_timeout`(0.5 s) 넘게 없으면 0 을 보낸다 (`base_core.fresh_command`).
- ENABLE 을 보낼 때 남아 있던 명령을 지운다 (켜지자마자 옛 명령으로 튀지 않게).
- 끝낼 때(Ctrl-C·SIGTERM) 0 명령 3번 뒤 DISABLE. 못 보내도 MCU 명령 타임아웃(0.2 s)이 세운다.

Pi 가 멈추면 MCU 가 스스로 세운다 (BASE_CMD 가 0.2 s 끊기면 감속 정지, 하드웨어 문서 6-2 ①). 이것은 펌웨어(사람)의 몫이다.

### 가짜 MCU · 키보드 조종

- `fake_base_mcu.py`: pty 를 열고 펌웨어 동작을 흉내 낸다 (상태 기계, 명령 타임아웃 감속, ODOM 100 Hz, STATUS 10 Hz, CONFIG ACK,
  `--stall-after` 고장). 펌웨어 없이 브리지·launch·웹 조종을 시험할 때 쓴다.
- `base_teleop_key.py`: 키보드 w/x(앞뒤), a/d(회전), 스페이스(정지), e(ENABLE), r(DISABLE), c(고장 해제). `/cmd_vel` 10 Hz.

### 시험 1: Pi 에서 가짜 MCU 로 (펌웨어 없이, 지금 할 수 있음)

배터리를 빼 둔 상태에서도 된다 (모터를 쓰지 않는다).

```bash
# Pi 터미널 1
source ~/mm/current/robot/rpi/mm_env.sh
ros2 run mm_drivers fake_base_mcu.py              # 'pty: /dev/pts/N' 을 찍는다

# Pi 터미널 2
source ~/mm/current/robot/rpi/mm_env.sh
ros2 launch mm_bringup base.launch.py port:=/dev/pts/N

# Pi 터미널 3
source ~/mm/current/robot/rpi/mm_env.sh
ros2 run mm_drivers base_teleop_key.py
```

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| 1 | 터미널 1·2 시작 | 터미널 2 에 `MCU 펌웨어 fa4eb45e` (가짜 값), `MCU 상태 DISABLED`, `MCU 설정 cmd_timeout = 0.2` |
| 2 | 터미널 3 에서 `e` | `ENABLE 보냄`, 터미널 2 에 `MCU 상태 ENABLED` |
| 3 | `w` 네 번 (0.2 m/s) 뒤 5초, 스페이스 | `ros2 topic echo /odom/wheel --field pose.pose.position` 의 x 가 약 1 m 늘고 멈춘다 |
| 4 | `a` 다섯 번 (1 rad/s) 뒤 스페이스 | 위치는 그대로, 방향(yaw)이 + 로 돈다 |
| 5 | `w` 로 움직이는 중 터미널 3 을 Ctrl-C | `0 을 보내고 끝냄`. 0.5초 안에 x 가 멈춘다 (브리지가 0 을 보냄) |
| 6 | 터미널 2 Ctrl-C | `0 명령과 DISABLE 보냄`, 터미널 1 의 가짜 MCU 는 DISABLED |

### 시험 2: 실물 NUCLEO #2 (펌웨어가 생긴 뒤, base-wiring.md 10장과 같은 순서)

**바퀴를 띄우고**, 처음에는 모터 전원 없이 시작한다. 펌웨어의 모터·정지 부분은 사람이 쓰고 사람이 시험한다.

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| 1 | USB 만 꽂고 `ros2 launch mm_bringup base.launch.py` | `MCU 펌웨어 <git>`, `MCU 상태 DISABLED`, 설정 ACK. `/base/status` 의 `link_ok: true` |
| 2 | 모터 전원 없이 바퀴를 손으로 앞으로 한 바퀴씩 (왼쪽, 오른쪽) | `/odom/wheel` x 가 약 0.106 m(= 2π × 0.03375)씩 늘고, 왼쪽만 돌리면 yaw −, 오른쪽만 돌리면 yaw + |
| 3 | 한 바퀴를 10번 돌려 카운트 확인 | `ros2 topic echo /odom/wheel` x 가 10 × 0.212 m 근처. 크게 다르면 `counts_per_rev` 를 고친다 |
| 4 | (이 뒤는 펌웨어 시험: 방향 맞추기·STBY·명령 끊김·스톨, `firmware/base_fw/README.md` 첫 구동 시험 3~8) | `/base/test_duty` 로 루프 없이 duty 를 준다 |
| 5 | 바퀴를 내려 `base_teleop_key.py` 로 `e` → `w` 두 번 (0.1 m/s) 2 m | 줄자와 `/odom/wheel` x 비교. 차이를 적는다 → 아래 '오도메트리 보정' |
| 6 | 움직이는 중 USB 를 뽑는다 | 0.2초 안에 감속 정지 (펌웨어 타임아웃). 브리지는 `MCU 프레임이 0.5초 넘게 없음` 뒤 종료 코드 1 로 끝난다 |

### 오도메트리 보정 (실물)

1. 2 m 직진을 3번: 줄자 거리 ÷ `/odom/wheel` 거리 = 비율 → `wheel_radius` × 비율 (`config/base.yaml`).
2. 제자리 360° 를 3번 (바닥 테이프로 시작 방향 표시): 실제 회전 ÷ odom yaw → `wheel_separation` ÷ 비율.
3. 고친 값과 날짜를 `config/base.yaml` 주석에 적는다.

## mjpeg_camera (머리 카메라)

카메라가 USB 로 보낸 JPEG 를 풀지 않고 그대로 낸다. `teleop_real.launch.py head_camera:=true` 가 이름공간 `head_camera` 로 띄운다.

| 항목 | 값 |
| --- | --- |
| 발행 | `image_raw/compressed` (sensor_msgs/CompressedImage, 카메라 JPEG 그대로, format `rgb8; jpeg compressed bgr8`). 녹화·웹(`type=ros_compressed`)이 받는다 |
| | `image_raw` (sensor_msgs/Image bgr8): **구독자가 있을 때만** 풀어서 낸다. 웹 `type=mjpeg`(기본)가 받는다 |
| QoS | reliable, 대기열 5 (web_video_server `ros_compressed` 가 reliable 로 구독한다) |
| 시각 | 프레임을 받은 때 (`usb_cam` 과 같다). camera_info 는 내지 않는다 (보정값도, 쓰는 곳도 없다) |
| 캡처 | OpenCV V4L2 (`python3-opencv`, Pi 에 4.6.0 있음). `CAP_PROP_CONVERT_RGB=0` 으로 카메라 버퍼를 그대로 받는다 |

파라미터: `video_device` (`/dev/head_camera`), `width` 640, `height` 480, `fps` 30, `frame_id` (`head_camera_optical_frame`).
장치를 못 열거나 MJPG 640×480 이 안 되거나, 1초 넘게 JPEG 를 못 받으면 오류를 남기고 종료 코드 1로 끝난다.
자동 초점·노출·화이트밸런스 끄기는 이 노드가 하지 않는다 (런치가 3초 뒤 `v4l2-ctl` 로 쓴다).

**왜 usb_cam 이 아닌가.** usb_cam 0.8.1 은 JPEG 를 풀어(`mjpeg2rgb`) Image 로 내고, 녹화·웹용 압축 토픽은
image_transport 가 다시 JPEG(품질 95)로 압축했다. 11/17 Pi 에서 usb_cam 한 코어의 23 %. 풀지 않는 `raw_mjpeg` 는
0.8.1 에서 깨져 있다 (upstream issue #346·#389, 고친 PR #378·#394 안 합쳐짐).

### 실물 시험 (Pi, 사람)

팔 런치가 꺼져 있을 때 배포하고 한다. 바뀌는 것은 머리 카메라 노드뿐이다.

1. 전 기준: 지금 런치(usb_cam)로 `teleop_real.launch.py camera:=true head_camera:=true` 를 띄우고 `top -o %CPU` 에서
   `usb_cam_node_exe` 값을 적는다 (11/17: 23 %). 조종 화면은 닫은 채로 한 번, 연 채로 한 번
2. 배포 뒤 같은 런치. 창에 `/dev/head_camera 열림: MJPG 640x480 30 fps → /head_camera/image_raw/compressed (JPEG 그대로)` 가 뜨는지
3. `ros2 topic hz /head_camera/image_raw/compressed` 가 30 근처, `ros2 topic bw /head_camera/image_raw/compressed` 를 적는다
   (C920 자체 JPEG 라 품질 95 로 다시 압축하던 전보다 작을 수도, 클 수도 있다)
4. `ros2 topic info /head_camera/image_raw` 에 구독자가 0 이면 `top` 의 `mjpeg_camera.py` 가 1 의 usb_cam 보다 낮은지 (조종 화면 닫음)
5. 브라우저에서 `http://<Pi>:8080/stream?topic=/head_camera/image_raw&type=ros_compressed` (풀지 않음) 와
   `...&type=mjpeg` (이때만 `image_raw` 를 풀어서 냄) 둘 다 영상이 나오는지, 색이 바뀌지 않았는지 (파랑·빨강 뒤바뀜)
6. `v4l2-ctl -d /dev/head_camera -l | grep -E "auto|exposure|focus|white|brightness"` 가 런치의 `HEAD_CAMERA_CONTROLS` 값인지
7. 시험 녹화 1개 → `convert.py --act-v1 --cameras wrist head --include-failures` 로 변환해 머리 영상이 나오고
   `head_gap_max_ms`·`head_vs_main_max_ms` 가 전과 비슷한지
8. 카메라 USB 를 뽑으면 1초 뒤 `JPEG 를 못 받음 ... 장치 이름 규칙·연결 확인` 오류와 함께 노드가 끝나는지

결과는 아래에 날짜와 함께 적는다.

## 테스트

```bash
make check   # robot/src/mm_drivers/test: LiDAR 패킷 틀, 조각 잇기·체크섬·잘못된 길이, 2D 변환(D2 앞 4바이트·범위), 가장 가까운 점
             # + MCU 프레임·메시지 (messages.yaml 테스트 벡터, 생성 파일이 최신인지), 오도메트리·시각·명령 변환
             # + mjpeg_core: JPEG 시작·끝 확인(끝 채움 자르기), 파라미터, FOURCC, 풀린 영상 칸, 1초 끊김 판단
```

PC 스모크 시험 (11/16, ROS Humble, `fake_base_mcu.py`): 펌웨어 정보·DISABLED·설정 ACK → ENABLE → 0.2 m/s 2초 → `/odom/wheel` x 0.491 m
(2초 + 명령 끊김 판단 0.5초), TF 같음 → Ctrl-C 에 `0 명령과 DISABLE 보냄` (0.2초 안에 끝남).
`slam.launch.py odom:=wheel lidar:=false` 가 base_bridge 를 같이 띄우고 `config/base.yaml` 의 `mcu.cmd_timeout` 을 보냄.

PC 스모크 시험 (11/13, ROS Humble, 가짜 센서 = pty): 장치 정보 → 2D 모드 → `/scan` 14.9 Hz,
가장 가까운 점 +30.0° 0.500 m (가짜 센서에 둔 값), 체크섬이 틀린 패킷 1개 경고.
Ctrl-C·SIGTERM 에 정지 명령을 보냄, 연결이 끊기면 종료 코드 1, 포트가 없으면 바로 종료 코드 1,
센서가 답하지 않으면 3초 뒤 경고하고 2D 모드를 요청, 그 뒤 3초마다 오류 로그와 함께 다시 요청.

## 나중에 확인할 것

| 항목 | 지금 | 확인 |
| --- | --- | --- |
| 가까운 쪽 사각 | D2 사양 하한 0.1 m. 0.15 m 는 잡힘 (11/16) | 장애물 회피(Nav2) 때 0.1 m 안쪽 사각을 차체 외곽·팽창 반경으로 메운다 |
| 지연 48 ms | 고정값. D2 패킷 앞 시각값은 실물 44 ms | SLAM 에서 제자리 회전 때 지도가 번지면 패킷 시각값을 쓰는 것을 검토한다 |
| 장착 위치 | CAD 값 (`lidar_x` 0.1425 m, `lidar_h` 0.1535 m = D2 몸통 중심 ≈ 거리 측정 원점) 에서 팔 위치와 함께 모델에 들어감 | 실물에서 줄자로 한 번 확인한다 |
| 시뮬레이션 | Gazebo·Isaac 의 LiDAR 는 D1 (0.2~8 m, 눕힌 상자 모양) | 시뮬레이션 쪽에서 D2 로 맞출지 정한다 |
| 프레임 이름 | 모델의 `lidar_link` 를 쓴다 (CAD 내보내기도 같다) | `Docs/spec/frames.md` 는 `laser_link` (⏳) 로 적혀 있다. 어느 쪽으로 맞출지 확인 중 |
