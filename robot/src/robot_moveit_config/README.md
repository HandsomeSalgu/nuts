# robot_moveit_config

모바일 매니퓰레이터의 MoveIt 2 설정. 로봇 모델은 [robot_description](../robot_description/README.md)을 그대로 쓰고, 여기에는 MoveIt에만 필요한 파일만 둔다.
도달성·배치 충돌 사전 검증(FR-24, -129·-130)의 기반이다.

MoveIt Setup Assistant(화면 필요)는 쓰지 않았다. 집 시뮬레이터 노트북은 화면을 띄우면 과열되므로 설정 파일을 직접 작성하고, 충돌 무시 쌍은 `scripts/plan_check.py collision-matrix`로 만들었다.

## 구성

| 파일 | 내용 |
| --- | --- |
| `config/mobile_manipulator.urdf.xacro` | `robot_description`의 전체 모델 + ros2_control 모의 하드웨어 (Gazebo 하드웨어로 실행: `robot_gazebo/launch/moveit_gazebo.launch.py`) |
| `config/mobile_manipulator.srdf` | 계획 그룹, 이름 자세, 엔드이펙터, 충돌 무시 쌍 |
| `config/kinematics.yaml` | 팔 IK: `pick_ik` (아래 참고) |
| `config/joint_limits.yaml` | 계획용 속도·가속도 제한 (⚠️ 가정값) |
| `config/ros2_controllers.yaml`, `config/moveit_controllers.yaml` | 팔·그리퍼 `JointTrajectoryController` |
| `launch/demo.launch.py` | 모의 하드웨어 + move_group (+ RViz / foxglove_bridge) |
| `launch/teleop_real.launch.py`, `config/mobile_manipulator_real.urdf.xacro`, `config/so101_real.ros2_control.xacro`, `config/ros2_controllers_real.yaml` | 실물 팔 조종 구성 (아래). 기본 mock, 실물 드라이버는 `hardware:=real_readonly`/`real` (-172) |
| `scripts/plan_check.py` | 계획+실행, IK, 충돌 행렬 확인 스크립트 |
| `scripts/reach_check.py`, `scripts/reach_demo.py` | 설비 도달성 판정과 시연 (-129) |
| `scripts/layout_check.py` | 설비 배치가 바뀌어도 충돌 판정이 맞는지 검증 (-130) |
| `scripts/ee_goal_server.py` | 엔드이펙터 목표 → IK → 팔 이동 액션 서버 `move_end_effector` |
| `scripts/ee_goal.py` | 위 액션을 명령줄에서 부르는 클라이언트 |
| `scripts/ee_servo_jog.py`, `scripts/ee_twist_to_joint.py`, `launch/servo.launch.py`, `config/servo.yaml` | 실시간 조종: 키를 누르는 동안 TCP 속도를 흘려 MoveIt Servo 로 움직인다 (아래) |
| `scripts/ee_jog.py` | 키보드(w/s, a/d, r/f)로 TCP 를 ±x·±y·±z 한 칸씩 옮기며 위 액션을 시험 |

### 계획 그룹

| 그룹 | 내용 | 이름 자세 |
| --- | --- | --- |
| `arm` | 체인 `arm_base_link` → `gripper_frame_link` (관절 5개) | `home` (관절 모두 0) |
| `gripper` | 관절 `gripper` | `open` (1.0 rad, ⚠️ 가정), `close` (0) |

- 기준 프레임은 모델 루트 `base_footprint`. 차체 이동은 Nav2 몫이라 가상 관절을 두지 않았다.
- 기본 엔드이펙터는 툴체인저(`ee:=so101_toolchanger`, 서보 5개, 5번 롤 혼에 결합부 + 도구 머리 + 끝 공구, -160·-80). 끝 공구 기본값은 PH2 십자 비트(`tool:=phillips_ph2`, 11/17, 도구 머리 끝에서 58 mm 나옴, -206)이고 TCP `gripper_frame_link`는 비트 끝(혼 바깥면에서 132.1 mm)이다. `tool:=hex_socket_8mm`이면 소켓 축 위 작업점(소켓 입구에서 7 mm 안쪽, 116.1 mm). 기본 그리퍼(`so101_gripper`)와 링크·관절 이름이 같아 SRDF·제어기를 같이 쓴다. 6번 관절(`gripper`)은 실물에 없는 빈 관절이다.

### IK: pick_ik

SO-101 팔은 관절이 5개라 임의의 위치와 자세(6자유도)를 다 맞출 수 없다. KDL은 자세까지 정확히 맞춰야 해서 실패가 잦으므로 `pick_ik`를 쓴다 (자세 가중치 0.5).
도달성 판정(-129)에서는 위치 오차와 자세 오차를 따로 본다.

### 충돌 무시 쌍

`plan_check.py collision-matrix`로 무작위 자세 5000개를 샘플링해서 만들었다 (Setup Assistant와 같은 방식).

