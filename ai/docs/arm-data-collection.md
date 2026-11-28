# 팔 구성과 ACT 데이터 수집 방식

우리 팔 구성에서 ACT가 맡는 범위와, 팔 1대로 시연 데이터를 모으는 방법의 후보를 정리한다.
데이터 규격(키 이름, 단위, 카메라 설정)은 #82에서 확정하고, 확정되면 `Docs/spec/` 으로 옮긴다.

마지막 확인: 2026-11-11

## 1. 팔 구성 (2026-10-27 팀 확인)

| 항목 | 내용 |
| --- | --- |
| 팔 | SO-101 **1대**. 리더 팔 없음 |
| 서보 | STS3215 C018 (12V, 감속비 1/345) **5개** (ID 1~5) |
| 그리퍼 | 떼어 냄 (ID 6 서보는 예비) |
| 5번 `wrist_roll` | **주축 전용**. 연속 회전 모드로 고정하고 드라이버 헤드(비트)를 돌린다 |
| 손목 카메라 | RealSense D405 1대, 4번 관절 링크에 고정 |
| 머리 카메라 | Logitech C920 1대, 차체에 고정 (2026-11-13 장착) |

| ID | LeRobot 관절 이름 | 우리 팔 | ACT 입출력 |
| --- | --- | --- | --- |
| 1 | `shoulder_pan` | 있음 | 포함 |
| 2 | `shoulder_lift` | 있음 | 포함 |
| 3 | `elbow_flex` | 있음 | 포함 |
| 4 | `wrist_flex` | 있음 | 포함 |
| 5 | `wrist_roll` | 있음 (주축) | **제외** |
| 6 | `gripper` | 없음 | 없음 |

근거: `Docs/hardware_docs/docs/hardware-architecture.md` 개정 E (2026-10-22), `components-list.md`.

> 팀 문서 확인 필요: `Docs/spec/frames.md` 와 `Docs/END_EFFECTOR_PLAN.md` 는 아직 관절 6개(그리퍼 포함)와 6번 모터 툴체인저 기준이다.

## 2. ACT가 맡는 범위

```
ACT: 비트를 볼트 머리에 맞추는 접근/정렬 (관절 1~4)
  → 주축 스킬: 정한 회전수만큼 조이기 (5번 관절, ACT 밖)
    → 결과 확인
```

- ACT의 `observation.state` 와 `action` 은 관절 1~4의 위치 **4개**다.
- 입력 영상은 손목 D405 RGB 1대다 (640x480 30fps). depth 는 v2 에서 녹화하지 않는다 (색 영상만).
- 2026-11-13 변경 (ACT v2): 입력 영상을 손목 D405 + 머리 C920(차체 고정) 2대로 한다. 둘 다 640×480 30fps,
  데이터셋 키는 `observation.images.wrist`, `observation.images.head`. 시작 자세에서 손목 영상에 볼트가 안 보여도
  머리 카메라가 볼트 위치를 보여 준다. 녹화는 `teleop_real.launch.py camera:=true head_camera:=true`, 변환은
  `convert.py --cameras wrist head`.
- 주축은 연속 회전이라 위치 값이 의미가 없어서 ACT에서 뺀다. 회전수, 속도, 정지 조건은 하드웨어 담당이 정한다.
- ~~2026-11-04 변경 (v2 시험): 주축까지 관절 5개를 넣어 학습해 본다.~~
  2026-11-11 되돌림 (서진주, 이승민): **ACT 는 관절 1~4 만** 학습한다. ACT 는 렌치 끝을 대상 나사의 수직 위까지
  가져가는 일만 하고, 조이기는 그 뒤 주축 스킬(별도 코드, 5번 스텝 모드 드라이버 필요)이 한다.
  이유: 영상이 필요한 것은 접근/정렬 단계이고, 주축은 정한 양만큼 돌리면 된다. 스텝 모드 드라이버를 기다리지 않고 수집할 수 있다.

### 이 결정으로 생기는 일

