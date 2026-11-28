"""손으로 팔을 맞추는 동안 시작 자세와의 차이를 실시간으로 보여 준다 (읽기 전용).

RPi5에서 실행한다. 모터에 값을 쓰지 않는다. 토크도 바꾸지 않는다.

    conda activate lerobot
    python watch_base_pose.py --calib arm_calibration.yaml

- 시작 자세는 --ref 로 고른다. zero(기본) = raw_zero (0 rad), pose = raw_pose.
  ACT v1 시연 21개는 모두 0 rad 근처(±2°)에서 시작했다 → act_run_trial.py 전에는 zero 로 맞춘다.
- 관절 1~4의 차이(°)를 0.1초마다 한 줄로 새로 쓴다. 허용 범위 안이면 OK 를 붙인다.
  허용 범위: 1번 shoulder_pan 은 --pan-tol (ACT v1 은 1번이 시연에서 거의 안 움직여 민감하다),
  나머지는 --tol.
- 차이가 + 면 원시 값이 기준보다 크다. 그 관절을 - 방향으로 옮기면 0 에 가까워진다.
- 끝내기: Ctrl+C (쓰기가 없어서 팔에 영향 없음).
LeRobot 0.6.2 (커밋 3991580a) 기준.
"""

import argparse
import math
import time

import yaml
from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex"]  # ID 1~4
SHORT = {
    "shoulder_pan": "1 pan",
    "shoulder_lift": "2 lift",
    "elbow_flex": "3 elbow",
    "wrist_flex": "4 wrist",
}
STEPS = 4096
HALF = STEPS // 2


def wrap(delta: int) -> int:
    """원시 값 차이를 [-2048, 2048) 로 접는다."""
    return (delta + HALF) % STEPS - HALF


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--calib", default="arm_calibration.yaml", help="보정 파일 경로")
    parser.add_argument("--tol", type=float, default=2.0, help="관절 2~4 허용 차이 (°)")
    parser.add_argument("--pan-tol", type=float, default=1.0, help="관절 1 허용 차이 (°)")
    parser.add_argument("--ref", choices=["zero", "pose"], default="zero", help="시작 자세")
    args = parser.parse_args()
    ref_key = "raw_zero" if args.ref == "zero" else "raw_pose"

    with open(args.calib, encoding="utf-8") as f:
        calib = yaml.safe_load(f)["joints"]
    for i, name in enumerate(JOINTS, start=1):
        if calib[name]["id"] != i:
            raise SystemExit(f"보정 파일의 {name} ID가 {i}가 아니다: {calib[name]}")
    tol = {n: args.pan_tol if n == "shoulder_pan" else args.tol for n in JOINTS}

    motors = {
        name: Motor(i, MODEL, MotorNormMode.RANGE_M100_100)
        for i, name in enumerate(JOINTS, start=1)
    }
    bus = SerialMotorsBus(port=args.port, motors=motors)
    bus.connect()
    try:
        torque = bus.sync_read("Torque_Enable", normalize=False)
        if any(torque.values()):
            print(f"주의: 토크가 켜진 관절이 있어 손으로 잘 안 움직인다: {torque}")
        print(
            f"{ref_key} 와 차이 (°), OK = 허용 범위 안 (1번 {args.pan_tol}°, 2~4번 {args.tol}°)."
            " 끝: Ctrl+C"
        )
        while True:
            pos = bus.sync_read("Present_Position", normalize=False)
            parts = []
            for n in JOINTS:
                c = calib[n]
                deg = math.degrees(c["sign"] * wrap(pos[n] - c[ref_key]) * 2 * math.pi / STEPS)
                mark = "OK" if abs(deg) <= tol[n] else "  "
                parts.append(f"{SHORT[n]} {deg:+6.1f} {mark}")
            done = "  << 전부 OK" if all("OK" in p for p in parts) else "             "
            print("\r" + "  |  ".join(parts) + done, end="", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        print()
    finally:
        # disable_torque=False: 기본값(True)은 끊기 전에 모든 모터에 토크 끄기를 쓴다.
        bus.disconnect(disable_torque=False)


if __name__ == "__main__":
    main()
