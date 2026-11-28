#!/bin/bash
# ACT 시범 학습 5~6단계를 한 번에 실행한다. GPU 서버 전용.
#   5단계: 2,000 step 테스트 학습 → 20,000 step 시범 학습
#   6단계: 20,000 step 체크포인트를 공개 모델과 같은 조건(10 에피소드, seed 1000)으로 평가
# 끝나면 요약을 ~/ai/outputs/act_pilot_summary.txt 에 쓴다.
#
# 실행 (서버 터미널, 브라우저를 닫아도 계속 돈다):
#   mkdir -p ~/ai/logs && setsid nohup bash ~/ai/scripts/run_act_pilot.sh > ~/ai/logs/run_act_pilot.log 2>&1 &
# 진행 확인:
#   tail -f ~/ai/logs/run_act_pilot.log

set -euo pipefail

export CUDA_VISIBLE_DEVICES=2 # 우리 팀에 배정된 GPU
export MUJOCO_GL=egl
export PATH="$HOME/.conda/envs/lerobot/bin:$PATH"

DATASET=lerobot/aloha_sim_transfer_cube_human
OUT=$HOME/ai/outputs
LOGS=$HOME/ai/logs
SUMMARY=$OUT/act_pilot_summary.txt
mkdir -p "$OUT/train" "$OUT/eval" "$LOGS"
cd "$HOME/ai/lerobot"

for d in "$OUT/train/act_aloha_2k" "$OUT/train/act_aloha_20k" "$OUT/eval/act_aloha_20k"; do
  if [ -e "$d" ]; then
    echo "이미 있음: $d (다시 돌리려면 옮기거나 지운 뒤 실행)"
    exit 1
  fi
done

train() { # $1: 이름, $2: step 수, $3: 저장 간격
  local start end
  start=$(date +%s)
  echo "[$(date '+%F %T')] 학습 시작: $1 ($2 step)"
  lerobot-train \
    --dataset.repo_id="$DATASET" \
    --policy.type=act --policy.device=cuda --policy.push_to_hub=false \
    --batch_size=8 --steps="$2" --save_freq="$3" --log_freq=100 \
    --output_dir="$OUT/train/$1" --job_name="$1" \
    > "$LOGS/$1.log" 2>&1
  end=$(date +%s)
  echo "[$(date '+%F %T')] 학습 끝: $1 ($((end - start))초)"
  echo "$1 총 시간(초): $((end - start))" >> "$SUMMARY"
}

{
  echo "# ACT 시범 학습 요약 ($(date '+%F %T'))"
  echo "GPU: $(nvidia-smi -i 2 --query-gpu=name --format=csv,noheader), batch 8"
} > "$SUMMARY"

train act_aloha_2k 2000 2000
train act_aloha_20k 20000 5000

echo "[$(date '+%F %T')] 평가 시작 (10 에피소드, seed 1000)"
lerobot-eval \
  --policy.path="$OUT/train/act_aloha_20k/checkpoints/last/pretrained_model" \
  --env.type=aloha --env.task=AlohaTransferCube-v0 \
  --eval.n_episodes=10 --eval.batch_size=10 --eval.use_async_envs=false \
  --output_dir="$OUT/eval/act_aloha_20k" \
  > "$LOGS/eval_act_aloha_20k.log" 2>&1
echo "[$(date '+%F %T')] 평가 끝"

{
  for name in act_aloha_2k act_aloha_20k; do
    echo
    echo "## $name 학습 로그 (처음/마지막 기록)"
    grep -E "step:[0-9.]+K? .*loss:" "$LOGS/$name.log" | sed -n '1p;$p' | sed 's/.*step:/step:/' || true
  done
  echo
  echo "## 20k 체크포인트"
  ls "$OUT/train/act_aloha_20k/checkpoints"
  echo
  echo "## 6단계 평가 (seed 1000, 10 에피소드)"
  python - "$OUT/eval/act_aloha_20k/eval_info.json" << 'EOF'
import json
import sys

info = json.load(open(sys.argv[1]))
overall = info["overall"]
print({k: v for k, v in overall.items() if "video" not in k})
task = info["per_task"][0]["metrics"]
print("max_rewards:", task["max_rewards"])
print("successes  :", task["successes"])
EOF
} >> "$SUMMARY"

echo "[$(date '+%F %T')] 전체 완료. 요약: $SUMMARY"
cat "$SUMMARY"
