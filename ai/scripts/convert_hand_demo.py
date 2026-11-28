"""손 시연 녹화(.npz)를 LeRobot 데이터셋으로 바꾼다 (ACT v1).

노트북 WSL 의 conda lerobot 환경(LeRobot 0.6.2, 커밋 3991580a)에서 실행한다.
입력은 RPi 의 robot/rpi/arm/record_hand_demo_trial.py 가 만든 episode_*.npz 폴더다.

    conda activate lerobot
    python convert_hand_demo.py --input hand_demo_v1 --calib arm_calibration.yaml \
        --root ~/lerobot_data/so101-hand-v1

- rad = sign * wrap(raw - raw_zero) * 2π / 4096 (robot/config/arm_calibration.yaml 과 같은 식)
- observation.state, observation.environment_state: 관절 1~4 [rad]. 카메라가 없어서
  ACT 가 요구하는 이미지/environment_state 중 environment_state 를 같은 값으로 채운다.
- action: 다음 프레임의 관절 1~4 [rad]. 마지막 프레임은 자기 값.
- raw_position: 원시 값(0~4095). observation./action 접두어가 없어 정책 입력에 쓰이지 않는다.
- timestamp 는 LeRobot 이 frame_index / fps 로 채운다. 녹화 간격이 크게 벌어진 에피소드는 경고한다.
--root 폴더가 이미 있으면 만들지 않는다 (다시 만들 때는 지우고 실행).
"""

import argparse
import math
from pathlib import Path

import numpy as np
import yaml
from lerobot.datasets.lerobot_dataset import LeRobotDataset

JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex"]  # ID 1~4
STEPS = 4096
HALF = STEPS // 2


def to_rad(raw: np.ndarray, calib: dict) -> np.ndarray:
    """(N, 4) 원시 값을 rad 로 바꾼다."""
    zero = np.array([calib[n]["raw_zero"] for n in JOINTS])
    sign = np.array([calib[n]["sign"] for n in JOINTS])
    wrapped = (raw - zero + HALF) % STEPS - HALF
    return (sign * wrapped * 2 * math.pi / STEPS).astype(np.float32)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="episode_*.npz 폴더")
    parser.add_argument("--calib", required=True, help="arm_calibration.yaml 경로")
    parser.add_argument("--root", required=True, help="데이터셋을 만들 폴더 (없어야 한다)")
    parser.add_argument("--repo-id", default="local/so101-hand-v1")
    parser.add_argument("--task", default="reach the marked point and stop")
    args = parser.parse_args()

    with open(args.calib, encoding="utf-8") as f:
        calib = yaml.safe_load(f)["joints"]
    files = sorted(Path(args.input).glob("episode_*.npz"))
    if not files:
        raise SystemExit(f"{args.input} 에 episode_*.npz 가 없다")
    fps = int(np.load(files[0])["fps"])

    vec = {"dtype": "float32", "shape": (len(JOINTS),), "names": JOINTS}
    features = {
        "observation.state": vec,
        "observation.environment_state": vec,
        "action": vec,
        "raw_position": {"dtype": "int32", "shape": (len(JOINTS),), "names": JOINTS},
    }
    dataset = LeRobotDataset.create(
        repo_id=args.repo_id,
        fps=fps,
        features=features,
        root=Path(args.root).expanduser(),
        robot_type="so101_4joint",
        use_videos=False,
    )
    try:
        for path in files:
            ep = np.load(path)
            if list(ep["joints"]) != JOINTS or int(ep["fps"]) != fps:
                raise SystemExit(f"{path.name}: 관절 또는 fps 가 다르다")
            raw = ep["raw"].astype(np.int32)
            state = to_rad(raw, calib)
            action = np.concatenate([state[1:], state[-1:]])
            max_gap = np.diff(ep["t"]).max()
            if max_gap > 2 / fps:
                print(f"경고 {path.name}: 최대 간격 {max_gap * 1000:.0f}ms")
            for i in range(len(raw)):
                dataset.add_frame(
                    {
                        "observation.state": state[i],
                        "observation.environment_state": state[i],
                        "action": action[i],
                        "raw_position": raw[i],
                        "task": args.task,
                    }
                )
            dataset.save_episode()
            print(f"{path.name}: {len(raw)} 프레임")
    finally:
        # finalize 를 하지 않으면 parquet 메타데이터가 써지지 않아 데이터셋을 못 읽는다.
        dataset.finalize()
    print(f"완료: {dataset.num_episodes} 에피소드, {dataset.num_frames} 프레임 -> {dataset.root}")


if __name__ == "__main__":
    main()
