# robot_description

모바일 매니퓰레이터의 URDF/xacro, 메쉬, 월드, RViz 실행 파일. Gazebo · MoveIt 2 · RViz가 이 모델 하나를 같이 쓴다.
Gazebo 플러그인과 실행 파일은 [robot_gazebo](../robot_gazebo/README.md)에 따로 둔다 (실기에 Gazebo 패키지가 설치되지 않게).
프레임·이름 규칙과 간소화 기준은 #109, 시뮬레이터 결정은 [Docs/SIMULATOR.md](../../../Docs/SIMULATOR.md)를 따른다.

## 현재 범위 (진행 중)

| 구성 | 상태 |
| --- | --- |
| 전체 모델 (`urdf/robot.urdf.xacro`) | ✅ 차체 + 팔 + 도구 거치대 |
| SO-ARM101 팔 (`urdf/so101_arm.xacro`) | ✅ 공식 URDF 기반, `base_link` → `arm_base_link` |
| 차체 (`urdf/base.xacro`, `urdf/base_collision.xacro`) | ✅ 실물 CAD 형상. 질량·관성은 ⚠️ 계산값 |
| 도구 거치대 (`urdf/tool_rack.xacro`) | ✅ 임시 프리미티브, 슬롯 2개 |
| 팔 단독 테스트 모델 (`urdf/so101_arm_standalone.urdf.xacro`) | ✅ world에 고정 |
| 임시 공장 월드 (`worlds/factory.sdf`) | ✅ 설비 3대(볼트·시연 모형 설비·스위치), 도구 2개, 정차 구역 표시. `station_2`만 실물 조립 모델 치수(180° 돌려 끝 지지대가 로봇 쪽, 체결 대상은 꼭대기 볼트로 위에서 아래로 접근, 본체 링크 겉모양은 `a201:usd`), 나머지는 임의값. 체결 대상 링크(`*_target_link`)의 +x가 공구 접근 방향. Gazebo와 MoveIt 도달성 검사가 같이 읽는다 |
| 엔드이펙터 분리 (`ee_mount_link`, `urdf/ee/so101_gripper.xacro`) | ✅ #109 이름안대로 작성 (⚠️ Robot SW 담당과 이름 합의 전), xacro 인자 `ee` (기본 `so101_toolchanger`: 실물 툴체인저 v1, 서보 5개, 5번 롤 혼에 결합부 + 도구 머리 + 끝 공구, HW 팩 메쉬 `meshes/visual/ee/toolchanger_v1/`, -80. 끝 공구는 인자 `tool`: 기본 `phillips_ph2` PH2 십자 비트(11/17 실물, 도구 머리 구멍에 중간쯤 끼워져 58 mm 나옴, TCP = 비트 끝 132.1 mm, -206), `hex_socket_8mm` 8 mm 육각 소켓(TCP = 소켓 작업점 116.1 mm). `so101_gripper`: SO-101 기본 그리퍼) |
| 5번 렌치 범위 (`spindle_turns`) | xacro 인자. 0(기본)이면 SO-101 원래 범위, 0 보다 크면 ±이 바퀴 수. 실물 조종 구성 20(⚠️ 가정값, `robot_moveit_config/config/mobile_manipulator_real.urdf.xacro`), 시뮬·모의 모델 1(±2π, Isaac 위치 목표 한계, -79). continuous 는 JTC 가 짧은 쪽으로 감아 거꾸로 돌 수 있어 쓰지 않는다 |
| 센서 (`urdf/sensors.xacro`) | 🟡 LiDAR(`lidar_link`), 손목 카메라 D405(`wrist_camera_mount` 마운트 STL → `wrist_camera`, `wrist_camera_optical_frame`). 장착 위치는 모두 ⚠️ 가정 (LiDAR는 아래, 손목 카메라는 `robot.urdf.xacro` 주석). 머리 카메라 C920은 아직 |

### 차체 치수

Fusion `MM 차체 배치`에서 내보낸 전체 모델(mm_robot, 2026-11-13)의 값이다.
이전의 상자 모형(310 × 210 × 110 mm, 10/21 러프 합의와 가정값)을 대신한다.

| 항목 | 값 | 근거 |
| --- | --- | --- |
| 충돌 형상 외곽 (base_link 기준) | 앞 155 mm, 뒤 178 mm, 왼쪽 143 mm, 오른쪽 130 mm, 위 371 mm (카메라 마스트) | CAD |
| 바퀴 반지름, 좌우 간격, 폭 | 33.75 mm, 247 mm, 27 mm | CAD |
| 구동축 위치 | `base_link` 원점. 앞뒤 볼 캐스터(반지름 12.5 mm)는 ±130 mm | CAD |
| 바닥 간격 | 약 14 mm (충돌 상자 아랫면) | CAD |
| 상판 윗면 (`deck_link`) | `base_link` 위 94.64 mm (바닥에서 128.4 mm) | CAD |
| 팔 장착 위치 | `deck_link`에서 뒤쪽 13.96 mm (`arm_x` -0.01396) | 팔 베이스 메쉬를 CAD 부품에 정합 |
| 질량·무게중심 | 차체 3.62 kg (구동축 뒤 24 mm, 위 56 mm), 바퀴 0.075 kg | ⚠️ 부품 부피 × 가정 밀도 |

- 치수는 `base.xacro` 맨 위의 `base_*` property 에 있다. 충돌 상자 86개는 `base_collision.xacro`에 따로 두었다.
  차체가 바뀌면 다시 내보낸 모델에서 통째로 바꾼다.
