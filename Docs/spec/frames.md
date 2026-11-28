# 좌표계·프레임 이름 규격

> **상태: 초안 v0.1** (2026-10-22, 김민우) · 근거  v1·v1.1
>
> 로봇·설비·도구의 좌표 프레임(TF) 이름과 원점의 기준 문서다. 시뮬레이터, MoveIt, 로봇 코드, 서버, 데이터 녹화가 모두 이 이름을 쓴다.
> 구현과 이 문서가 다르면 코드를 임의로 맞추지 말고, 이 문서를 고치는 MR을 먼저 올린다.
>
> 이 이름을 쓰는 코드가 아직 없으므로 시뮬레이션 담당이 정해서 공지한다. 바꾸고 싶으면 MR로 제안한다.
> 미결 사항은 [7. 결정 필요](#7-결정-필요)에 모았다.

## 목차

1. [범위](#1-범위)
2. [기본 규칙](#2-기본-규칙)
3. [프레임 트리](#3-프레임-트리)
4. [이름과 원점](#4-이름과-원점)
5. [엔드이펙터 교체](#5-엔드이펙터-교체)
6. [서버 ID와의 대응](#6-서버-id와의-대응)
7. [결정 필요](#7-결정-필요)
8. [변경 이력](#8-변경-이력)

---

## 1. 범위

| 포함 | 제외 (다른 곳에서 정한다) |
| --- | --- |
| 프레임 이름, 부모–자식 관계, 원점 위치 | 실제 치수·장착 위치 값 — 모델 파일(`robot/src/robot_description`)의 인자 |
| 관절 이름 | 관절 게인·제어 방식 |
| 설비·거치대·엔드이펙터 프레임 이름 규칙 | 서버 메시지 형식 — [robot-server-protocol.md](robot-server-protocol.md) |

## 2. 기본 규칙

- **좌표축**은 ROS 표준(REP-103)을 따른다. x 전방, y 좌측, z 위. 카메라 `_optical_frame`만 z 전방, x 오른쪽, y 아래.
- **이동 로봇 프레임**은 ROS 표준(REP-105)을 따른다. `map → odom → base_footprint → base_link`. Nav2·SLAM이 기본값으로 이 이름을 쓴다.
- **단위**는 SI(m, rad).
- **이름**은 소문자 snake_case. 링크는 `_link`, 관절은 `_joint`로 끝난다. 단, SO-101 공식 관절 이름은 그대로 둔다(아래).
- **실물과 가상은 같은 이름**을 쓴다. `sim_` 같은 접두사를 붙이지 않는다.
- **SO-101 공식 이름 유지**: 관절 `shoulder_pan`, `shoulder_lift`, `elbow_flex`, `wrist_flex`, `wrist_roll`, `gripper`와 팔 링크 이름은 공식 URDF 그대로다. LeRobot/ACT 데이터 키와 같아야 하기 때문이다.
  - **예외 1개**: 공식 `base_link` → `arm_base_link`. 차체 `base_link`와 이름이 겹치기 때문이다.

## 3. 프레임 트리

현재 모델(`robot/src/robot_description/urdf/robot.urdf.xacro`) 기준이다. ⏳는 아직 모델에 없는 프레임이다.

```
map
├── odom
│   └── base_footprint                  # base_link를 바닥에 투영한 점
│       └── base_link                   # 두 구동바퀴 축의 중점
│           ├── left_wheel_link   (관절 left_wheel_joint, 회전)
│           ├── right_wheel_link  (관절 right_wheel_joint, 회전)
│           ├── caster_front_link, caster_rear_link
│           ├── laser_link                          ⏳ 위치 미정 (-62)
│           ├── front_camera_link → front_camera_optical_frame   ⏳ C920, 위치 미정 (-52)
│           └── deck_link               # 상판 윗면 중심
│               ├── ee_rack_body_link → ee_rack_link
│               │   ├── ee_slot_1_link  # 엔드이펙터 반납·장착 칸
│               │   └── ee_slot_2_link
│               └── arm_base_link       # 팔과 차체 접합면 (공식 base_link)
│                   └── shoulder_link → upper_arm_link → lower_arm_link → wrist_link
│                       └── gripper_link            # wrist_roll 회전부 = 그리퍼 서보
│                           ├── wrist_camera_link → wrist_camera_optical_frame   ⏳ D405
│                           └── ee_mount_link       # 엔드이펙터 장착 기준면
│                               └── <ee>_link       # 엔드이펙터 본체
│                                   ├── <ee>_jaw_link (관절 gripper, 있으면)
│                                   └── <ee>_tcp     # 작용점
└── station_<n>_link                    # 설비 바닥면 중심
    ├── station_<n>_target_link         # 체결 대상
    ├── station_<n>_marker_link         # 위치 보정 마커 (-70)
    └── station_<n>_vibration_sensor_link
```

기본 그리퍼(`ee:=so101_gripper`)는 공식 이름을 유지해서 다음과 같다.

| 규칙상 이름 | 기본 그리퍼 실제 이름 |
| --- | --- |
| `<ee>_link` | `so101_gripper_link` (고정 죠) |
| `<ee>_jaw_link` | `moving_jaw_so101_v1_link` (움직이는 죠) |
| `<ee>_tcp` | `gripper_frame_link` |

## 4. 이름과 원점

| 이름 | 원점 | 상태 |
| --- | --- | --- |
| `base_footprint` | `base_link`의 바닥 투영 | ✅ |
| `base_link` | 두 구동바퀴 축의 중점 | ✅ 이름 확정 (ROS 표준), 위치는 ⚠️ 임시 차체 기준 |
| `deck_link` | 상판 윗면 중심 | ✅ 위치 ⚠️ 임시 차체 기준 |
| `arm_base_link` | 팔 받침대 바닥면 (공식 `base_link` 원점). 어깨 회전축보다 38.8 mm 뒤 | ✅ 이름 적용, 장착 위치 ⚠️ 가정값 (상판 중심에서 앞 80 mm, 모델 인자 `arm_x`) |
| `gripper_link` | 공식 원점 (그리퍼 서보) | ✅ |
| `ee_mount_link` | `gripper_link`와 같은 위치 (오프셋 0). 공식 메쉬가 이 프레임 기준 | ✅ |
| `<ee>_tcp` | 엔드이펙터별 작용점 | 기본 그리퍼만 ✅ (`gripper_frame_link`), 나머지 ⏳ (-54) |
| `ee_rack_link`, `ee_slot_<n>_link` | 거치대 기준점, 칸별 반납·장착 위치 | ✅ 이름 적용, 형상·위치 ⚠️ 임시 (-55) |
| `station_<n>_link` 등 | 설비 바닥면 중심 | ✅ 이름 적용 (임시 공장 월드), 형상·위치 ⚠️ 임시 (-60) |

- **팔 받침대(`arm_base_link`) 충돌 형상은 유지한다** (10/22 결정). 공식 모델에는 없지만, 거치대·설비와의 충돌 검사에 쓰려고 볼록 껍질 4개를 넣었다. 차체와 맞닿는 부분은 MoveIt SRDF에서 인접 링크로 검사를 끈다 (-78).
- ⚠️ 표시 값은 실측 후 바꾼다. 위치는 모델 인자만 고치면 되고, 다른 코드는 TF로 받아 가므로 영향이 없다.
- 실측으로 보정하는 변환(-80): `map → station_<n>_link`, `base_link → arm_base_link`, `gripper_link → wrist_camera_link`, `ee_mount_link → <ee>_tcp`. 값은 코드에 직접 쓰지 않고 `config/calibration.yaml`로 분리한다 (⏳).

## 5. 엔드이펙터 교체

- 그리퍼 서보와 관절 6개는 팔에 남는다. 엔드이펙터는 `ee_mount_link` 아래만 바뀐다.
- 엔드이펙터 하나 = `robot/src/robot_description/urdf/ee/<이름>.xacro` 파일 하나. 매크로 이름은 `ee_<이름>`, 인자는 `parent`.
- 모델에서 고르는 방법: `xacro robot.urdf.xacro ee:=<이름>` (기본 `so101_gripper`).
- 교체 동작 시뮬레이션(-69)은 `ee_mount_link` ↔ `ee_slot_<n>_link`를 고정 관절로 붙였다 떼는 방식으로 한다.

## 6. 서버 ID와의 대응

[robot-server-protocol.md](robot-server-protocol.md)의 값과 프레임 이름이 다르다. 로봇 쪽에서 변환한다.

| 서버 값 | 프레임·파일 이름 | 비고 |
| --- | --- | --- |
| `equipment_id` (예: `eq-01`) | `station_1_link` | 번호 대응 규칙은 [F-2](#7-결정-필요) |
| `target_id` (예: `bolt-1`) | `station_<n>_target_link` | 설비마다 체결 대상이 여러 개면 [F-2](#7-결정-필요) |
| `tool`: `GRIPPER` | `ee:=so101_gripper` | |
| `tool`: `SCREWDRIVER` | `ee:=screwdriver` | ⏳ 모델 없음 (-54) |
| `tool`: `TORQUE_WRENCH` | `ee:=torque_wrench` | ⏳ 모델 없음 (-54) |

## 7. 결정 필요

| ID | 내용 | 관련 | 추천안 |
| --- | --- | --- | --- |
| F-1 | 기본 그리퍼 작용점 이름. 공식 `gripper_frame_link` 유지 vs 규칙대로 `so101_gripper_tcp` | -54, -79 | 공식 이름 유지 (LeRobot 호환). 다른 엔드이펙터만 `<ee>_tcp` |
| F-2 | 설비 번호 대응. `eq-01` ↔ `station_1`처럼 번호만 맞출지, 프레임도 `station_eq_01`처럼 서버 ID를 그대로 쓸지. 체결 대상이 여러 개일 때 `target_id`(`bolt-1`) ↔ 프레임 이름 | -93, -60 | 번호만 맞추고(`eq-0N` ↔ `station_N`), 체결 대상은 `station_<n>_<target_id>_link` (`-`는 `_`로) |
| F-3 | 팔 장착 위치·높이 (`arm_x` 등) | -110, 하드웨어 | 실물 차체 조립 후 실측 |

## 8. 변경 이력

| 버전 | 날짜 | 내용 |
| --- | --- | --- |
| v0.1 | 2026-10-22 | 초안. -109 v1·v1.1의 TF 트리·네이밍·원점 기준을 현재 모델 기준으로 정리 |