- **Adjacent**: 관절로 바로 이어진 링크
- **Default**: 관절 0 자세에서 이미 닿는 쌍 (그리퍼 서보–움직이는 죠, 고정 죠–손목)
- **Never**: 샘플 내내 안 닿은 쌍 중 **차체 고정 링크끼리, 팔 링크끼리만**. 팔 링크와 차체·바퀴·거치대 사이는 샘플에서 안 닿았어도 계속 검사한다 (배치 검증용).

링크 형상이나 장착 위치(`arm_x` 등)가 바뀌면 다시 돌려서 갱신한다.

## 실행

ROS 2 Jazzy 기준. 필요한 패키지:

```bash
sudo apt install ros-jazzy-moveit ros-jazzy-pick-ik ros-jazzy-ros2-control ros-jazzy-ros2-controllers
```

```bash
cd robot && colcon build --symlink-install --packages-select robot_description robot_moveit_config
source install/setup.bash

ros2 launch robot_moveit_config demo.launch.py                 # RViz 포함
ros2 launch robot_moveit_config demo.launch.py rviz:=false     # 화면 없이
ros2 launch robot_moveit_config demo.launch.py rviz:=false foxglove:=true   # Lichtblick 원격 확인 (:8765)

# 다른 터미널에서
ros2 run robot_moveit_config plan_check.py plan                # 이름 자세 + 무작위 자세 5개 계획+실행
ros2 run robot_moveit_config plan_check.py ik -n 200           # FK로 만든 TCP 자세를 IK로 되풀기
ros2 run robot_moveit_config plan_check.py collision-matrix --srdf src/robot_moveit_config/config/mobile_manipulator.srdf
```

- 다시 띄우기 전에 이전 실행의 노드가 남아 있지 않은지 확인한다. 같은 이름의 노드가 남아 있으면 실행 단계에서 `Action client not connected to action server: arm_controller/follow_joint_trajectory`로 실패한다.
- `No 3D sensor plugin(s) defined for octomap updates` 오류는 3D 센서를 아직 안 붙여서 나오는 것으로, 동작에는 영향이 없다.

## 검증 결과 (2026-10-28, 집 시뮬레이터 노트북)

| 항목 | 결과 |
| --- | --- |
| move_group·컨트롤러 3개 기동 | ✅ |
| 계획+실행 (`home`, 그리퍼 열기/닫기, 무작위 자세 5개, `home` 복귀) | ✅ 9/9 |
| IK 되풀기 (무작위 자기충돌 없는 자세 200개) | ✅ 200/200, TCP 위치 오차 중앙값 0.64 mm, 최대 1.00 mm (시드 2개) |
| CPU 온도 (k10temp Tctl, 터보 부스트 끔) | 최고 41°C. 부스트를 켜면 충돌 행렬 샘플링 중 81°C까지 오르므로 MoveIt 작업은 부스트를 끄고 한다 |

- IK 제한 시간(`kinematics_solver_timeout`)이 0.05 s일 때 부스트를 끈 노트북에서 200개 중 7개가 시간 초과로 실패했다. 0.2 s로 늘려 해결했다.
  IK 실패가 곧 "도달 불가"는 아니므로, 도달성 판정(-129)에서는 시간 초과와 실제 도달 불가를 구분해야 한다.

## 설비 도달성 검증 (FR-24)

`scripts/reach_check.py`: 공장 월드(`robot_description/worlds/factory.sdf`)의 정차 구역 안에서 정차 자세를 바꿔 가며, 그 자리에서 팔이 설비 체결 지점에 닿는지 판정한다.

```bash
ros2 launch robot_moveit_config demo.launch.py rviz:=false
ros2 run robot_moveit_config reach_check.py --csv /tmp/reach.csv      # 전체 약 9분 (부스트 끔)
ros2 run robot_moveit_config reach_check.py --station 2 --yaw 0 --no-plan   # 빠른 확인
```

### 판정 방법

| 단계 | 내용 |
| --- | --- |
| 정차 자세 | 구역(0.4 × 0.4 m) 안 0.1 m 격자 25곳 × 정차 방향 -10° / 0° / +10° (방향 오차 ±10°는 가정값) |
| 장애물 | 월드의 고정 물체 전부(모든 설비·벽)와 바닥. 판정 중인 설비의 체결 대상은 닿아야 하므로 제외 (-130에서 확대, 아래 참고) |
| 정차 불가 | 차체가 설비와 겹치면 정차 자체가 불가 |
| 팔 자세 | TCP(`gripper_frame_link`)를 체결 지점에, TCP z축(접근 방향)을 설비 정면에 맞추는 관절값을 수치 최적화로 구한다. pick_ik는 "접근 축만 맞추기"를 목표로 줄 수 없어서 직접 푼다. FK는 시작할 때 MoveIt `/compute_fk`와 0.1 mm 이내로 일치하는지 확인한다 |
| 도달 | 위치 오차 ≤ 2 mm, 접근 방향 오차 ≤ 10° (10/28 결정), 충돌 없음, MoveIt 경로 계획 성공 (요구사항 미결 2 결정) |
| 보완 | 그리퍼 턱이 설비에 닿으면 손목 roll을 바꾼 해로 다시 본다. 경로 계획은 OMPL이 무작위라 3번까지 다시 시도한다 |
| 재조정 | 차체가 제자리(구동축 중심)에서 최대 ±45° 회전할 수 있다고 보고 다시 판정 |

