# robot/tools/dataset

recorder 에피소드(MCAP + `episode.json`)를 LeRobot 데이터셋(v3.0 형식)으로 바꾼다.
실기·시뮬 모두 같은 코드로 변환하므로 결과 형식이 같다. ROS 없이 돈다.

| 어디서 | 무엇을 |
| --- | --- |
| Isaac VM | 시뮬 기록(`~/episodes`)을 그 자리에서 변환 |
| 노트북 WSL | Pi에서 복사해 온 실기 기록을 변환 |
| H200 | 변환된 데이터셋으로 학습만 (원본은 올리지 않는다) |

## 설치 (Python 3.12 이상, GPU 필요 없음)

lerobot은 AI 학습 환경과 같은 커밋(0.6.2, `3991580a`, `ai/docs/compute-env.md`)을 쓴다. PyPI 최신(0.6.1)과 다르다.

```bash
python3 -m venv ~/venvs/a201-dataset      # Ubuntu 는 python3.12-venv 패키지 필요
~/venvs/a201-dataset/bin/pip install -r robot/tools/dataset/requirements.txt
```

- `lerobot[dataset]`이 PyAV(AV1 인코딩)·torchcodec(디코딩)을 함께 깐다. torch 도 따라 깔린다 (변환은 CPU만 쓴다).
- 11/02 Isaac VM 설치: lerobot 0.6.2, av 15.1.0, torchcodec 0.11.1, torch 2.11.0, mcap 1.6.0, mcap-ros2-support 0.6.0.

## 사용

```bash
PY=~/venvs/a201-dataset/bin/python
$PY robot/tools/dataset/convert.py ~/episodes --repo-id a201/so101_fasten_sim --out ~/datasets/fasten_sim
$PY robot/tools/dataset/convert.py ~/episodes ~/real_eps --source sim real \
    --repo-id a201/so101_fasten_mixed --out ~/datasets/fasten_mixed      # 실기 + 시뮬 합치기
```

- 인자: 에피소드 폴더 또는 그 상위 폴더(여러 개 가능). `--source`, `--split`으로 거르고, 기본은 성공한 에피소드만 (`--include-failures`).
- 관절·단위: 기본은 **잠정 형식(11/04, AI 파트와 합의)**: 관절 5개(`shoulder_pan` … `wrist_flex` + 주축 `wrist_roll`), 도, `gripper.pos` 없음. 우리 팔은 서보 5개라 `gripper.pos`는 실물에 없는 빈 관절 값이라 뺐다. 예전 -82 형식(6개)은 `--joints shoulder_pan shoulder_lift elbow_flex wrist_flex wrist_roll gripper --spindle absolute`. `--act-v1`은 ACT v1(-158, -53 결정: 관절 1~4, rad). `--joints`, `--unit deg|rad`로 직접 고를 수도 있다.
- 주축(`wrist_roll`): 기본 `--spindle relative`는 **에피소드 시작 기준 누적 각도**다. 2π 경계에서 감긴 값을 이어 붙이고(실물 드라이버·Isaac이 한 바퀴마다 감아 내도 같은 결과), 첫 프레임의 측정값을 0으로 둔다. state·action에서 같은 값을 뺀다. 뺀 값은 `meta/a201_episodes.json`의 `spindle_start_deg`. `--spindle absolute`는 측정 원값. ⚠️ 실물 드라이버가 주축 각도를 어떻게 내는지는 드라이버 담당과 확인한다.
- 손목 영상이 없는 에피소드는 건너뛴다. 카메라 없는 ACT v1 수집(손 시연)에는 아직 쓰지 않는다.
- 카메라: 기본은 손목만. `--cameras wrist head`는 머리 카메라(C920, `teleop_real.launch.py head_camera:=true`)도 `observation.images.head`로 넣는다 (ACT v2). 고른 카메라 중 하나라도 영상이 없는 에피소드는 건너뛴다.
- `--trim-still START END`: 앞뒤로 팔이 멈춘 장면을 START / END 초만 남기고 자른다 (예: `0.5 1.0`). 움직임은 state 와 action 둘 다로 보고, 관절마다 0.005 rad 넘게 바뀌면 움직인 것이다. 잘라낸 초는 `meta/a201_episodes.json` 의 `trim_start_s` / `trim_end_s`. 기본은 자르지 않는다.
- 출력 폴더가 이미 있으면 멈춘다. 이어 붙이지 않는다.
- 깨진 에피소드는 건너뛰고 이유를 남긴다.

## 변환 규칙

