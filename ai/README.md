# ai

SO-ARM101 보수 작업용 모방학습(LeRobot ACT). 데이터 수집, 학습, 평가, Remote Inference 추론을 다룬다.

## 폴더

| 경로 | 내용 |
| --- | --- |
| `notebooks/` | 데이터셋/모델 입출력 확인용 노트북 |
| `scripts/` | 수집, 학습, 평가 실행 스크립트 |
| `results/` | 평가/학습 기록 (성공률, step당 시간, VRAM, 사용한 명령어) |

데이터셋, 체크포인트, 평가 영상은 커밋하지 않는다. GPU 서버 `~/ai/outputs/` 에 두고, 오래 남기거나 공유할 것은 Hugging Face Hub에 올린다.

## 환경

학습과 시뮬레이터 평가는 GPU 서버(H200, GPU 2번)에서 한다. 노트북(WSL)에서는 시뮬레이터를 렌더링하지 않는다.
장비별 역할, 서버 설치 순서, 사용 규칙은 [docs/compute-env.md](docs/compute-env.md)를 따른다.

| 항목 | 버전 |
| --- | --- |
| LeRobot | 0.6.2 (커밋 `3991580a`), `[training,aloha]` |
| PyTorch | 2.11.0 + CUDA 12.8 |
| Python | 3.12 (conda 환경 `lerobot`) |
| ffmpeg | 7.1.1 (서버, conda-forge) |

LeRobot 버전을 바꾸면 이 표와 `results/` 기록을 함께 고친다. 버전마다 모델 저장 형식이 달라 예전 체크포인트가 그대로 열리지 않을 수 있다.

## 실행

모든 명령은 GPU 서버 터미널에서 `export CUDA_VISIBLE_DEVICES=2`, `conda activate lerobot`, `cd ~/ai/lerobot` 상태로 실행한다.

### 공개 ACT 모델 시뮬레이터 평가 (4단계)

```bash
python src/lerobot/processor/migrate_policy_normalization.py \
  --pretrained-path lerobot/act_aloha_sim_transfer_cube_human \
  --output-dir outputs/models/act_aloha_sim_transfer_cube_human_migrated

MUJOCO_GL=egl lerobot-eval \
  --policy.path=outputs/models/act_aloha_sim_transfer_cube_human_migrated \
  --env.type=aloha --env.task=AlohaTransferCube-v0 \
  --eval.n_episodes=10 --eval.batch_size=10 --eval.use_async_envs=false \
  --output_dir=outputs/eval/act_aloha_public
```

### 직접 학습과 평가 (5~6단계)

[scripts/run_act_pilot.sh](scripts/run_act_pilot.sh) 가 2,000 step 테스트, 20,000 step 학습, 10 에피소드 평가를 차례로 실행하고 요약을 `~/ai/outputs/act_pilot_summary.txt` 에 쓴다. 서버 `~/ai/scripts/` 에 올린 뒤 실행한다.

```bash
mkdir -p ~/ai/logs && setsid nohup bash ~/ai/scripts/run_act_pilot.sh > ~/ai/logs/run_act_pilot.log 2>&1 &
```

## 알려진 문제

- **`Namespace gym_aloha not found`**: 병렬 평가 환경(`forkserver` worker)에서 `gym_aloha` 등록이 빠진다. `--eval.use_async_envs=false` 로 피한다.
- **`ProcessorMigrationError ... policy_preprocessor.json not found`**: Hub의 예전 공개 모델은 정규화 값이 모델 안에 들어 있다. 위의 `migrate_policy_normalization.py` 로 로컬에 변환본을 만든 뒤 그 경로로 평가한다. Hub에는 올리지 않는다.
- **노트북(WSL)에서 `MUJOCO_GL=egl` 렌더링이 멈추고 블루스크린**: WSL의 EGL은 Mesa d3d12 → Windows D3D12를 거치는데 이 경로에서 멈췄고, 멈춘 상태에서 `wsl --terminate` 직후 블루스크린(0x3B)이 났다. 노트북에서는 렌더링하지 않고, 멈춘 프로세스가 있을 때 WSL을 강제 종료하지 않는다. 서버는 NVIDIA EGL을 바로 써서 문제없다.

## 노트북

커밋 전에 출력 셀을 지운다 (VS Code: 노트북 위쪽 '...' > Clear All Outputs, JupyterLab: Edit > Clear Outputs of All Cells). 출력이 남아 있으면 diff가 커지고 이미지가 레포에 쌓인다.

커밋할 때 pre-commit 훅이 staged 노트북에 출력이 남았는지 검사하고, 남아 있으면 커밋을 막는다 (`scripts/check_notebooks.py`). 레포에 들어가는 내용만 보므로, 출력을 지우고 `git add` 한 뒤에는 로컬 파일에서 다시 실행해 출력을 남겨 두어도 된다.
