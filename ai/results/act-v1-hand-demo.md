# ACT v1 기록: 손 시연, 카메라 없음, 관절 4개

손으로 움직인 시연으로 ACT 를 학습해 우리 팔(SO-101)에서 시연 동작을 재현하는지 본다.
카메라가 없어서 관절 값만 입력으로 쓴다. 기대 수준은 '같은 시작 자세에서 같은 동작 재현'까지다.

## 환경

- 녹화/실행: RPi5, LeRobot 0.6.2 (커밋 `3991580a`, `[feetech]` 만 설치), PyTorch 2.11.0 CPU
- 학습: GPU 서버 H200 (GPU 2번), 같은 LeRobot 커밋
- 보정: `robot/config/arm_calibration.yaml` (rad = sign * wrap(raw - raw_zero) * 2π / 4096)

## 데이터 (2026-11-02 녹화)

- 과제: 시작 자세 → 책상에 테이프로 표시한 점까지 뻗기 → 약 1초 멈춤. 복귀는 녹화하지 않는다
- 녹화: `robot/rpi/arm/record_hand_demo_trial.py` (토크 끈 채 30Hz 로 원시 값 기록)
- 변환: `ai/scripts/convert_hand_demo.py` (`observation.state` = `observation.environment_state` = 관절 1~4 rad, `action` = 다음 프레임)
- 21 에피소드, 3,557 프레임, 30Hz, 에피소드당 4.6~7.2초
- 시작 자세: 21개 모두 0 rad(`raw_zero`) 근처, 관절별 ±2.3° 안. `raw_pose` 가 아니다
- 끝 자세 (pan, lift, elbow, wrist): 손목을 편 15개 lift 23~34°, elbow 29~46°, wrist 약 0° /
  손목을 굽힌 6개(002, 004, 005, 006, 008, 009) lift 26~37°, elbow 23~36°, wrist 11~22°
- action 표준편차 (rad): pan 0.0133 (0.8°), lift 0.232, elbow 0.285, wrist 0.112. pan 은 거의 움직이지 않았다

## 학습 (2026-11-03)

```bash
lerobot-train \
  --dataset.repo_id=local/so101-hand-v1 \
  --dataset.root=$HOME/ai/lerobot/outputs/datasets/so101-hand-v1 \
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
  --batch_size=8 --steps=20000 --save_freq=5000 --log_freq=500 \
  --output_dir=$HOME/ai/outputs/train/act_hand_v1 --job_name=act_hand_v1
```

| 학습 | step | 총 시간 | 속도 | GPU 메모리 | l1_loss (500 → 10K → 끝) | kld_loss 끝 |
| --- | --- | --- | --- | --- | --- | --- |
| 시험 (`act_hand_v1_smoke`) | 200 | 30초 | 약 20 step/초 | 0.82 GB | 0.48 (끝) | 0.306 |
| 본 학습 (`act_hand_v1`) | 20,000 | 18분 48초 | 약 17.7 step/초 | 0.82 GB | 0.444 → 0.207 → 0.153 | 0.002 |

- ACT 기본 설정 (chunk_size 100, n_action_steps 100, lr 1e-5). 이미지 없이 environment_state 만으로 학습이 돈다
- 20,000 step 은 데이터 약 45바퀴. 끝까지 l1_loss 가 조금씩 줄었다 (평평해지지 않음)
- 모델 크기 약 154MB. JupyterLab 브라우저 다운로드 약 20분, PC → RPi scp 약 4분

## 팔에서 실행 (2026-11-03)

- 스크립트: `robot/rpi/arm/act_run_trial.py` (RPi CPU 추론, 30Hz, 목표 범위/프레임당 3° 제한, Goal_Velocity 300, Acceleration 20, 10초 뒤 멈춤)
- 시작 자세 맞추기: `robot/rpi/arm/watch_base_pose.py` (읽기 전용) 또는 `go_base_pose_trial.py`

| 시작 자세와 차이 (°) | 예측 끝 자세 (°) | 실제 끝 자세 (°) | 출발 / 도착 | 최대 속도 | 추론 시간 | 늦은 프레임 |
| --- | --- | --- | --- | --- | --- | --- |
| 0.2, 1.0, 1.0, 0.3 | 0.4, 38.2, 21.8, 20.0 | 0.3, 37.6, 22.5, 19.7 | 0.8초 / 약 3초 | 37°/s | 평균 2.0ms, chunk 예측 때 114ms | 3 / 293 |

- 시연처럼 잠깐 멈췄다가 뻗고, 끝 자세에서 멈춰 있었다. 목표와 실제 위치 차이는 움직이는 중 최대 4~5°, 멈춘 뒤 0.5° 안
- 끝 자세는 '손목을 굽힌' 6개 쪽이다. 정확히 0 rad 에서 예측만 돌리면 '손목을 편' 쪽(0.3, 30.6, 35.0, -0.6)이 나온다.
  끝 자세가 두 가지 섞인 데이터라 시작 자세가 1° 남짓 달라도 고르는 쪽이 바뀐다
- `raw_pose`(pan +3.3°, elbow +6.2°)에서 시작하면 첫 프레임부터 elbow 를 31° 건너뛰라는 예측이 나왔다 (실행 안 함).
  pan 이 시연에서 거의 안 움직여 3°만 어긋나도 처음 보는 입력이 된다
- 테이프 점까지의 거리는 재지 않았다
- 이후 모터 전원이 끊겼다 돌아오기를 반복해 (배터리 방전 추정) 반복 실행은 하지 못했다

## 다음 버전에서 바꿀 것

- 카메라(D405)를 달고 녹화한다. 관절 값만으로는 '어디로 갈지'를 알 수 없다
- 끝 자세(특히 손목)를 하나로 통일해서 시연한다
- 점 위치를 좌우로 바꿔 가며 녹화해 pan 도 움직이게 한다
- 시작 자세를 녹화/실행 스크립트가 같은 기준(`raw_zero`)으로 보여 주게 한다
- 손으로 움직이면 너무 뻑뻑하다 → teleop 방식으로 수집
- 모델 전달 시간을 줄인다 (필요한 체크포인트만 받기 등)
