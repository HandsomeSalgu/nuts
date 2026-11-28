# ACT 시범 학습 기록

학습 파이프라인이 처음부터 끝까지 도는지 확인하고, 실제 학습 계획(데이터 수, step 수, 서버)에 쓸 숫자를 모은다.

## 환경

- 장비: 개발 노트북 (RTX 4070 Laptop 8GB, WSL2) / GPU 서버 (H200 NVL 141GB, GPU 2번). 학습과 평가는 서버에서 했다
- LeRobot 0.6.2 (커밋 `3991580a`), PyTorch 2.11.0 + CUDA 12.8
- 결과 읽는 법: 한 판은 성공(보상 4)하는 순간 끝나고, 실패하면 400 step을 채운다. 그래서 `avg_sum_reward` 는 잘한 정도와 비례하지 않는다. 비교는 `pc_success` 와 판별 `max_rewards` 로 한다

## 데이터셋 비교

| 항목 | `lerobot/aloha_sim_transfer_cube_human` | `lerobot/svla_so101_pickplace` |
| --- | --- | --- |
| 에피소드 / 프레임 | 50 / 20,000 | 50 / 11,939 |
| fps | 50 | 30 |
| 카메라 | top 1대, 480x640 | up, side 2대, 480x640 |
| state / action 차원 | 14 / 14 (양팔) | 6 / 6 |
| depth | 없음 | 없음 |

## 1. 공개 ACT 모델 시뮬레이터 평가

- 모델: `lerobot/act_aloha_sim_transfer_cube_human` (batch 8, 100,000 step, chunk_size 100으로 학습된 공개 모델)
- 환경: `AlohaTransferCube-v0`, 10 에피소드
- 명령: [README](../README.md#공개-act-모델-시뮬레이터-평가)

| 날짜 | 장비 | pc_success | avg_sum_reward | 걸린 시간 | 비고 |
| --- | --- | --- | --- | --- | --- |
| 2026-10-22 | 노트북 (WSL) | 결과 없음 | | | EGL 렌더링이 GPU 드라이버 호출에서 멈춤, 이후 블루스크린 ([compute-env](../docs/compute-env.md#노트북-wsl)) |
| 2026-10-22 | GPU 서버 (H200, `MUJOCO_GL=egl`) | 70.0% (7/10), 95% 구간 39.7~89.2% | 187.7 | 139.5초 (에피소드당 13.9초) | seed 1000, batch_size 10, 실패 3회 중 2회는 큐브에 닿기만 함 (max_reward 1), 1회는 들어올린 뒤 넘기지 못함 (2) |

## 2. 직접 학습 (5단계)

- 데이터셋: `lerobot/aloha_sim_transfer_cube_human`, ACT 기본 설정 (공개 모델과 같음: chunk 100, lr 1e-5, ResNet18 ImageNet 백본, kl_weight 10)
- 명령: [scripts/run_act_pilot.sh](../scripts/run_act_pilot.sh) (`lerobot-train`, 학습 중 평가 없음)
- 장비: GPU 서버 H200 (GPU 2번)

| 날짜 | 학습 | batch | step | 총 시간 | step당 시간 (평균) | 최대 GPU 메모리 | loss (step 100 → 끝) | 비고 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-10-23 | 테스트 (`act_aloha_2k`) | 8 | 2,000 | 270초 (4.5분) | 약 0.12초 (8 step/초) | 2.16 GB | 10.80 → 1.25 | 총 시간에 데이터셋 첫 다운로드 포함 |
| 2026-10-23 | 시범 (`act_aloha_20k`) | 8 | 20,000 | 2,421초 (40분) | 약 0.12초 | 2.16 GB | 10.80 → 0.108 (l1 0.096, kld 0.001) | 8 epoch, 5,000 step마다 저장 |

- 최대 GPU 메모리는 `torch.cuda.max_memory_allocated` 기준 (`lerobot-train` 로그의 `mem_gb`). H200 141GB 중 약 2GB라 batch를 크게 키울 여유가 있다.
- 데이터 읽는 시간(`data_s`)은 학습 중 0.001~0.003초로, 영상 디코딩이 병목이 아니었다.

## 3. 내 모델 평가 (6단계)

공개 모델과 같은 조건: `AlohaTransferCube-v0`, 10 에피소드, seed 1000~1009, `--eval.use_async_envs=false`.

| 날짜 | 모델 | 학습량 | pc_success | max_rewards (판별) | 걸린 시간 |
| --- | --- | --- | --- | --- | --- |
| 2026-10-22 | 공개 모델 | 100,000 step | 70.0% (7/10), 95% 구간 39.7~89.2% | (위 1번 표) | 139.5초 |
| 2026-10-23 | 내 모델 (`act_aloha_20k`) | 20,000 step | 50.0% (5/10), 95% 구간 23.7~76.3% | 4, 4, 4, 2, 4, 1, 2, 4, 2, 0 | 138.8초 |

- 완료 기준(성공률 0%가 아님)을 넘었다. 학습량이 1/5인데 70% 대 50%이고, 10판뿐이라 두 구간이 크게 겹친다. 이 차이가 실력 차이인지는 이 결과만으로 말할 수 없다.
- 실패 5판: 3판은 들어 올린 뒤 넘기지 못함 (2), 1판은 닿기만 함 (1), 1판은 큐브에 닿지 못함 (0).
