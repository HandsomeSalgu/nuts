#!/usr/bin/env python3
"""ACT v2 오프라인 재생 점검: 로봇 없이 녹화된 시연을 학습한 정책에 다시 넣는다.

실물 실행(act_v2_rosbridge_trial.py)과 같은 키/단위/영상 모양(HWC uint8 RGB)/같은 predict_action
으로 관측을 넣고, 정책이 낸 관절 목표를 그 프레임의 시연 목표(action)와 비교한다. 팔을 움직이기 전에
'학습 데이터 모양 ≠ 실행 입력 모양' 실수와 '학습이 시연을 따라 하는지'를 숫자로 본다.

1) 데이터셋 점검: 키 (observation.state/action 관절 4개, 영상 wrist/head 480x640), 관절 이름 순서가
   실행 스크립트(ARM_JOINTS)와 같은지, 단위가 rad 인지 (meta/a201_episodes.json).
2) 재생: 에피소드마다 policy.reset() 뒤 처음부터 끝까지 한 프레임씩 넣는다. 관측은 시연 것이라
   (정책이 팔을 움직이지 않으므로) '시연 경로 위에서 다음 목표를 맞히는지' 를 본다.
   관절마다 평균/최대 오차(°)와 마지막 프레임 오차(°)를 낸다.

GPU 서버:  export CUDA_VISIBLE_DEVICES=2; conda activate lerobot
           python ~/ai/scripts/act_v2_offline_check.py --model <pretrained_model> \\
               --dataset <데이터셋 폴더>
           (--episodes 0 3 로 일부만, --n-action-steps 30 으로 실행 때와 같은 다시 보기 간격)
학습에 쓴 에피소드로 재면 '외웠는지' 를 볼 뿐이다. 따로 둔 에피소드가 있으면 그것도 잰다.
LeRobot 0.6.2 (커밋 3991580a) 기준.
"""

import argparse
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import act_v2_limits as lim  # noqa: E402
import act_v2_rosbridge_trial as trial  # noqa: E402

STATE = "observation.state"
ACTION = "action"


def image_key(camera: str) -> str:
    return f"observation.images.{camera}"


def check_dataset(root: Path) -> list[str]:
    """데이터셋이 실행 스크립트 입력과 맞는지. 문제 목록 (비면 괜찮음)."""
    problems = []
    info = json.loads((root / "meta" / "info.json").read_text())
    features = info["features"]
    for key in (STATE, ACTION):
        f = features.get(key)
        if f is None:
            problems.append(f"{key} 없음")
            continue
        if f["shape"] != [len(lim.ARM_JOINTS)]:
            problems.append(f"{key} 모양 {f['shape']} ≠ [{len(lim.ARM_JOINTS)}]")
        names = f.get("names")
        if isinstance(names, dict):  # 판에 따라 {"motors": [...]} 로 들어 있다
            names = next(iter(names.values()), None)
        if names is not None:
            plain = [str(n).removesuffix(".pos") for n in names]
            if plain != list(lim.ARM_JOINTS):
                problems.append(f"{key} 관절 순서 {plain} ≠ 실행 스크립트 {list(lim.ARM_JOINTS)}")
    for camera in trial.CAMERAS:
        f = features.get(image_key(camera))
        if f is None:
            problems.append(f"{image_key(camera)} 없음 (convert.py --cameras wrist head)")
            continue
        shape = tuple(f["shape"])
        hwc, chw = trial.IMAGE_SHAPE, (3, *trial.IMAGE_SHAPE[:2])
        if shape not in (hwc, chw):
            problems.append(f"{image_key(camera)} 모양 {shape} ≠ {hwc} (실행 스크립트 IMAGE_SHAPE)")
    extra = root / "meta" / "a201_episodes.json"
    if extra.exists():
        unit = json.loads(extra.read_text()).get("unit")
        if unit is not None and unit != "rad":
            problems.append(
                f"단위 {unit} ≠ rad (실행 스크립트는 /joint_states rad 를 그대로 넣는다)"
            )
    else:
        problems.append(
            "meta/a201_episodes.json 없음: 단위를 확인 못 함 (convert.py 로 만든 것인지)"
        )
    return problems


def hwc_uint8(image) -> np.ndarray:
    """데이터셋 영상 (CHW, uint8 또는 0~1 float) → 실행 스크립트와 같은 HWC uint8 RGB."""
    array = image.numpy() if hasattr(image, "numpy") else np.asarray(image)
    if array.dtype != np.uint8:
        array = np.clip(np.rint(array * 255.0), 0, 255).astype(np.uint8)
    if array.shape[0] == 3 and array.shape[-1] != 3:
        array = np.transpose(array, (1, 2, 0))
    return np.ascontiguousarray(array)


def observation(item) -> dict:
    """데이터셋 프레임 → 실행 스크립트 observation() 과 같은 키/dtype/모양."""
    state = item[STATE].numpy() if hasattr(item[STATE], "numpy") else np.asarray(item[STATE])
    obs = {STATE: state.astype(np.float32)}
    for camera in trial.CAMERAS:
        img = hwc_uint8(item[image_key(camera)])
        if img.shape != trial.IMAGE_SHAPE:
            raise ValueError(f"{camera} 영상 {img.shape} ≠ {trial.IMAGE_SHAPE}")
        obs[image_key(camera)] = img
    return obs