| 키 | 값 |
| --- | --- |
| `observation.state` | `/joint_states` 측정값, 도. 팔 관절 6개가 다 든 메시지만 (Isaac 바퀴 메시지는 버림) |
| `action` | `/teleop/joint_target` 보낸 목표, 도. 일부 관절만 온 목표는 마지막 목표에 덮어쓴다 (`joint_target_relay.py`와 같은 규칙, 첫 목표 전 관절은 그때 측정값) |
| `observation.images.wrist` | 손목 영상 640×480 RGB. `Image`(rgb8·bgr8, 시뮬)와 `CompressedImage`(실기 MJPEG) 모두 읽는다. 크기를 바꾸지 않는다 |
| `observation.images.head` | (`--cameras ... head`) 머리 영상 640×480 RGB. 프레임 시각에 가장 가까운 영상. 손목과 같은 규칙으로 읽는다 |
| 관절 이름 | URDF 이름 → SO-101 표준 키 `shoulder_pan.pos` … `wrist_roll.pos` (주축, 기본은 에피소드 시작 기준 누적 각도). `--joints`로 넣으면 `gripper.pos` |
| 시각 | 30 fps 격자. 각 시각에 가장 가까운 영상, 그 시각까지의 마지막 상태·목표. 시작은 세 토픽(카메라를 더 고르면 그 영상도)이 다 생긴 뒤, 끝은 영상·상태가 끝날 때 (목표가 끊겨도 마지막 목표 유지) |
| `robot_type` | `so101_follower` |
| 영상 인코딩 | lerobot 기본 (AV1 `libsvtav1`, crf 30) |
| 추가 파일 | `meta/a201_episodes.json`: 관절·단위·주축 방식, 에피소드 번호 ↔ 원래 기록 ID, 출처(sim/real), split, 결과, 프레임 수, 영상 시각 차이, 주축 시작 각도. 머리 카메라를 넣으면 `head_gap_*_ms`(프레임 시각과), `head_vs_main_*_ms`(같은 프레임 손목 영상과) |

- (`--joints`로 넣을 때) 6번 `gripper.pos`는 도구 구동 관절의 도 단위 원값이다. SO-101 표준(0~100)과 다르며, 의미는 HW·AI가 정한다.
- 손목 카메라 장착 위치는 HW 조립 STL로 정합해 확정했다 (11/02, `robot_description/urdf/robot.urdf.xacro` 주석). 시뮬 카메라 시야는 아직 D405 사양값(가로 87°)이라 실물 `camera_info`로 맞춰야 한다 (`robot_isaac/isaac/isaac_moveit.py` `WRIST_CAMERA_HFOV_DEG`). 그 밖에 시뮬 데이터를 학습에 쓰기 전 남은 일은 [robot_isaac README 자동 시연](../../src/robot_isaac/README.md#자동-시연-플래너).

## 확인 결과 (11/04, H200 학습 환경)

시뮬 에피소드 4개(786프레임)를 예전 6관절 형식으로 변환해 AI 파트 학습 환경(conda `lerobot`: lerobot 0.6.2, torch cu128, torchcodec CPU 빌드)에서 읽었다.

| 항목 | 결과 |
| --- | --- |
| 메타 | v3.0, 30 fps, 4 에피소드 / 786 프레임 (VM과 같음) |
| ACT 묶음 (action 100프레임, 워커 4개) → cuda | 정상. img (8, 3, 480, 640), action (8, 100, 6). 103 samples/s (VM 213) |
| AV1 한 장 디코딩 | 8장 모두 됨. 52~147 ms (VM 8~15 ms, CPU에서 디코딩) |

- 공용 서버라 CPU를 나눠 쓰는 것이 느린 이유로 보인다 (확인 안 함). 학습 때 GPU가 데이터를 기다리면 `num_workers`를 늘린다.
- ⚠️ DataLoader 워커를 띄우기 전에 메인 프로세스에서 `ds[i]`로 영상을 먼저 디코딩하면 워커에서 torchcodec이 "Could not push packet to decoder"로 실패한다. 미리보기는 로더 뒤에 한다.
- 잠정 형식(관절 5개, 주축 상대 각도)으로 다시 변환해 한 번 더 확인해야 한다.

## 확인 결과 (11/02, Isaac VM)

- 시뮬 에피소드 1개(카메라 포함, 3.1 s 기록) → 74프레임 2.4 s, 변환 5 s, 결과 464 KB. 영상 없는 에피소드는 이유를 남기고 건너뜀.
- `LeRobotDataset(repo_id, root=...)`로 다시 읽어 v3.0·`so101_follower`·30 fps, state·action (6,), 영상 (3, 480, 640) 디코딩 확인.

## 테스트

`episode_core.py`(시각 맞춤·단위·거르기)는 lerobot 없이 테스트한다: `scripts/check.d/robot.sh`가 돌린다.