| 항목 | 내용 | 담당 |
| --- | --- | --- |
| 로봇 클래스 | LeRobot `so101_follower` 는 모터 6개(ID 6 `gripper` 포함)를 고정으로 정의해서 그대로 쓸 수 없다 (`src/lerobot/robots/so_follower/so_follower.py`). 모터 5개를 연결하고 1~4번만 관측/action으로 내보내는 클래스가 필요하다 | 하드웨어/ROS (모터 제어 영역) |
| 주축 스킬 | 회전수, 속도, 정지 조건 | 하드웨어 |
| ACT → 주축 넘김 조건 | 정렬이 끝났다는 판단 기준 (에피소드 끝, 툴 세터, 카메라 등). `execute_skill` 설계(FR-18, D5)와 연결 | 팀 협의 |
| 데이터 규격 | 관절 4개 이름/순서/단위, `observation.images.wrist` 해상도/fps, depth 저장 방식 | AI |

## 3. 데이터 수집 방식 (미정)

**상태: 미정.** 팀 결정 전까지 후보만 정리한다. 팔이 1대라서 LeRobot 기본 방식(`lerobot-record --teleop.type=so101_leader`, 리더 팔로 팔로워를 실시간 조종)은 그대로 쓸 수 없다.

ACT가 배우는 것은 '이 장면이 보이면 이렇게 움직인다'이다. 그래서 어떤 방식이든 아래 조건을 지켜야 학습에 쓸 수 있다.

- 물체(볼트) 위치를 바꿔 가며 녹화한다. 위치와 상관없이 같은 경로만 반복하면 ACT가 카메라를 보지 않고 동작을 외운다.
- 영상, 관절 값, action이 같은 시각으로 맞아야 한다 (30 fps 기준).
- 녹화 때와 실행 때 카메라 구성(대수, 이름, 위치, 해상도)이 같아야 한다.
- action은 관절 1~4의 위치로 저장한다. 손끝 좌표로 조종하더라도 저장은 관절 값으로 한다.

### 후보

| 안 | 이름 | 하는 법 |
| --- | --- | --- |
| A | 손으로 기록 → 재생하며 녹화 | 토크를 끄고 사람이 팔을 손으로 움직이며 관절 값만 기록한다. 토크를 켜고 그 기록을 재생하면서 카메라와 관절을 LeRobot 데이터셋으로 녹화한다 |
| B | 휴대폰/게임패드 + IK | 휴대폰이나 게임패드로 손끝 위치를 조종하면 IK(역기구학)가 관절 값으로 바꿔 팔을 움직인다. 그 상태로 녹화한다. LeRobot 예제: `examples/phone_to_so100/` |
| C | 리더 팔 제작/구매 | 3D 프린팅 + 서보로 리더 팔을 만들거나 키트를 산다. 관절 1~4만 있으면 된다. 공식 방식(`so101_leader`)과 같은 구조로 녹화한다 (REQUIREMENTS 미결 5의 원래 1순위) |
| D | 손으로 움직이며 바로 녹화 | A에서 재생 단계를 뺀다. 토크를 끄고 손으로 움직이는 동안 카메라와 관절을 함께 녹화하고, 다음 프레임의 관절 값을 action으로 쓴다 |
| E | 화면 조종 (디지털 리더) | 노트북 화면의 슬라이더나 3D 모델로 관절 1~4 목표 값을 조종한다 (REQUIREMENTS 미결 5의 2순위 '리더 암을 디지털 모델로, 콘솔로 구현') |
| F | 키보드로 관절 조종 | 키 하나에 관절 하나씩 배정해 각도를 조금씩 올리고 내린다. LeRobot에 관절 단위 키보드 조종은 없어서 조종 장치 클래스를 새로 만든다 |
| G | 시뮬레이터 데이터 | Gazebo에서 팔과 카메라를 시뮬레이션하고 그 안에서 조종하거나 자동으로 시연을 만든다. 실물 데이터에 더하는 용도 (우선순위 미정) |

### 비교

