#!/bin/bash
# ACT v2 학습. GPU 서버(H200) 전용.
#   입력: 손목 + 머리 영상 (640x480), 관절 1~4 (rad). 출력: 관절 1~4 목표 (rad), chunk 100.
#   데이터셋: robot/tools/dataset/convert.py --act-v1 --cameras wrist head 로 만든 것.
#
# 쓰는 법 (서버 터미널, 브라우저를 닫아도 계속 돈다):
#   bash ~/ai/scripts/run_act_v2_train.sh <이름> <데이터셋 폴더> [step 수] [lerobot-train 옵션 ...]
#   넷째 인자부터는 lerobot-train 에 그대로 넘긴다. 예) 시연 2번을 검증용으로 빼고 영상 증강:
#     SAVE_FREQ=1000 bash run_act_v2_train.sh v2_aug ~/ai/datasets/act_v2 20000 \
#       --dataset.episodes='[0,1,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18]' \
#       --dataset.image_transforms.enable=true
#   예) 짧은 시험:  bash ~/ai/scripts/run_act_v2_train.sh v2_smoke ~/ai/datasets/act_v2 2000
#       본 학습:    mkdir -p ~/ai/logs && setsid nohup bash ~/ai/scripts/run_act_v2_train.sh \
#                     v2_20k ~/ai/datasets/act_v2 20000 > ~/ai/logs/v2_20k.run.log 2>&1 &
# 진행 확인:  tail -f ~/ai/logs/<이름>.log
# 결과:      ~/ai/outputs/train/<이름>/checkpoints/last/pretrained_model (실행/점검 스크립트의 --model)
#
# 바꿀 수 있는 것 (환경 변수): BATCH (8), WORKERS (4), CHUNK (100), SAVE_FREQ (5000)
# 11/13 속도 실측 (가짜 데이터, 카메라 2개, batch 8): 약 6.0 step/s → 20,000 step 약 55분 (추정).

set -euo pipefail

if [ $# -lt 2 ]; then
  echo "쓰는 법: $0 <이름> <데이터셋 폴더> [step 수, 기본 20000]"
  exit 2
fi
NAME=$1
DATASET=$(realpath "$2")
STEPS=${3:-20000}
EXTRA=("${@:4}")
BATCH=${BATCH:-8}
WORKERS=${WORKERS:-4}
CHUNK=${CHUNK:-100}
SAVE_FREQ=${SAVE_FREQ:-5000}

export CUDA_VISIBLE_DEVICES=2 # 우리 팀에 배정된 GPU
export PATH="$HOME/.conda/envs/lerobot/bin:$PATH"

OUT=$HOME/ai/outputs/train/$NAME
LOGS=$HOME/ai/logs
mkdir -p "$LOGS"

if [ ! -f "$DATASET/meta/info.json" ]; then
  echo "데이터셋이 아님 (meta/info.json 없음): $DATASET"
  exit 1
fi
if [ -e "$OUT" ]; then
  echo "이미 있음: $OUT (다시 돌리려면 다른 이름을 쓰거나 옮긴 뒤 실행)"
  exit 1
fi

# 데이터셋이 v2 형식인지 먼저 본다 (관절 4개, 카메라 2대). 틀리면 학습 전에 멈춘다
python - "$DATASET" <<'PY'
import json, sys
info = json.load(open(f"{sys.argv[1]}/meta/info.json"))
f = info["features"]
need = ["observation.state", "action", "observation.images.wrist", "observation.images.head"]
missing = [k for k in need if k not in f]
if missing:
    sys.exit(f"데이터셋에 없는 키: {missing} (convert.py --act-v1 --cameras wrist head 로 변환)")
for k in ("observation.state", "action"):
    if f[k]["shape"] != [4]:
        sys.exit(f"{k} 모양 {f[k]['shape']} ≠ [4] (관절 1~4, --act-v1)")
print(f"데이터셋: 에피소드 {info['total_episodes']}, 프레임 {info['total_frames']}, fps {info['fps']}")
print(f"관절: {f['observation.state'].get('names')}")
PY

START=$(date +%s)
echo "[$(date '+%F %T')] 학습 시작: $NAME ($STEPS step, batch $BATCH, chunk $CHUNK, 저장 $SAVE_FREQ, GPU 2)"
[ ${#EXTRA[@]} -gt 0 ] && echo "추가 옵션: ${EXTRA[*]}"
cd "$HOME/ai/lerobot"
lerobot-train \
  --dataset.repo_id="local/$(basename "$DATASET")" \
  --dataset.root="$DATASET" \
  --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
  --policy.chunk_size="$CHUNK" --policy.n_action_steps="$CHUNK" \
  --batch_size="$BATCH" --num_workers="$WORKERS" --steps="$STEPS" \
  --save_freq="$SAVE_FREQ" --log_freq=100 \
  --output_dir="$OUT" --job_name="$NAME" \
  "${EXTRA[@]}" \
  > "$LOGS/$NAME.log" 2>&1
END=$(date +%s)
echo "[$(date '+%F %T')] 학습 끝: $NAME ($((END - START))초)"
echo "모델: $OUT/checkpoints/last/pretrained_model"
echo "loss 확인: grep -o 'step:[^ ]* .*loss:[^ ]*' $LOGS/$NAME.log | tail -5"