### 결과 (2026-10-28, 기본 그리퍼, 임시 공장 월드)

| 설비 | 체결 대상 | 그대로 | 재조정(제자리 회전) |
| --- | --- | --- | --- |
| station_1 | 볼트 머리 (앞면에서 3 mm 돌출) | 0 / 75 | 0 / 75 |
| station_2 | 너트 | 6 / 75 | 22 / 75 |
| station_3 | 스위치 | 6 / 75 | 22 / 75 |

정차 방향 0°, station_2 (station_3도 같음). 행은 설비에서 먼 쪽부터, `dx`는 구역 중심(설비 앞면에서 0.35 m) 기준.

```
                 그대로                 재조정
dy:          -0.2 -0.1  0 +0.1 +0.2    -0.2 -0.1  0 +0.1 +0.2
dx -0.20      x    a    O   a    x       x    O   O   O    x
dx -0.10      a    a    O   a    a       a    O   O   O    a
dx +0.00      a    a    a   a    a       a    O   a   O    a
dx +0.10      a    a    a   a    a       a    a   a   a    a
dx +0.20      #    #    #   #    #       #    #   #   #    #
O 도달  x 위치 못 미침  a 접근 방향 > 10°  # 차체가 설비와 겹침
```

### 해석

1. **팔이 5축이라 좌우 오차에 약하다.** 접근 방향이 어깨 회전축을 지나는 수직면 안으로 묶여서, 차체가 좌우로 0.1 m 어긋나면 접근 방향이 약 16° 틀어진다. 팔만으로는 보정할 수 없다.
   정차 그대로라면 좌우로 거의 정확히(구역 중앙 열) 서야 한다.
2. **제자리 회전 재조정으로 좌우 ±0.1 m까지 흡수된다.** 다만 어깨 회전축이 구동축보다 0.119 m 앞에 있어서, 회전으로 옮길 수 있는 좌우 거리는 0.119 × sin(회전각)뿐이다.
   좌우 0.1 m를 완전히 맞추려면 57°가 필요해서 45° 한계에 걸린다 (남는 접근 방향 오차 4~10°). 0.2 m는 회전으로 안 되고 다시 주행해야 한다.
3. **지금 정차 구역은 설비에 너무 가깝다.** 접근 방향이 맞는 거리는 체결 지점이 `base_footprint` 앞 약 0.44~0.54 m일 때다.
   구역 중심(0.34 m)은 손목(`wrist_flex`) 하한에 걸려 10.9°로 탈락하고, 설비 쪽 절반은 팔을 접어도 수평 접근이 안 된다.
   권장 정차 거리는 **설비 앞면에서 0.45~0.55 m** (지금 구역보다 0.1~0.2 m 뒤). 월드 값은 모두 임의값이라 모형 설비(-60) 확정 후 다시 정한다.
4. **볼트(station_1)는 기본 그리퍼로는 불가.** 볼트 머리가 앞면에서 3 mm만 튀어나와 있어 TCP를 맞추면 고정 턱·움직이는 턱이 설비 앞면에 닿는다. 손목 roll을 바꿔도 같다.
   드라이버 엔드이펙터(-54)의 작용점(`<ee>_tcp`)이 정해지면 다시 판정한다.
5. 정차 방향 ±10°는 결과에 거의 영향이 없다 (어깨 회전으로 흡수).

가정·한계: 정차 구역·설비·체결 지점 위치는 임시 월드 값, 접근 방향 허용 10°, 차체 회전 한계 ±45°, 경로 계획 시작 자세는 관절 0(팔을 앞으로 뻗은 자세).

### 시연 (Lichtblick)

`scripts/reach_demo.py`: 판정 사례를 모의 하드웨어로 실제로 움직여 보여 준다.

```bash
ros2 launch robot_moveit_config demo.launch.py rviz:=false foxglove:=true
ros2 run robot_moveit_config reach_demo.py --loop            # 도달·실패·재조정 사례 6개 반복
ros2 run robot_moveit_config reach_demo.py --touch 3 --loop  # 원점에서 주행 → 스위치 접근·닿기·누르기 → 복귀
```

- Lichtblick: `ws://<시뮬 PC>:8765`, 3D 패널 Display frame = `world`.
  패널 설정(왼쪽 `Panel` 탭 → Topics)에서 `/reach_world`(공장 월드), `/reach_markers`(체결 지점·접근 방향·결과 문구)를 켠다.