| 항목 | A | B | C | D | E | F | G |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 실시간 조종 | 아니오 (기록 후 재생) | 예 | 예 | 예 (사람이 직접) | 예 | 예 | 경우에 따라 |
| 새 라이브러리/장비 | 없음 | `placo`, 휴대폰 앱 | 서보 4개, 어댑터, 출력물 | 없음 | GUI 라이브러리 가능성 | 없음 (`pynput` 은 LeRobot 기본 의존성) | Gazebo 카메라/렌더링 구성 |
| 필요한 모델 | 없음 | 우리 팔 URDF | 없음 | 없음 | 3D 조종이면 URDF | 없음 | 우리 팔 URDF, 물체 모델 |
| 직접 만들 코드 | 기록, 재생/녹화 스크립트 | LeRobot 예제 수정 | 리더 클래스 (공식 클래스 수정) | 녹화 스크립트 | 조종 UI + 조종 장치 클래스 | 조종 장치 클래스 | 시뮬레이터 연동, 자동 시연 |
| 정밀 정렬 조종 | 쉬움 (손으로 직접) | 어려움 (4관절이라 IK 근사) | 쉬움 | 쉬움 | 보통 (관절을 하나씩) | 어려움 (관절을 하나씩, 느림) | 해당 없음 |
| 동작 자연스러움 | 좋음 | 보통 (휴대폰 떨림) | 좋음 | 좋음 | 딱딱함 | 딱딱함 | 자동이면 일정함 |
| 영상에 사람 손 | 안 나옴 | 안 나옴 | 안 나옴 | **나올 수 있음** | 안 나옴 | 안 나옴 | 없음 |
| 시간/비용 | 적음 | 보통 | **큼** (구매, 제작) | 가장 적음 | 보통 | 적음 | 큼 |

### 후보별 확인할 위험

| 안 | 위험 |
| --- | --- |
| A, D | 서보 감속비가 1/345라 토크를 끄고 손으로 움직이기 뻑뻑할 수 있다 |
| A | 재생할 때 기록한 위치를 얼마나 정확히 따라가는지. 기록과 재생 사이에 물체가 움직이면 영상과 동작이 어긋난다 |
| B | IK가 관절 4개 팔에서 안정적으로 풀리는지 (휴대폰은 6방향 자세를 보낸다). 휴대폰 연결 지연. 공식 SO-101 URDF는 6관절이라 우리 팔 URDF가 필요하다 |
| C | 부품 구매와 제작 일정. 리더와 팔로워의 관절 범위를 맞추는 캘리브레이션 |
| D | 손이나 팔뚝이 손목 카메라에 찍히면 실행할 때와 영상이 달라진다. 토크가 꺼진 상태라 action이 '명령'이 아니라 '측정한 위치'다 |
| E, F | 관절을 하나씩 움직여서 시연이 느리고 부자연스럽다. 시연 수십 번을 모으는 데 시간이 오래 걸린다 |
| G | 시뮬레이터 영상과 실물 영상의 차이 (SIMULATOR.md: Gazebo는 렌더링/접촉 충실도 한계). 실물 데이터 없이 시뮬레이터 데이터만으로는 부족하다 |

### 어느 안이든 공통

- 모터 5개용 로봇 클래스가 필요하다 (2장). 하드웨어/ROS 담당.
- 토크 끄기/켜기, 모터에 위치를 보내는 부분, 정지 처리는 사람이 작성한다. 프로젝트 규칙상 AI가 단독으로 작성하지 않는다.
- AI는 녹화 데이터를 LeRobot 데이터셋 형식으로 저장하는 부분, 데이터 규격, 녹화 결과 검증을 맡는다.

### 결정 전에 팔로 먼저 해 볼 시험

팔이 조립되면 아래를 먼저 해 보고, 결과를 이 문서에 적은 뒤 결정한다.

1. 토크를 끈 상태에서 손으로 관절 1~4를 무리 없이 움직일 수 있는가 (A, D 가능 여부)
2. 기록한 관절 값을 재생했을 때 위치 오차 (같은 동작을 3번 재생해서 비교, A 가능 여부)
3. 손으로 움직일 때 손목 카메라에 손이 찍히는가 (D 가능 여부)

### 시험 결과

