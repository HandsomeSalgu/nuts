"""손으로 팔을 움직이는 시연을 30Hz 로 녹화한다 (읽기 전용 ACT v1).

RPi5에서 실행한다. 모터에 값을 쓰지 않는다. 토크도 바꾸지 않는다.
관절 1~4(shoulder_pan ~ wrist_flex)의 원시 값(0~4095)만 기록한다. 5번 wrist_roll 은 ACT 밖이다.

    conda activate lerobot
    python record_hand_demo_trial.py --calib arm_calibration.yaml --out hand_demo_v1

- 기준 자세로 팔을 잡고 Enter 로 시작, 표시한 점에서 약 1초 멈춘 뒤 Enter 로 멈춘다.
  복귀는 녹화하지 않는다 (상태만 보는 v1 에서 갈 때/올 때 같은 자세가 반대 action 을 가진다).
- 멈춘 뒤 s 저장 / d 버리기 / q 끝내기 를 고른다. 선이 걸리거나 멈칫한 에피소드는 버린다.
- 에피소드마다 <out>/episode_000.npz 로 저장한다 (raw: (N, 4) int32, t: (N,) 초).
  rad 변환, action 만들기, LeRobot 데이터셋 저장은 노트북에서
  ai/scripts/convert_hand_demo.py 로 한다.
- 시작 전에 토크가 켜진 관절이 있으면 녹화하지 않는다 (손으로 움직일 수 없다).
LeRobot 0.6.2 (커밋 3991580a) 기준.
"""

import argparse
import math
import select
import sys
import time
from pathlib import Path

import numpy as np
import yaml
from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex"]  # ID 1~4
STEPS = 4096
HALF = STEPS // 2


def wrap(delta: int) -> int:
    """원시 값 차이를 [-2048, 2048) 로 접는다."""
    return (delta + HALF) % STEPS - HALF


def to_deg(calib: dict, name: str, raw: int) -> float:
    c = calib[name]
    return math.degrees(c["sign"] * wrap(raw - c["raw_zero"]) * 2 * math.pi / STEPS)


def load_calib(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        calib = yaml.safe_load(f)["joints"]
    for i, name in enumerate(JOINTS, start=1):
        if calib[name]["id"] != i:
            raise SystemExit(f"보정 파일의 {name} ID가 {i}가 아니다: {calib[name]}")
    return calib


def enter_pressed() -> bool:
    ready, _, _ = select.select([sys.stdin], [], [], 0)
    if ready:
        sys.stdin.readline()
        return True
    return False


def record(bus: SerialMotorsBus, calib: dict, fps: int) -> tuple[np.ndarray, np.ndarray, int]:
    """Enter 가 눌릴 때까지 fps 로 읽는다. (원시 값, 시각, 늦은 프레임 수) 를 돌려준다."""
    period = 1.0 / fps
    raws: list[list[int]] = []
    times: list[float] = []
    late = 0
    start = time.monotonic()
    next_t = start
    while not enter_pressed():
        pos = bus.sync_read("Present_Position", normalize=False)
        now = time.monotonic()
        raws.append([pos[name] for name in JOINTS])
        times.append(now - start)
        if len(raws) % (fps // 5 or 1) == 0:  # 화면은 0.2초마다
            degs = "  ".join(f"{to_deg(calib, n, pos[n]):7.1f}" for n in JOINTS)
            print(f"\r{now - start:6.1f}s  {degs}  (Enter: 멈춤)", end="", flush=True)
        next_t += period
        wait = next_t - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        else:
            late += 1
            next_t = time.monotonic()  # 밀린 프레임을 몰아서 읽지 않는다
    print()
    return np.array(raws, dtype=np.int32), np.array(times, dtype=np.float64), late


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--calib", default="arm_calibration.yaml", help="보정 파일 경로")
    parser.add_argument("--out", default="hand_demo_v1", help="에피소드 저장 폴더")
    parser.add_argument("--fps", type=int, default=30)
    args = parser.parse_args()

    calib = load_calib(args.calib)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    motors = {
        name: Motor(i, MODEL, MotorNormMode.RANGE_M100_100)
        for i, name in enumerate(JOINTS, start=1)
    }
    bus = SerialMotorsBus(port=args.port, motors=motors)

    # handshake=True: ID 1~4가 모두 응답하는지, 펌웨어가 같은지 읽어서 확인한다 (쓰기 없음).
    bus.connect()
    try:
        torque = bus.sync_read("Torque_Enable", normalize=False)
        if any(torque.values()):
            raise SystemExit(f"토크가 켜진 관절이 있어 녹화하지 않는다: {torque}")

        print(f"관절: {', '.join(JOINTS)} / {args.fps}Hz / 저장: {out}/")
        print("2, 3번 관절은 팔 무게를 손으로 받치며 움직인다 (토크가 꺼져 있어 놓으면 떨어진다)")
        print("기준 자세에서 시작해 표시한 점에서 약 1초 멈춘 뒤 Enter (복귀는 녹화 안 함)\n")
        while True:
            episode = len(list(out.glob("episode_*.npz")))
            pos = bus.sync_read("Present_Position", normalize=False)
            pose = "  ".join(
                f"{n} {to_deg(calib, n, pos[n]) - to_deg(calib, n, calib[n]['raw_pose']):+.1f}°"
                for n in JOINTS
            )
            print(f"[에피소드 {episode}] 기준 자세와 차이: {pose}")
            cmd = input("Enter: 녹화 시작 / q: 끝내기 > ").strip().lower()
            if cmd == "q":
                break

            raw, t, late = record(bus, calib, args.fps)
            if len(t) < 2:
                print("프레임이 너무 적어 버린다\n")
                continue
            gaps = np.diff(t)
            print(
                f"{len(t)} 프레임, {t[-1]:.1f}초, 평균 {(len(t) - 1) / t[-1]:.1f}Hz, "
                f"최대 간격 {gaps.max() * 1000:.0f}ms, 늦은 프레임 {late}"
            )
            cmd = input("s: 저장 / d: 버리기 > ").strip().lower()
            if cmd == "s":
                path = out / f"episode_{episode:03d}.npz"
                np.savez(path, raw=raw, t=t, joints=np.array(JOINTS), fps=args.fps)
                print(f"저장: {path}\n")
            else:
                print("버림\n")
    finally:
        # disable_torque=False: 기본값(True)은 끊기 전에 모든 모터에 토크 끄기를 쓴다.
        bus.disconnect(disable_torque=False)


if __name__ == "__main__":
    main()