- 차체 위치(`world → base_footprint`)는 `/tf` 20 Hz로 보낸다. `/tf_static`으로 덮어쓰면 Lichtblick이 처음 값에 고정한다.
- 주행은 TF로 차체를 옮기는 애니메이션이다 (물리 주행은 Gazebo + Nav2, -131).
- 팔 동작: 단계별 TCP 목표(위치 + 접근 방향) → 직접 푼 IK로 관절 5개 → MoveIt이 관절 공간에서 충돌 없는 경로 계획 → 모의 하드웨어 실행.
  관절 공간 계획이라 접근·누르기 구간에서 TCP가 직선으로 움직인다는 보장은 없다 (직선이 필요하면 `compute_cartesian_path` / Pilz LIN).
- 스위치 누르기: 충돌 없이 더 누를 수 있는 깊이가 **1 mm**뿐이었다 (5 mm면 그리퍼 턱이 설비 앞면에 닿음). 실제 누르기에는 누름용 엔드이펙터나 더 돌출된 스위치가 필요하다 (-54, -60).

### 다음 단계 (129 범위 밖)

- **끝점 명령 인터페이스:** 외부에서 끝점 목표(위치 + 접근 방향)만 주면 IK·경로 계획·실행을 하는 노드. `reach_check.py`의 IK·충돌 검사·계획 코드를 재사용할 수 있다.
  5축이라 명령은 6자유도 자세가 아니라 "위치 + 접근 방향 + 허용 오차" 형식이 맞다. 명령 인터페이스는 -68·-70 관련 (범위 미정).
- **MoveIt 궤적 → Gazebo 팔 구동 연결 (-136):** `robot_gazebo/launch/moveit_gazebo.launch.py`로 해결. 같은 제어기·move_group에 하드웨어만 mock 대신 Gazebo(gz_ros2_control)를 끼운다. 실기는 같은 자리에 서보 버스 드라이버가 들어간다.
- 엔드이펙터(-54)·모형 설비(-60)가 확정되면 `reach_check.py`로 다시 판정한다.

## 설비 배치 충돌 검증 (FR-24)

설비 위치가 바뀌어도 충돌 판정이 맞는지 확인한다. `scripts/layout_check.py`가 MoveIt(FCL)의 판정을 **따로 계산한 기준값**과 비교한다.
기준값은 로봇 충돌 형상(URDF의 box·원기둥·구·볼록 껍질 STL)과 설비 형상을 꼭짓점 집합으로 만들고, 두 볼록 형상의 민코프스키 차로 겹침 깊이와 "밀었을 때 처음 닿는 거리"를 구한 것이다.

```bash
ros2 launch robot_moveit_config demo.launch.py rviz:=false
ros2 run robot_moveit_config layout_check.py all --csv /tmp/layout     # 약 8분 (부스트 끔)
ros2 run robot_moveit_config layout_check.py onset --station 2         # A만, 1분
ros2 run robot_moveit_config layout_check.py neighbor --own-only       # B를 130 이전 동작으로
```

| 검사 | 방법 | 통과 기준 |
| --- | --- | --- |
| A. 접촉 시작 거리 | 설비를 1.2 m 밖에서 로봇 쪽으로 민다. 정면(설비 회전 0°/30°/60°), 왼쪽, 오른쪽 × 높이 0 / 0.12 m × 팔 자세 4개(관절 0, 체결 자세, 무작위 2) × 설비 3개 = 120가지. MoveIt은 10 mm 간격으로 훑은 뒤 이분 탐색 | 기준값과 차이 ≤ 1 mm |
| B. 이웃 설비 | 판정 중인 설비 옆(정차 자세 기준 앞뒤 -0.25~+0.45 m, 좌우 0.15~0.45 m, 임의 회전)에 다른 설비를 둔다. 40회 | "도달"이라 한 팔 자세가 기준값으로 어디에도 안 겹치고, "정차 불가"는 실제로 차체가 겹친 경우일 것 |
| C. 통째 이동 | 설비와 정차 구역을 같이 ±0.3 m, ±30° 옮긴다. 설비당 3회 | 정차 격자 25칸의 판정이 원래 배치와 같을 것 |

### 결과 (2026-10-29, 집 시뮬레이터 노트북, CPU 최고 48°C)

| 검사 | 결과 |
| --- | --- |
| A. 접촉 시작 거리 | ✅ 120/120, 차이 최대 **0.02 mm** |
| B. 이웃 설비 (수정 후) | ✅ 놓침 0, 거짓 충돌 0 (도달 30, 정차 불가 10). 경계 16건은 모두 체결 자세에서 그리퍼 턱이 자기 설비 앞면과 0.21 mm 떨어진 경우 |
| B. 이웃 설비 (130 이전 동작, `--own-only`) | ❌ 40회 중 **12회 놓침**: 차체가 이웃 설비에 최대 92 mm 파고든 11회, 팔이 20.6 mm 파고든 1회를 모두 "도달"로 판정 |
| C. 통째 이동 | ✅ 9회 모두 25칸 판정 일치 (설비 2·3은 도달 칸 2개 포함) |
| `reach_check.py` 전체 재실행 | 위 -129 결과표와 같음 (station_2·3 그대로 6/75, 재조정 22/75) |