def summarize(errors: np.ndarray) -> str:
    """errors: (프레임, 관절) rad → '관절별 평균/최대 °'."""
    mean, peak = np.degrees(np.abs(errors).mean(axis=0)), np.degrees(np.abs(errors).max(axis=0))
    return "  ".join(f"{m:5.1f}/{p:5.1f}" for m, p in zip(mean, peak, strict=True))


def load_policy(model: str, n_action_steps: int | None = None):
    """(policy, preprocessor, postprocessor, device). 실행 스크립트와 같은 방식으로 불러온다."""
    import torch
    from lerobot.policies.act.modeling_act import ACTPolicy
    from lerobot.policies.factory import make_pre_post_processors

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    policy = ACTPolicy.from_pretrained(model)
    if n_action_steps is not None:
        policy.config.n_action_steps = n_action_steps
    policy.to(device)
    policy.eval()
    preprocessor, postprocessor = make_pre_post_processors(
        policy_cfg=policy.config,
        pretrained_path=model,
        preprocessor_overrides={"device_processor": {"device": str(device)}},
    )
    return policy, preprocessor, postprocessor, device


def replay(loaded, root: Path, episodes: list[int], task: str, verbose: bool = False):
    """에피소드마다 처음부터 끝까지 정책에 넣는다.

    (에피소드별 오차 [rad] 목록, 마지막 프레임 오차 목록, 프레임별 기록 dict)."""
    from lerobot.common.control_utils import predict_action
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    policy, preprocessor, postprocessor, device = loaded
    repo_id = f"local/{root.name}"
    record = {"episode": [], "frame": [], "state": [], "action": [], "predicted": []}
    all_errors, last_errors = [], []
    for episode in episodes:
        ds = LeRobotDataset(repo_id, root=root, episodes=[episode], return_uint8=True)
        policy.reset()
        predicted, wanted = [], []
        for i in range(len(ds)):
            item = ds[i]
            obs = observation(item)
            action = predict_action(
                obs, policy, device, preprocessor, postprocessor, use_amp=False, task=task
            )
            predicted.append(action.squeeze(0).cpu().numpy())
            wanted.append(np.asarray(item[ACTION], dtype=np.float32))
            record["episode"].append(episode)
            record["frame"].append(i)
            record["state"].append(obs[STATE])
        predicted, wanted = np.array(predicted), np.array(wanted)
        record["action"].extend(wanted)
        record["predicted"].extend(predicted)
        errors = predicted - wanted
        all_errors.append(errors)
        last_errors.append(errors[-1])
        if verbose:
            last = "  ".join(f"{math.degrees(abs(e)):5.1f}" for e in errors[-1])
            print(
                f"에피소드 {episode:3d} ({len(ds):4d} 프레임)  {summarize(errors)}   마지막 {last}"
            )
    return all_errors, last_errors, record


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--model", required=True, help="pretrained_model 폴더")
    ap.add_argument("--dataset", required=True, help="데이터셋 폴더 (meta/info.json 이 있는 곳)")
    ap.add_argument(
        "--episodes", type=int, nargs="*", default=None, help="에피소드 번호 (기본 전부)"
    )
    ap.add_argument("--n-action-steps", type=int, default=None, help="chunk 에서 실행할 개수")
    ap.add_argument("--task", default=trial.TASK, help="학습 데이터의 task 문장")
    ap.add_argument("--out", default="act_v2_offline_check.npz", help="프레임별 기록 파일")
    args = ap.parse_args()

    root = Path(args.dataset).expanduser().resolve()
    problems = check_dataset(root)
    if problems:
        print("데이터셋이 실행 스크립트 입력과 다름:")
        for p in problems:
            print(f"  - {p}")
        raise SystemExit(1)
    print("데이터셋 점검 통과: 관절 4개 (순서/rad), 영상 wrist/head 480x640")

    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    loaded = load_policy(args.model, args.n_action_steps)
    policy = loaded[0]
    print(f"chunk_size {policy.config.chunk_size}, n_action_steps {policy.config.n_action_steps}")

    total = LeRobotDataset(f"local/{root.name}", root=root).meta.total_episodes
    episodes = args.episodes if args.episodes else list(range(total))
    names = "  ".join(f"{n[:11]:>11}" for n in lim.ARM_JOINTS)
    print(f"\n관절별 오차 평균/최대 (°)        {names}")

    all_errors, last_errors, record = replay(loaded, root, episodes, args.task, verbose=True)
    every = np.concatenate(all_errors)
    print(f"\n전체 ({len(every)} 프레임)            {summarize(every)}")
    last_mean = np.degrees(np.abs(np.array(last_errors)).mean(axis=0))
    print("마지막 프레임 평균 (°)           " + "  ".join(f"{v:11.1f}" for v in last_mean))
    np.savez(
        args.out,
        **{k: np.array(v) for k, v in record.items()},
        joints=np.array(lim.ARM_JOINTS),
        n_action_steps=policy.config.n_action_steps,
    )
    print(f"기록: {args.out}")


if __name__ == "__main__":
    main()