| 날짜 | 시험 | 결과 |
| --- | --- | --- |
| 2026-11-02 ~ 03 | D (카메라 없이, 관절 1~4) ACT v1 | 1번 시험: 움직일 수는 있지만 뻑뻑하고, 2, 3번은 팔 무게를 손으로 받쳐야 한다. 21 에피소드를 녹화해 학습한 ACT 가 팔에서 시연 동작을 재현했다 ([결과](../results/act-v1-hand-demo.md)). 다음 수집은 teleop 방식으로 찾는다 |

v1 에서 정한 것 (다음 버전에도 적용):

- RPi 는 관절 원시 값(0~4095)을 `.npz` 로만 기록하고, LeRobot 데이터셋 변환은 GPU 서버에서 한다 (RPi 의 LeRobot 은 `[feetech]` 만 설치).
  녹화 `robot/rpi/arm/record_hand_demo_trial.py`, 변환 `ai/scripts/convert_hand_demo.py`.
- 관절 값은 rad 로 저장한다 (보정 파일의 `raw_zero` 가 0 rad). action 은 다음 프레임의 관절 값이다.
- 시작 자세는 0 rad(`raw_zero`)로 맞춘다 (`robot/rpi/arm/watch_base_pose.py`). 녹화와 실행의 시작 자세가 다르면 모델이 엉뚱하게 움직인다.
- 끝 자세를 시연마다 통일한다. v1 은 손목을 굽힌 끝 자세와 편 끝 자세가 섞여, 시작 자세가 1° 남짓 달라도 모델이 고르는 쪽이 바뀌었다.

## 3-1. v2 수집 (2026-11-11 정함)

수집 방식은 **F(키보드 조종) 의 ROS 판**이다. 이승민님의 실물 teleop(`robot/src/mm_teleop`)으로
관절 조작 또는 끝단(TCP) 조작을 하고, 공용 녹화기(`recorder.py`)가 MCAP 으로 녹화한다. 토크가 켜진 채 조종하므로
action 은 '보낸 목표'(`/teleop/joint_target`)다. 영상에 사람 손이 나오지 않는다.

| 항목 | 정한 것 |
| --- | --- |
| 과제 | 시작 자세에서 출발해 **렌치 끝이 대상 나사의 수직 위**에 오면 끝. 나사 머리 위 약 1~2 cm, 닿지 않게 |
| 렌치 각도 | 렌치 축을 수직으로 (나사 축과 같게). TCP 조작의 기울기 키(`t/g`)로 맞춘다 |
| 나사 위치 | 실제 설비의 나사 3~5개(A, B, C...)를 번갈아 시연한다 (같은 경로만 외우지 않게). 설비 자리는 작업대에 테이프로 표시해 고정한다. 녹화 `notes` 에 `pos=A` 처럼 남긴다 |
| 시작 자세 | 매번 같은 자세 하나. 키보드 `h` 로 돌아간다 (`mm_teleop/nodes/keyboard_jog.py` `HOME_POSE`). 11/17 차체 위에서 조종으로 잡고 읽은 자세: pan -0.0123, lift -1.2548, elbow 0.925, wrist_flex 1.3039 rad (이전 11/16 자세 B: -0.0077, -1.66, 0.9189, 1.3131. lift -1.66 은 드라이버 하한 -1.660 때문). 나사 위치는 머리 카메라가 보여 준다 (손목 영상에는 안 보여도 된다) |
| 에피소드 수 | 첫 시험 20개 (위치마다 4~5개) |
| 관절, 단위 | 관절 1~4, rad. 변환 `robot/tools/dataset/convert.py --act-v1 --cameras wrist head` (녹화에는 5번도 들어가지만 변환에서 뺀다) |
| 영상 | 손목 D405 + 머리 C920 색 영상, 둘 다 640x480 30fps, 녹화는 JPEG 압축 토픽. 녹화 용량 약 5.7 MB/s (11/16 시험 녹화) |
| 성공 기준 | 렌치 끝과 나사 축의 수평 거리 (처음에는 위에서 눈/자로 확인). 기준 값은 첫 평가 때 정한다 |

순서 (RPi, 실물을 움직이므로 사람 둘: 조작자, 모터 배터리를 바로 뺄 수 있는 사람):