### 고친 것

1. **장애물 범위:** `reach_check.py`가 판정 중인 설비의 본체·센서만 장애물로 넣고 있었다. 설비끼리 1 m씩 떨어진 지금 월드에서는 문제가 없었지만, 배치를 바꾸면 이웃 설비·벽과의 충돌을 놓친다(위 B의 12회).
   이제 월드의 고정 물체 전부를 넣는다. 판정 중인 설비의 체결 대상만 뺀다(닿아야 하므로). 이웃 설비의 체결 대상은 넣는다.
2. **형상 종류:** box만 읽고 원기둥·구는 말없이 빠졌다. 이제 box·원기둥·구를 읽고, 그 밖의 형상(메시 등)은 경고를 출력한다.
3. **LiDAR 위치 (-77 회귀):** 가상 LiDAR(`lidar_x` 0.175 m)가 팔 `shoulder_link`와 10 mm 겹쳐, 팔이 **모든 자세에서 자기충돌**로 판정되고 있었다(-77 이후 도달 0).
   어깨 회전 전 범위에서 안 겹치도록 0.195 m로 옮겼다 (가정값, [robot_description README](../robot_description/README.md) LiDAR 절).

### 한계

- 기준값의 원기둥·구는 꼭짓점 근사라 0.05 mm 안쪽의 오차가 있다. 경계(±0.5 mm)는 판정하지 않는다.
- B는 마지막 팔 자세만 본다. 경로 중간의 충돌은 MoveIt 경로 계획에 맡긴다 (A에서 같은 충돌 판정이 1 mm 안으로 맞는 것을 확인했다).
- 설비 형상이 메시(STL)로 바뀌면 `reach_check.py`가 읽지 못한다(경고가 나옴). 모형 설비(-60)가 메시면 그때 추가한다.
## 엔드이펙터 목표 액션

외부에서는 TCP(`gripper_frame_link`) 목표 위치와 접근 방향(TCP z축)만 보내고, 관절값은 서버가 구한다. 액션 정의는 `mm_interfaces/action/MoveEndEffector`.

```
목표(프레임, 위치 m, 접근 방향) → 검증 → IK(reach_check.solve, 위치 + 접근 방향) → 충돌 판정
  → MoveIt 계획·실행(속도 배율) → /joint_states FK 로 실제 오차 확인 → 결과 코드·사유·오차
```

```bash
ros2 run robot_moveit_config ee_goal_server.py            # move_group 이 떠 있는 상태에서
ros2 run robot_moveit_config ee_goal.py 0.391 0 0.223 --approach 0.9 0 -0.43
ros2 run robot_moveit_config ee_jog.py --step 0.02       # 키보드 조그 (접근 방향 기울기 유지, 방위각만 따라 돎)
```

- 결과 코드: `SUCCESS`, `INVALID_GOAL`(프레임 변환 실패·0 벡터·범위 밖), `UNREACHABLE`(허용 오차 안의 IK 해 없음), `IN_COLLISION`(해가 모두 충돌), `PLAN_FAILED`, `EXECUTION_FAILED`(실행 실패·실행 뒤 허용 오차 밖), `CANCELED`. 앞의 넷은 팔을 움직이지 않는다.
- 기본값: 위치 허용 2 mm, 접근 방향 허용 10°, 속도 배율 0.3. 한 번에 목표 하나만 받는다.
- **5축 한계:** 접근 방향은 베이스 회전축을 지나는 수직면 안에만 둘 수 있다. 옆으로 비킨 점에 정면 수평 접근을 주면 위치는 맞아도 방향이 벗어나 `UNREACHABLE`로 거절한다 (예: (0.30, 0.05, 0.18)에 +x 접근 → 방향 29°).
- **취소는 실행 전(IK·충돌 판정)까지만** 받는다. 움직이는 중 정지는 정지 로직이라 사람이 정한다.
- 충돌은 MoveIt planning scene 에 있는 것만 본다 (지금은 로봇 자신). 설비를 장애물로 넣는 일은 남아 있다.
- rosbridge(`ws://<VM>:9090`)로도 부를 수 있다: `op: send_action_goal`, `action: /move_end_effector`, `action_type: mm_interfaces/action/MoveEndEffector`.

10/30 Isaac Sim(GCP)에서 확인:

| 목표 | 결과 | 시간 | 실제 오차 |
| --- | --- | --- | --- |
| FK 로 만든 도달 가능 점 4개 + 복귀 1개 | SUCCESS 5/5 | 4~7 s | 위치 0.5~0.7 mm, 방향 0.1° |
| `odom` 프레임으로 준 같은 점 (TF 변환) | SUCCESS | — | 0.4 mm, 0.1° |
| (1.0, 0, 0.3) 너무 멂 | UNREACHABLE | 0.6 s | 가장 가까운 해 443 mm |
| 접근 방향 0 벡터 | INVALID_GOAL | 0.0 s | — |
| 이 PC → Tailscale → rosbridge 호출 | SUCCESS, 피드백 ik → plan_execute → verify | — | 0.2 mm, 0.0° |

### 실물 팔 조종 구성 (실물 드라이버 -172)

시뮬과 같은 조종 페이지·Servo·관절 목표 입구·녹화기를 실물 팔 제어기에 붙인다. 기본은 mock 하드웨어로 PC 에서 경로를 확인한다.

```bash
ros2 launch robot_moveit_config teleop_real.launch.py              # rosbridge 9090, 녹화 source real
ros2 launch robot_moveit_config teleop_real.launch.py camera:=true # 손목 카메라 D405 (녹화 + web_video_server 8080)
ros2 launch robot_moveit_config teleop_real.launch.py camera:=true camera_driver:=false  # 영상을 다른 노드가 낼 때
ros2 launch robot_moveit_config teleop_real.launch.py camera:=true touch:=true  # 손목 영상 터치 이동 (-68): 깊이 켜고 touch_target (mm_teleop README)
ros2 launch robot_moveit_config teleop_real.launch.py mount:=vehicle            # 팔을 차체에 단 뒤: 베이스 아래까지, 차체·LiDAR 금지 상자 (mm_teleop README 질문 24)
ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real_readonly  # RPi: 실물 읽기만 (토크 안 켬)
ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real           # RPi: 실물 조종 (아래 '사람이 정할 것' 뒤에). 토크는 첫 세션 시작 때 켜짐
```

| `hardware:=` | 플러그인 | 제어기 | `/teleop/mode` |
| --- | --- | --- | --- |
| `mock_components/GenericSystem` (기본, `mock` 도 됨) | mock | 3개 | `real:mock` |
| `real_readonly` | `so101_hardware/SO101SystemHardware`, read_only (버스에 쓰기 없음) | `joint_state_broadcaster` 만 | `real:readonly` |
| `real` | 같은 드라이버. ⚠️ `input:=joint`(기본)는 토크 없이 띄우고 첫 세션 시작 때 켠다 (-207, `mm_teleop` README 질문 27). `input:=tcp` 는 launch 때 켬 | 3개 (`input:=joint` 는 `arm_controller`·`wrench_controller` 를 꺼 둔 채 띄움) | `real` |

실물 인자: `port:=/dev/servo_bus` (Pi 의 udev 규칙이 만드는 고정 이름, `robot/rpi/README.md` '장치 이름 고정'), `calibration_file:=` (비우면 `robot/install` 옆의 `robot/config/arm_calibration.yaml`). 드라이버 설명은 `robot/src/so101_hardware/README.md`.

| 항목 | 시뮬 (Isaac) | 실물 구성 |
| --- | --- | --- |
| 하드웨어 | Isaac ros2_control | `so101_real.ros2_control.xacro`: 서보 5개. mock 또는 `so101_hardware` (-172) |
| 관절 1~4 | `arm_controller` (위치) | `arm_controller` (위치) |
| 5번 (렌치) | `arm_controller` 에 포함 | `wrench_controller`: 회전 모드라 속도 명령 JTC. 위치 목표를 PID 로 따라가고, 목표가 끊기면 마지막 목표에서 멈춘다 |
| 5번 범위 | SO-101 원래 범위 (약 ±157°) | ±20바퀴 (±125.7 rad, `spindle_turns`, ⚠️ 가정값). 목표는 조종 페이지 조이기·풀기만 (Servo 출력에서 뺌) |
| 손목 영상 | Isaac `/wrist/color/image_raw` | `camera:=true`: realsense2_camera(D405) 색 640×480 30fps → `/wrist/color/image_raw`, 녹화는 `/wrist/color/image_raw/compressed`(JPEG) |
| 손목 깊이 (-68) | 없음 | `touch:=true`: 깊이 848×480 30fps 를 색 영상에 맞춰 `/wrist/aligned_depth_to_color/image_raw`(640×480). 녹화하지 않는다. `mm_teleop` `touch_target` 이 쓴다 |
| 머리 영상 (-194) | 없음 | `head_camera:=true`: `mm_drivers` `mjpeg_camera` 가 C920 JPEG 640×480 30fps 를 풀지 않고 `/head_camera/image_raw/compressed` 로 낸다(-207, usb_cam 대신). 녹화는 이 토픽. `/head_camera/image_raw`(bgr8)는 구독자가 있을 때만 (웹 mjpeg 형식) |
| 6번 (gripper), 바퀴 | 있음 | 없음. Placeholders(mock)가 상태 0 만 낸다 (Servo 가 로봇 상태를 다 알게) |
| 조종 페이지 표시 | `/teleop/mode` = `sim` | `real:mock`, `real:readonly`, `real`. 화면 위 표시 + 조종 전 확인 |

