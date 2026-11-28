"""팔을 시작 자세로 천천히 옮긴다 (시험용).

RPi5에서 SSH 터미널로 실행한다. 이 스크립트는 모터를 움직인다.
실행 전: 한 사람은 모터 배터리를 바로 뺄 수 있게 대기한다.

    conda activate lerobot
    python go_base_pose_trial.py --calib arm_calibration.yaml

- 관절 1~4만 옮긴다. 5번 wrist_roll 은 건드리지 않는다.
- 시작 자세는 --ref 로 고른다. zero(기본) = raw_zero (0 rad), pose = raw_pose.
  ACT v1 시연 21개는 모두 0 rad 근처(±2°)에서 시작했다 → act_run_trial.py 전에는 zero.
- 목표를 현재 위치에서 시작 자세까지 한 프레임(1/30초)에 STEP 씩 옮긴다 (약 30°/s).
  시작 자세에서 --max-dev 도 넘게 벗어난 관절이 있으면 움직이지 않는다 (손으로 가까이 옮긴 뒤 다시).
- 도착하면 관절별 남은 차이를 보여 주고 고른다.
  Enter: 토크를 켠 채 끝낸다. 팔이 시작 자세를 유지하고, 바로 act_run_trial.py 를 실행할 수 있다.
  r: 팔(특히 2, 3번)을 받친 뒤 토크를 끄고 끝낸다.
- 토크를 켠 채 끝내면 모터는 다른 스크립트가 끄기 전까지 힘을 준 채 남는다.
  에러나 Ctrl+C 로 끝나면 바로 토크를 끈다 (팔이 떨어진다).
LeRobot 0.6.2 (커밋 3991580a) 기준. 원시 값(0~4095)만 쓴다.
"""

import argparse
import math
import time

import yaml
from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex"]  # ID 1~4
STEPS = 4096
HALF = STEPS // 2
STEP = 11  # 한 프레임에 약 1° (30Hz 로 약 30°/s)
FPS = 30
SETTLE_S = 3.0  # 목표가 시작 자세에 닿은 뒤 모터가 따라오기를 기다리는 시간


def wrap(delta: int) -> int:
    """원시 값 차이를 [-2048, 2048) 로 접는다."""
    return (delta + HALF) % STEPS - HALF


def to_deg(raw_delta: int) -> float:
    return math.degrees(raw_delta * 2 * math.pi / STEPS)


def load_pose(path: str, key: str) -> dict[str, int]:
    with open(path, encoding="utf-8") as f:
        calib = yaml.safe_load(f)["joints"]
    pose = {}
    for i, name in enumerate(JOINTS, start=1):
        if calib[name]["id"] != i:
            raise SystemExit(f"보정 파일의 {name} ID가 {i}가 아니다: {calib[name]}")
        pose[name] = calib[name][key]
    return pose


def show(pos: dict, pose: dict) -> str:
    return "  ".join(f"{n} {to_deg(wrap(pos[n] - pose[n])):+.1f}°" for n in JOINTS)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--calib", default="arm_calibration.yaml", help="보정 파일 경로")
    parser.add_argument(
        "--max-dev", type=float, default=45.0, help="이보다 멀면 움직이지 않는다 (°)"
    )
    parser.add_argument("--velocity", type=int, default=400, help="Goal_Velocity (step/s)")
    parser.add_argument("--acceleration", type=int, default=20, help="Acceleration")
    parser.add_argument("--ref", choices=["zero", "pose"], default="zero", help="시작 자세")
    args = parser.parse_args()
    if args.velocity <= 0:
        parser.error("--velocity 0 은 최대 속도라서 쓰지 않는다")

    pose = load_pose(args.calib, "raw_zero" if args.ref == "zero" else "raw_pose")
    motors = {
        name: Motor(i, MODEL, MotorNormMode.RANGE_M100_100)
        for i, name in enumerate(JOINTS, start=1)
    }
    bus = SerialMotorsBus(port=args.port, motors=motors)
    bus.connect()
    release = True
    try:
        pos = bus.sync_read("Present_Position", normalize=False)
        print("시작 자세와 차이:", show(pos, pose))
        far = [n for n in JOINTS if abs(to_deg(wrap(pos[n] - pose[n]))) > args.max_dev]
        if far:
            raise SystemExit(f"{args.max_dev}° 넘게 벗어난 관절: {far}. 손으로 가까이 옮긴 뒤 다시")
        print("주의: Ctrl+C 로 끝내면 토크가 바로 꺼져 팔이 떨어진다.")
        if (
            input("배터리 담당 대기, 팔 주변 확인 후 y 를 입력하면 움직인다: ").strip().lower()
            != "y"
        ):
            raise SystemExit("취소")

        bus.sync_write("Goal_Velocity", dict.fromkeys(JOINTS, args.velocity), normalize=False)
        bus.sync_write("Acceleration", dict.fromkeys(JOINTS, args.acceleration), normalize=False)
        # 토크를 켜는 순간 이전 목표로 튀지 않게, 목표를 현재 위치로 먼저 맞춘다.
        goal = dict(pos)
        bus.sync_write("Goal_Position", goal, normalize=False)
        bus.enable_torque()

        period = 1.0 / FPS
        while any(goal[n] != pose[n] for n in JOINTS):
            for n in JOINTS:
                goal[n] += max(-STEP, min(STEP, pose[n] - goal[n]))
            bus.sync_write("Goal_Position", goal, normalize=False)
            time.sleep(period)
        time.sleep(SETTLE_S)

        pos = bus.sync_read("Present_Position", normalize=False)
        print("도착. 시작 자세와 차이:", show(pos, pose))
        cmd = input("Enter: 토크 켠 채 끝냄 / r: 팔(2, 3번)을 받친 뒤 토크 끄고 끝냄 > ")
        release = cmd.strip().lower() == "r"
    finally:
        # 에러나 Ctrl+C 면 release 가 True 로 남아 모든 관절의 토크를 끄고 연결을 닫는다.
        bus.disconnect(disable_torque=release)
        print("토크 끔" if release else "토크 켠 채 끝냄 (시작 자세 유지)")


if __name__ == "__main__":
    main()