```bash
source ~/mm/current/robot/rpi/mm_env.sh
ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real camera:=true head_camera:=true mount:=vehicle   # 창 1
ros2 run mm_teleop teleop_keyboard.py                                               # 창 2. m 으로 TCP 조작
ros2 service call /recorder/start_episode mm_interfaces/srv/StartEpisode "{task: approach_bolt}"   # 창 3
ros2 service call /recorder/stop_episode mm_interfaces/srv/StopEpisode "{outcome: 0}"   # 끝 자세에서
```

- 녹화 전에 브라우저 영상(`http://<RPi>:8080/stream?topic=/wrist/color/image_raw`)으로 끝 자세에서 나사가 화면에 보이는지 확인한다.
- 실패한 시연은 `outcome` 을 실패로 멈춘다 (변환기는 기본으로 성공만 쓴다).
- 에피소드 폴더(`~/episodes/`)를 노트북이나 GPU 서버로 복사해 변환한다 (`robot/tools/dataset/README.md`).

남은 빈칸: 학습한 정책을 실물에서 돌리는 경로. v1 의 `robot/rpi/arm/act_run_trial.py` 는 카메라 없이 LeRobot 으로
서보 버스를 직접 잡는다. v2 는 정책 출력을 `/teleop/joint_target` 으로 보내 relay 와 드라이버의 제한을 그대로 거치게 한다
(실물을 움직이는 코드라 사람 검토).
2026-11-16 결정 (서진주): v2 추론은 GPU 서버(H200)에서 한다. 실행 스크립트가 RPi rosbridge(9090)에 붙어 영상 2장과
`/joint_states` 를 받고 `/teleop/joint_target` 을 보낸다 (조종 화면과 같은 경로). RPi 는 ROS 와 torch 가 다른 파이썬
환경이라 RPi 추론은 새 환경 설치가 필요해 버렸다. H200 -> RPi 22번 포트 연결 확인 (11/16).

## 3-2. v2 녹화 → 학습 → 실물 실행 (H200, 2026-11-17)

시연 20개를 다 찍기 전에 **시연 1개로 아래 1~7을 끝까지 한 번** 돌린다 (짧은 학습 2,000 step).
끝까지 통과하면 20개를 찍고 같은 순서를 본 학습(20,000 step)으로 다시 한다.

| 단계 | 어디서 | 스크립트 |
| --- | --- | --- |
| 녹화 | RPi | `recorder.py` (위 3-1) |
| 변환 | H200 | `robot/tools/dataset/convert.py --act-v1 --cameras wrist head` |
| 학습 | H200 | `ai/scripts/run_act_v2_train.sh` |
| 오프라인 재생 점검 | H200 | `ai/scripts/act_v2_offline_check.py` (로봇 없음) |
| 실물 실행 | H200 → RPi rosbridge | `ai/scripts/act_v2_rosbridge_trial.py` (기본 예측만, `--execute` 때만 보냄) |

GPU 서버는 SSH 가 없어서 코드는 JupyterLab 업로드로 넣는다 (`docs/compute-env.md`).

1. 코드 올리기 (노트북, 레포 루트): `ai/scripts` 와 `robot/tools/dataset` 을 각각 zip 으로 묶어 JupyterLab 에 올린다.
   서버 터미널에서 푼다.
   ```bash
   cd ~/ai && rm -rf scripts && python -m zipfile -e scripts.zip ~/ai/ && rm scripts.zip
   rm -rf ~/ai/dataset_tools && mkdir -p ~/ai/dataset_tools && python -m zipfile -e dataset.zip ~/ai/dataset_tools/ && rm dataset.zip
   ```
2. 환경 확인 (서버 터미널, 한 번만): 변환에 `mcap`, 실행에 `websocket-client` 가 필요하다.
   ```bash
   conda activate lerobot
   python -c "import mcap, mcap_ros2, websocket; print('ok')"
   ```
   없으면 `pip install mcap==1.6.0 mcap-ros2-support==0.6.0` (변환기와 같은 판, 11/16 결정).