- **`hardware:=real` 전에 사람이 정할 것**: 명령 끊김 정지 시간(`servo.yaml incoming_command_timeout` 실기 값), 실물 경로 속도/범위 제한(드라이버 파라미터, `so101_real.ros2_control.xacro` 의 '⚠️ 사람 확인' 값: act_run_trial.py 값을 옮긴 초안), 5번 PID 이득(`ros2_controllers_real.yaml`, 지금 mock 임시값), 제어 주기(`update_rate` 50 Hz 가정). 5번 회전 모드(165)가 안 돼 있으면 드라이버가 시작을 거부한다.
- 드라이버(-172)가 하는 것: 관절 1~4 위치 명령, 5번 속도 명령, 모두 위치/속도 상태 [rad]. 5번 위치 상태는 여러 바퀴를 이어 붙인 값.
- **5번 범위를 continuous 로 하지 않는 이유:** Jazzy JTC 는 URDF 가 continuous 인 관절을 목표까지 짧은 쪽으로 감는다(끄는 파라미터 없음). 목표가 반 바퀴 넘게 앞서면 거꾸로 돈다. 11/04 mock 에서 +4 rad 목표에 −2.28 rad 돌았다. 볼트가 꽉 조여 모터가 멈춘 채 조이기를 누르고 있으면 실물에서도 생긴다. 그래서 넓은 revolute 로 둔다. 바퀴 수는 작업 한 번의 바퀴 수(M5 피치 0.8 mm × 너트 이동 거리) × 다시 켜기 전까지의 작업 수를 덮게 정한다. 넘으면 끝에서 멈춘다.
- 측정값이 이미 범위 밖이면 관절 목표 입구가 그 자리보다 더 밖으로만 못 가게 한다. 끝값으로 잘라 안쪽으로 끌어당기면 렌치가 거꾸로 돌기 때문이다 (`joint_target_core.py apply`).
- 남은 것: 모터가 멈춘 동안 목표가 앞서간 만큼, 버튼을 뗀 뒤에도 렌치가 마저 돈다. 목표가 측정값보다 얼마까지 앞설 수 있게 할지는 실물 경로 동작 제한이라 담당자가 정한다.
- 손목 카메라: realsense 이름 `wrist` → frame_id `wrist_color_optical_frame`. realsense TF 는 끄고 URDF `wrist_camera_optical_frame` 에 정적 TF(항등)로 붙인다. 깊이·점구름·정렬은 끈다(-82 는 색 영상만). 압축 영상은 realsense 의 image_transport 가 낸다(`image_transport_plugins` 필요). 원본 녹화는 약 27 MB/s, 압축은 mock 확인에서 약 0.22 MB/s.
- move_group 은 Servo 의 planning scene 주인으로만 띄운다. `moveit_controllers.yaml`은 시뮬 5축 기준이라 실물 구성에서 계획 실행은 하지 않는다.
- mock 시작 자세(관절 모두 0)는 Servo 가 "충돌에 가까움, 감속" 상태다 (시뮬 시작 자세와 같은 문제, 아래).

11/03 VM 에서 mock 으로 확인 (rosbridge 로 조종 페이지와 같은 메시지): `/teleop/mode` `real:mock`, TCP 위(+z) 1.5 s → 관절 2~4 이동, 렌치 목표 −1.0 rad → `wrist_roll` −1.000, 녹화 시작·종료(source real, 291 메시지), `hardware:=` 다른 값 거부.

11/04 VM mock 확인 (5번 범위·Servo 롤 제외·카메라):

| 확인 | 결과 |
| --- | --- |
| 렌치 30 Hz 조금씩 3바퀴(18.85 rad) | 측정 18.850, 잘림 없음 |
| 18.85 rad 에서 TCP +z 1.5 s | 관절 2~4 이동, `wrist_roll` 18.850 그대로. Servo 출력 160개 중 `wrist_roll` 0개 |
| 한 번에 +4 rad (반 바퀴보다 큼) | 22.850 까지 앞으로 (continuous 였을 때는 16.566 으로 거꾸로) |
| 한 번에 200 rad | 125.664(상한)에서 멈춤, 역회전 0 |
| 상한에서 +1 / −1 목표 | 125.664 그대로 / 124.664 |
| 가짜 영상(640×480 30 Hz) + 압축, `camera:=true camera_driver:=false` 녹화 8.9 s | 압축 영상 262장(약 29.4 fps), 2.0 MB. `convert.py --source real` → LeRobot 로드 (179 프레임, 영상 3×480×640, 주축 −246°) |
| `camera:=true` (장치 없음) | realsense2_camera 4.58.4 노드 `wrist` 실행, "No RealSense devices were found!" 로 장치 대기, 정적 TF 발행 |
| 시뮬 회귀 (Isaac 조종, ws73 위에 이 mm_connectivity) | go_ready, TCP +z(Servo 출력 325개 중 `wrist_roll` 0개), 조이기 1 s −1.500, −10 rad 목표는 −2.744 에서 잘림 |