- 바퀴 간격·반지름을 바꾸면 같은 값을 쓰는 곳도 함께 바꾼다:
  `robot_gazebo/urdf/base.gazebo.xacro`(차동 구동), `robot_isaac/isaac/isaac_moveit.py`, `robot_isaac/isaac/wheel_odom.py`.
- 형상 없는 프레임을 더했다: `imu_link`(BNO055 자리), `tool_setter_link`(툴 세터 자리),
  `front_camera_link` → `front_camera_optical_frame`(마스트 위 C920, 22° 숙임. 받은 모델의 이름은 `head_camera_link`이고
  `Docs/spec/frames.md` 이름으로 바꿨다).
- ⚠️ 도구 거치대(`tool_rack.xacro`)는 임시 상자 그대로다. 실물 차체에는 그 자리에 전장·마스트가 있어 겹친다.
  거치대를 어디에 둘지 정해지면 고친다 (-55).

### LiDAR

| 항목 | 값 | 근거 |
| --- | --- | --- |
| 모델 | CygLiDAR D2 | 11/16 확정 (`mm_drivers/d2_driver`) |
| 형상 | 37.4 × 37.4 × 24.5 mm 상자, 28 g | 차체 CAD 모델(mm_robot) 그대로 |
| 스캔 평면 높이 | 바닥에서 0.1535 m (`lidar_h`) | CAD |
| 앞뒤 위치 | 구동축에서 앞쪽 0.1425 m (`lidar_x`), 좌우 중앙, 수평 | CAD |

- 이전 가정값(앞 0.195 m, 높이 0.15 m)은 팔이 앞쪽 80 mm 에 있을 때 `shoulder_link`와 안 겹치게 고른 값이었다.
  팔이 94 mm 뒤로 갔으므로 그 제약은 없어졌다.
- 위치는 `robot.urdf.xacro`의 xacro 인자다. 바꾸면 MoveIt SRDF의 `lidar_link` 충돌 제외 목록이 맞는지도 확인한다.
- ⚠️ 시뮬 센서 사양은 `robot_isaac`·`robot_gazebo`가 아직 D1 값으로 흉내 낸다. 시야(정면 120°, 0.75° 간격)는 `d2_driver`와 같고 거리 범위만 다르다 (시뮬 0.2~8 m, 실물 D2 0.1~10 m).

## 실행

ROS 2 Jazzy 기준.

```bash
cd robot && colcon build --symlink-install --packages-select robot_description
source install/setup.bash

ros2 launch robot_description display.launch.py      # RViz + 관절 슬라이더 (model:=arm 이면 팔 단독)
```

Gazebo 실행은 [robot_gazebo](../robot_gazebo/README.md#실행).

## 메쉬

| 폴더 | 내용 |
| --- | --- |
| `meshes/visual/so101/` | 공식 SO-ARM100 저장소의 SO101 STL (보이는 모양) |
| `meshes/visual/base_mm/` | 실물 차체 STL 5개: 차체, 출력 부품, 전장, 좌우 바퀴 (보이는 모양, 단위 m). Fusion `MM 차체 배치`에서 내보냄 |
| `meshes/visual/equipment/demo_equipment.usdz` | 시연 모형 설비 겉모양 (Isaac 전용, `factory.sdf` station_2 의 `a201:usd`). 조립 모델 `설비.usdz`(11/16)를 설비 좌표 m 로 돌려 다시 묶음 |
| `meshes/visual/equipment/bolt_m4_pan_ph2.usdc` | 체결 볼트 겉모양 (Isaac 전용, station_2 체결 대상 링크의 `a201:usd`). M4 냄비머리 PH2 십자 볼트 25 mm 근사 모델 (머리 지름 8·높이 3.1, 홈 위 지름 4.4·폭 1.3·깊이 2.0 mm). 링크 좌표 m: 원점 = 안착한 머리 중심, +x = 공구 접근 방향(아래) |
| `meshes/visual/ee/toolchanger_v1/phillips_bit_ph2.stl` | PH2 십자 비트 겉모양 (툴체인저 `tool:=phillips_ph2`). 1/4" 육각 몸통·목 Ø5·PH2 끝(날개 기울기 26.5°)의 근사 모델. 도구 좌표 mm: z 66.6 ~ 끝 132.1 (도구 머리 끝 74.1 에서 58 mm 나옴, 구멍 안 7.5 mm 는 가정), 날개가 x·y 축 (-206) |
| `meshes/collision/so101/` | 충돌 판정용. 링크별 볼록 껍질(`*_hull.stl`, 메쉬당 200면 이하)과 그리퍼 턱 볼록 조각(`*_partNN.stl`, CoACD 턱마다 12조각) |

- 원본 STL을 충돌 형상으로 쓰면 Gazebo가 CPU를 100% 쓰고 과열된다. 원본 CAD 메쉬를 충돌 형상으로 쓰지 않는다.
- 충돌 메쉬는 원본을 0.8mm 이내로 감싸며, 원본과의 비교 결과는 #107 덧글에 있다.
- 메쉬 단위는 m (공식 STL 그대로).

## 출처

SO-ARM101 URDF와 visual 메쉬: [TheRobotStudio/SO-ARM100](https://github.com/TheRobotStudio/SO-ARM100) (`Simulation/SO101/so101_new_calib.urdf`), Apache-2.0.