3. 녹화 가져오기 (서버 터미널. H200 → RPi 22번은 열려 있다. RPi 비밀번호를 묻는다).
   ```bash
   mkdir -p ~/ai/episodes && scp -r a201@192.168.0.10:~/episodes/. ~/ai/episodes/
   ```
4. 변환. 출력 폴더가 이미 있으면 멈춘다 (이어 붙이지 않음).
   ```bash
   python ~/ai/dataset_tools/dataset/convert.py ~/ai/episodes --act-v1 --cameras wrist head \
       --trim-still 0.5 1.0 --repo-id local/act_v2 --out ~/ai/datasets/act_v2
   ```
   `--trim-still 0.5 1.0`: 앞뒤로 팔이 멈춘 장면을 0.5 / 1.0 초만 남긴다. 11/17 시연은 출발 전 정지가
   2.6~11.1초라 그대로 두면 정책이 '시작 자세에서 가만히 있기' 를 배운다. 잘라낸 초는 에피소드마다 출력된다.
5. 학습. 먼저 데이터셋이 v2 형식(관절 4개, 카메라 2대)인지 보고 틀리면 멈춘다.
   ```bash
   bash ~/ai/scripts/run_act_v2_train.sh v2_smoke ~/ai/datasets/act_v2 2000          # 시험
   mkdir -p ~/ai/logs && setsid nohup bash ~/ai/scripts/run_act_v2_train.sh \
       v2_20k ~/ai/datasets/act_v2 20000 > ~/ai/logs/v2_20k.run.log 2>&1 &         # 본 학습
   ```
6. 오프라인 재생 점검 (로봇 없음). 실물 실행과 같은 입력 변환으로 시연을 다시 넣어 관절별 오차(°)를 본다.
   데이터셋이 실행 입력과 다르면 (키, 관절 순서, rad, 영상 크기) 여기서 멈춘다.
   ```bash
   python ~/ai/scripts/act_v2_offline_check.py \
       --model ~/ai/outputs/train/v2_smoke/checkpoints/last/pretrained_model --dataset ~/ai/datasets/act_v2
   ```
7. 실물 실행 (RPi 런치: `hardware:=real camera:=true head_camera:=true mount:=vehicle`, touch 는 끈다.
   조종 화면 '끊기', 팔을 `H` 시작 자세에 둔다. 사람 둘: 실행자, 서보 전원 담당).
   ```bash
   python ~/ai/scripts/act_v2_rosbridge_trial.py --model <pretrained_model>                       # 예측만
   python ~/ai/scripts/act_v2_rosbridge_trial.py --model <pretrained_model> --execute --seconds 15 \
       --n-action-steps 30                                                                         # 실제로 보냄
   ```
   `--n-action-steps` 는 chunk(100프레임, 3.3초) 중 실행하고 다시 보는 개수다. 기본 100 이면 3.3초마다,
   30 이면 1초마다 다시 본다.

## 3-3. v2 시연 20개 매뉴얼 (2026-11-17)

조작은 조종 화면 터치 이동(above), 녹화는 `robot/rpi/arm/demo_session.py` (Enter 두 번에 하나).
대상 나사 1개, 설비 위치 A~E 마다 4개 = 20개. 도우미는 녹화기 시작/멈춤만 부르고 팔에는 명령을 보내지 않는다.
멈출 때마다 손목/머리 영상, 관절 측정값, 관절 목표 개수를 검사해서 모자라면 지우고 다시 찍게 한다.

### 준비 (한 번)

1. 사람 둘: 조작자, 서보 전원 담당. 배터리 완충. USB 허브 케이블 고정 (11/17 허브가 끊겨 드라이버가 멈춤).
2. 설비 자리 테이프 표시: A 기준, B 왼쪽 3 cm, C 오른쪽 3 cm, D 앞 3 cm (로봇에서 먼 쪽), E 뒤 3 cm (로봇 쪽).
   다섯 자리 모두 머리 카메라에 볼트가 보이고 터치 이동이 '갈 수 있음' 인지 먼저 본다.