### 실시간 조종 (MoveIt Servo)

목표 위치 액션(위)은 "어디로 가라"를 한 번 보내고 결과를 받는다. 실시간 조종은 "지금 이쪽으로"를 계속 보낸다: 누르고 있는 동안 100 Hz 로 TCP 속도를 보내고, 손을 떼면 멈춘다.

```bash
ros2 launch robot_moveit_config servo.launch.py     # move_group·arm_controller 가 떠 있는 상태에서
ros2 run robot_moveit_config ee_servo_jog.py        # w/s 앞뒤, a/d 좌우, r/f 위아래, +/- 속도
```

```
ee_servo_jog.py ─/ee_servo/twist (TwistStamped, m/s)→ ee_twist_to_joint.py ─/servo_node/delta_joint_cmds (JointJog, rad/s)→
  MoveIt Servo (관절 조그 모드: 명령 끊김 정지, 관절 한계, 충돌 근접 감속, 가속 제한) ─JointTrajectory→ arm_controller
```

- **MoveIt Servo 의 직교 좌표(twist) 모드는 6축 미만 팔을 지원하지 않는다.** 특이점 판정이 특이값 6개를 가정해(`common.cpp` `velocityScalingFactorForSingularity`의 `dims = 6`) 5축 팔에서는 기준값을 올려도 늘 "특이점 비상 정지"가 났다 (10/30: 6축 조건수 39.9, 위치만 3.0). 그래서 TCP 속도는 `ee_twist_to_joint.py`가 위치 3 + 접근 기울기 1 을 맞추는 감쇠 최소제곱으로 관절 속도로 바꾸고, Servo 는 관절 조그 모드로 쓴다. 멈추는 동작은 모두 Servo 가 맡고 변환 노드에는 정지 로직이 없다.
- **⚠️ 사람이 정한 값 (시뮬 시험용, 실기 값은 따로):** 명령 끊김 정지 `incoming_command_timeout` 0.1 s, 특이점 기준 50/100 (관절 조그 모드에서는 안 쓰임).
- 터미널은 누름·뗌을 알려 주지 않아, 키 반복이 오는 동안만 보낸다 (첫 입력 뒤 0.6 s, 이후 반복 간격 0.12 s 안).

10/30 Isaac Sim 에서 확인 (30 mm/s 로 1 s 보내고 3 s 뒤 측정):

| 방향 | 변환 노드가 낸 관절 속도로 계산한 TCP 속도 | 실제 이동 |
| --- | --- | --- |
| +x / −x | 27.8 / −27.1 mm/s | 17.9 / −25.9 mm |
| +z / −z | 28.8 / −28.4 mm/s | 25.1 / −27.1 mm |
| +y / −y | 29.9 / −29.9 mm/s | 27.2 / −11.1 mm |

- 변환 노드는 관절 한계에서 0.15 rad 안으로 들어온 관절이 한계 쪽으로 더 가려 하면 그 관절을 빼고 다시 풀며, 관절이 모자라면 접근 기울기보다 위치를 먼저 맞춘다. 처음에는 한계를 몰라서 Servo 가 그 관절만 세우는 동안 나머지가 계산대로 움직여, TCP 가 엉뚱하게 가다가 팔이 접혀 자기 충돌(아래팔-어깨)로 멈췄다 (10/30 사용자 제보).
- **남은 문제 (10/30 4 s 연속 밀기 시험):** ① 작업 공간 끝(팔이 다 펴짐)에서는 명령 방향으로 더 못 가 옆으로 샌다 (+x 82 mm 갈 때 옆으로 153 mm). ② 팔꿈치를 1.5 rad 넘게 접는 쪽은 관절 한계 안이어도 아래팔-어깨가 닿는다. Servo 충돌 검사가 10 Hz 라 감속이 늦어 닿은 뒤 비상 정지했다. 충돌 정지 뒤에는 MoveIt 계획도 거부되어 시뮬에서는 Isaac 을 다시 띄워 되돌린다.
- 시작 자세 근처는 LiDAR·어깨와 가까워 Servo 가 계속 "충돌에 가까움, 감속" 상태다 (−y 가 덜 간 이유). 충돌 판정으로 비상 정지한 뒤에는 MoveIt 계획도 시작 자세 충돌로 거부되어, 시뮬에서는 Isaac 을 다시 띄워 되돌렸다. LiDAR 위치 수정 뒤 다시 본다.

