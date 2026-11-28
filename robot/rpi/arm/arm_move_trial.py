"""shoulder_pan(ID 1) 하나만 조금 움직였다가 되돌린다 (첫 동작 시험).

RPi5에서 실행한다. 이 스크립트는 모터를 움직인다.
실행 전: 팔을 손을 떼도 떨어지지 않는 자세로 두고, 한 사람은 모터 배터리를 바로 뺄 수 있게 대기한다.

    conda activate lerobot
    python arm_move_trial.py --calib arm_calibration.yaml

순서: 현재 위치 읽기 -> 속도/가속 낮추기 -> 목표를 현재 위치로 -> 토크 켜기
      -> +step 이동 -> 원위치 -> 토크 끄기 (에러나 Ctrl+C 에도 토크를 끈다)
버스에는 ID 1 하나만 넣어서 다른 모터에는 명령이 가지 않는다.
보정 파일의 범위에서 MARGIN 만큼 안쪽이 아니면 움직이지 않는다.
LeRobot 0.6.2 (커밋 3991580a) 기준. 원시 값(0~4095)만 쓴다.
"""

import argparse
import time

import yaml
from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINT = "shoulder_pan"
MOTOR_ID = 1
STEPS = 4096
MARGIN = 114  # 보정 범위 끝에서 10° 안쪽까지만 허용
MAX_STEP = 341  # 한 번에 30° 넘게 움직이지 않는다


def move_to(bus: SerialMotorsBus, goal: int, wait: float) -> None:
    bus.write("Goal_Position", JOINT, goal, normalize=False)
    time.sleep(wait)
    now = bus.read("Present_Position", JOINT, normalize=False)
    error = goal - now
    print(f"  목표 {goal}  실제 {now}  오차 {error} ({error * 360 / STEPS:.2f}°)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--calib", default="arm_calibration.yaml", help="보정 파일 경로")
    parser.add_argument("--step", type=int, default=57, help="움직일 원시 값 (57 = 약 5°)")
    parser.add_argument("--velocity", type=int, default=150, help="Goal_Velocity (step/s)")
    parser.add_argument("--acceleration", type=int, default=10, help="Acceleration")
    parser.add_argument(
        "--wait", type=float, help="이동 후 기다릴 시간(초). 없으면 거리 / 속도 + 1초"
    )
    args = parser.parse_args()

    if not 0 < abs(args.step) <= MAX_STEP:
        parser.error(f"--step 은 1~{MAX_STEP} 사이 (음수면 반대 방향)")
    if args.velocity <= 0:
        parser.error("--velocity 0 은 최대 속도라서 쓰지 않는다")
    # 2초 고정일 때 341칸(150 step/s)은 다 가기 전에 읽어 오차가 4° 넘게 나왔다.
    # 1초는 가속/감속 구간 여유.
    wait = args.wait if args.wait is not None else abs(args.step) / args.velocity + 1.0

    with open(args.calib, encoding="utf-8") as f:
        calib = yaml.safe_load(f)["joints"][JOINT]
    if calib["id"] != MOTOR_ID or calib["raw_min"] >= calib["raw_max"]:
        raise SystemExit(f"보정 파일의 {JOINT} 값이 예상과 다르다: {calib}")
    low, high = calib["raw_min"] + MARGIN, calib["raw_max"] - MARGIN

    motors = {JOINT: Motor(MOTOR_ID, MODEL, MotorNormMode.RANGE_M100_100)}
    bus = SerialMotorsBus(port=args.port, motors=motors)
    bus.connect()
    try:
        start = bus.read("Present_Position", JOINT, normalize=False)
        target = start + args.step
        print(f"{JOINT}(ID {MOTOR_ID}) 현재 {start} -> 목표 {target}, 허용 범위 {low}~{high}")
        if not (low <= start <= high and low <= target <= high):
            print("허용 범위 밖이라 움직이지 않는다.")
            return

        input("배터리 담당 대기, 팔 주변 확인 후 Enter (취소는 Ctrl+C): ")
        bus.write("Goal_Velocity", JOINT, args.velocity, normalize=False)
        bus.write("Acceleration", JOINT, args.acceleration, normalize=False)
        # 토크를 켜는 순간 이전 목표로 튀지 않게, 목표를 현재 위치로 먼저 맞춘다.
        bus.write("Goal_Position", JOINT, start, normalize=False)
        bus.enable_torque(JOINT)
        print(f"토크 켬. 이동 (대기 {wait:.1f}초):")
        move_to(bus, target, wait)
        print("원위치:")
        move_to(bus, start, wait)
    finally:
        # disable_torque=True: 에러나 Ctrl+C 로 끝나도 토크를 끄고 연결을 닫는다.
        bus.disconnect(disable_torque=True)
        print("토크 끔")


if __name__ == "__main__":
    main()