3. 창 1 (RPi 런치): 머리 카메라를 꼭 켠다 (녹화 토픽이 없으면 녹화기가 시작을 거부한다).
   ```bash
   source ~/mm/current/robot/rpi/mm_env.sh
   ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real camera:=true head_camera:=true \
       touch:=true mount:=vehicle point_approach:=above point_standoff:=0.035 point_forward:=0.005
   ```
   로그 확인: `Successful 'activate' of hardware 'So101Arm'`, 터치 노드 `다가가기 above, 앞 보정 0.005 m`.
4. 창 2 (RPi 녹화 도우미): 새 PowerShell 에서 `ssh a201@192.168.0.10` 로 하나 더 연다
   (VS Code 터미널에서는 tmux Ctrl+B 가 안 먹는다).
   ```bash
   source ~/mm/current/robot/rpi/mm_env.sh
   python3 ~/mm/current/robot/rpi/arm/demo_session.py --operator <이름>
   ```
5. 창 3 (노트북 조종 화면): `frontend` 에서 `npm run dev` → 원격 조작 → 연결 → 세션 시작 → 속도 0.3.
   손목/머리 영상이 둘 다 나오는지 본다. 화면을 반으로 나눠 왼쪽 브라우저, 오른쪽 창 2.

### 시연 하나 (약 30~40초)

| 순서 | 어디서 | 할 일 |
| --- | --- | --- |
| 1 | 브라우저 | `H` 를 누르고 있어 시작 자세로 |
| 2 | 브라우저 | 볼트 클릭 → '갈 수 있음' 확인 |
| 3 | 창 2 | **Enter** (녹화 시작) |
| 4 | 브라우저 | 스페이스바를 **도착해서 멈출 때까지** 누르고 있음 |
| 5 | 창 2 | **Enter** (성공 저장). `저장: 4.2s 손목 125 머리 124 관절 210 목표 208` 처럼 나오면 됨 |

- 3을 누르기 전에 클릭을 끝낸다. 녹화 시작과 스페이스바 사이가 길면 정책이 '처음엔 가만히 있기' 를 배운다.
- 4 중간에 팔이 끊겨 멈추면 (와이파이) 스페이스바를 다시 누른다. 오래 멈췄거나 이상하게 움직였으면 5에서 `d` (버림).
- 엉뚱한 볼트로 갔거나 닿았으면 `f` (실패로 저장, 학습에 안 씀) 또는 `d`.
- 검사에 걸리면 (`학습에 못 씀: 머리 영상 없음` 등) 도우미가 지울지 묻는다. Enter 로 지우고 다시 찍는다.
- 한 위치에서 4개가 차면 도우미가 다음 위치를 알려 준다. 설비를 테이프 자리로 옮기고, '갈 수 있음' 을 먼저 확인한다.
- 도우미를 껐다 켜도 `~/episodes` 의 성공 녹화를 세어 이어서 한다. 위치를 직접 고르려면 `p`.
- 조종 세션이 오래 쉬면 끝난다 (`NOT_TELEOP`). 조종 화면에서 세션을 다시 시작한다.
  세션이 없으면 관절 목표가 녹화되지 않아 검사에 걸린다.

### 끝나면

20개가 차면 도우미가 알려 준다. GPU 서버에서 3-2절 3번(녹화 가져오기)부터 한다.
처음 하는 날은 1개만 찍고 3-2절을 2,000 step 시험 학습까지 끝까지 돌린 뒤 나머지를 찍는다.

## 4. 열린 질문

| # | 질문 | 담당 |
| --- | --- | --- |
| 1 | ~~수집 방식 결정~~ v1 은 D, v2 는 ROS teleop (3-1) | 팀 |
| 2 | ~~녹화를 어느 컴퓨터에서 할지~~ RPi5 (녹화), 노트북/GPU 서버 (변환) | 팀 |
| 3 | ~~모터 5개용 로봇 클래스 담당자~~ LeRobot 클래스 대신 ROS 드라이버 `so101_hardware` | 팀 |
| 4 | ACT → 주축 스킬로 넘기는 판단 기준 (v2: 렌치 끝이 나사 수직 위에서 멈췄을 때, 판단 방법 미정) | 팀 |
| 5 | `frames.md`, `END_EFFECTOR_PLAN.md` 의 6관절 내용 갱신 | 해당 문서 담당 |
