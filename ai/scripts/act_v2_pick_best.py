#!/usr/bin/env python3
"""ACT v2 체크포인트 고르기: 체크포인트를 학습에서 뺀 시연으로 채점한다.

LeRobot 학습은 정해진 step 마다 저장만 하고 검증 점수를 내지 않는다. 그래서 학습이 끝난 뒤
체크포인트(checkpoints/<step>/pretrained_model)마다 act_v2_offline_check 와 같은 재생으로
검증 시연의 관절 오차를 재고, 학습별로 가장 작은 것을 best 로 표시한다.

GPU 서버:  export CUDA_VISIBLE_DEVICES=2; conda activate lerobot
           python ~/ai/scripts/act_v2_pick_best.py --runs v2_base v2_aug \\
               --dataset ~/ai/datasets/act_v2 --episodes 2
점수: 검증 시연 전체 프레임 x 관절 4개의 평균 절대 오차 (°).
마지막 프레임 오차(끝 자세)도 같이 낸다.
검증 시연이 1개면 점수가 흔들릴 수 있다. 이웃한 체크포인트와 함께 본다.
"""

import argparse
import csv
import math
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import act_v2_offline_check as oc  # noqa: E402

TRAIN_ROOT = Path("~/ai/outputs/train").expanduser()


def checkpoints(run: str) -> list[tuple[int, Path]]:
    """[(step, pretrained_model 폴더)] step 순. last 링크는 뺀다."""
    folder = TRAIN_ROOT / run / "checkpoints"
    found = []
    for child in folder.iterdir() if folder.is_dir() else []:
        model = child / "pretrained_model"
        if child.name.isdigit() and model.is_dir():
            found.append((int(child.name), model))
    return sorted(found)


def score(all_errors, last_errors) -> dict:
    every = np.abs(np.concatenate(all_errors))
    last = np.abs(np.array(last_errors))
    return {
        "mean_deg": float(np.degrees(every.mean())),
        "max_deg": float(np.degrees(every.max())),
        "last_deg": float(np.degrees(last.mean())),
        **{
            f"{j}_deg": float(np.degrees(every[:, i].mean()))
            for i, j in enumerate(oc.lim.ARM_JOINTS)
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument(
        "--runs", nargs="+", required=True, help="학습 이름 (~/ai/outputs/train/<이름>)"
    )
    ap.add_argument("--dataset", required=True, help="데이터셋 폴더")
    ap.add_argument("--episodes", type=int, nargs="+", required=True, help="학습에서 뺀 시연 번호")
    ap.add_argument("--n-action-steps", type=int, default=None, help="chunk 에서 실행할 개수")
    ap.add_argument("--task", default=oc.trial.TASK, help="학습 데이터의 task 문장")
    ap.add_argument("--out", default="~/ai/outputs/act_v2_pick_best.csv", help="결과 표 (csv)")
    args = ap.parse_args()

    root = Path(args.dataset).expanduser().resolve()
    problems = oc.check_dataset(root)
    if problems:
        raise SystemExit("데이터셋이 실행 스크립트 입력과 다름: " + "; ".join(problems))

    rows = []
    for run in args.runs:
        found = checkpoints(run)
        if not found:
            print(f"{run}: 체크포인트 없음 ({TRAIN_ROOT / run / 'checkpoints'})")
            continue
        print(f"\n{run}: 체크포인트 {len(found)}개, 검증 시연 {args.episodes}")
        print(f"{'step':>7}  {'평균':>6}  {'최대':>6}  {'끝':>6}   (°)")
        for step, model in found:
            loaded = oc.load_policy(str(model), args.n_action_steps)
            all_errors, last_errors, _ = oc.replay(loaded, root, args.episodes, args.task)
            s = score(all_errors, last_errors)
            rows.append({"run": run, "step": step, **s, "model": str(model)})
            print(f"{step:7d}  {s['mean_deg']:6.2f}  {s['max_deg']:6.1f}  {s['last_deg']:6.2f}")
            del loaded

    if not rows:
        raise SystemExit("채점한 체크포인트가 없음")
    print("\nbest (평균 오차가 가장 작은 것)")
    for run in dict.fromkeys(r["run"] for r in rows):
        mine = [r for r in rows if r["run"] == run]
        best = min(mine, key=lambda r: r["mean_deg"])
        last = max(mine, key=lambda r: r["step"])
        print(
            f"  {run}: step {best['step']} 평균 {best['mean_deg']:.2f}° 끝 {best['last_deg']:.2f}°"
            f"  (마지막 step {last['step']}: 평균 {last['mean_deg']:.2f}°)"
        )
        print(f"    모델: {best['model']}")
    out = Path(args.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"표: {out}")
    if any(math.isnan(r["mean_deg"]) for r in rows):
        print("주의: nan 점수가 있음 (정책 출력 확인)")


if __name__ == "__main__":
    main()
