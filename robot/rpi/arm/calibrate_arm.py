"""로봇팔 보정값을 기록한다 (읽기 전용).

RPi5에서 실행한다. 모터에 값을 쓰지 않는다. 토크도 바꾸지 않는다.
팔은 손으로 움직이고, Enter로 단계를 넘긴다.

    conda activate lerobot
    python calibrate_arm.py --port /dev/servo_bus --output arm_calibration.yaml

기준은 so101_new_calib (robot_description 의 so101_arm.xacro): 관절 0 rad = 가동범위 가운데.
1. 기준 자세(정면, 위팔 수직, 아래팔 앞으로 수평, 손목 일직선)로 팔을 잡고 Enter
2. 관절 1~4를 한쪽 끝에서 반대쪽 끝까지 천천히 움직이고 Enter

raw_zero 는 관절 1~4는 범위 가운데(--zero-from pose 면 기준 자세 값),
wrist_roll 은 기준 자세 값이다.
sign 은 LeRobot 규칙(원시 값이 커지는 쪽이 +, drive_mode 0)대로 +1 로 둔다.
시뮬레이터와 비교해 확인한다.
원시 값이 4095 와 0 사이를 넘어가도 이어서 센다.
LeRobot 0.6.2 (커밋 3991580a) 기준.
"""

import argparse
import datetime
import math
import select
import sys
import time

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
RANGE_JOINTS = JOINTS[:4]  # wrist_roll 은 한 바퀴를 다 돌아서 범위를 재지 않는다
STEPS = 4096
HALF = STEPS // 2
# so101_arm.xacro 의 <limit> (rad). 결과 비교용
URDF_LIMITS = {
    "shoulder_pan": (-1.91986, 1.91986),
    "shoulder_lift": (-1.74533, 1.74533),
    "elbow_flex": (-1.69, 1.69),
    "wrist_flex": (-1.65806, 1.65806),
    "wrist_roll": (-2.74385, 2.84121),
}


def wrap(delta: int) -> int:
    """원시 값 차이를 [-2048, 2048) 로 접는다."""
    return (delta + HALF) % STEPS - HALF


def to_rad(steps: float) -> float:
    return steps * 2 * math.pi / STEPS


def enter_pressed() -> bool:
    ready, _, _ = select.select([sys.stdin], [], [], 0)
    if ready:
        sys.stdin.readline()
        return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--period", type=float, default=0.05, help="읽기 간격(초)")
    parser.add_argument("--zero-from", choices=["mid", "pose"], default="mid")
    parser.add_argument("--output", help="YAML 저장 경로 (없으면 화면에만 출력)")
    args = parser.parse_args()

    motors = {
        name: Motor(i, MODEL, MotorNormMode.RANGE_M100_100)
        for i, name in enumerate(JOINTS, start=1)
    }
    bus = SerialMotorsBus(port=args.port, motors=motors)

    # handshake=True: ID 1~5가 모두 응답하는지, 펌웨어가 같은지 읽어서 확인한다 (쓰기 없음).
    bus.connect()
    try:
        homing = bus.sync_read("Homing_Offset", normalize=False)

        input("1) 기준 자세로 팔을 잡고 Enter: ")
        pose = bus.sync_read("Present_Position", normalize=False)
        print("   기준 자세 원시 값:", pose)

        print("2) 관절 1~4를 한쪽 끝에서 반대쪽 끝까지 천천히 움직이고, 끝나면 Enter")
        # 기준 자세 값에서 시작해 4095/0 경계를 넘어도 이어서 센다.
        last = dict(pose)
        cont = {name: pose[name] for name in RANGE_JOINTS}
        low, high = dict(cont), dict(cont)
        while not enter_pressed():
            now = bus.sync_read("Present_Position", normalize=False)
            for name in RANGE_JOINTS:
                cont[name] += wrap(now[name] - last[name])
                low[name] = min(low[name], cont[name])
                high[name] = max(high[name], cont[name])
            last = now
            row = "  ".join(f"{name} {low[name]}~{high[name]}" for name in RANGE_JOINTS)
            print(f"\r   {row}", end="", flush=True)
            time.sleep(args.period)
        print()
    finally:
        # disable_torque=False: 기본값(True)은 끊기 전에 모든 모터에 토크 끄기를 쓴다.
        bus.disconnect(disable_torque=False)

    today = datetime.date.today().isoformat()
    lines = [
        "# 로봇팔 보정값. robot/rpi/arm/calibrate_arm.py 로 생성",
        "# rad = sign * wrap(raw - raw_zero) * 2*pi / 4096, wrap 은 [-2048, 2048) 로 접기",
        "# 기준: so101_new_calib (0 rad = 가동범위 가운데). sign 은 시뮬레이터와 비교 전",
        "calibration_version: 1",
        f'date: "{today}"',
        f"zero_from: {args.zero_from}",
        "joints:",
    ]
    print(f"\n{'관절':<14}{'기준자세':>9}{'범위가운데':>11}{'차이(deg)':>11}  rad 범위 / URDF 범위")
    for name in JOINTS:
        lines += [f"  {name}:", f"    id: {motors[name].id}"]
        if name in RANGE_JOINTS:
            mid = (low[name] + high[name]) / 2
            zero = round(mid) if args.zero_from == "mid" else pose[name]
            diff_deg = math.degrees(to_rad(pose[name] - mid))
            rad_min, rad_max = to_rad(low[name] - zero), to_rad(high[name] - zero)
            urdf_lo, urdf_hi = URDF_LIMITS[name]
            note = "  <- 10° 이상 차이, 끝까지 움직였는지 확인" if abs(diff_deg) > 10 else ""
            print(
                f"{name:<14}{pose[name]:>9}{mid:>11.1f}{diff_deg:>11.1f}  "
                f"{rad_min:.2f}~{rad_max:.2f} / {urdf_lo:.2f}~{urdf_hi:.2f}{note}"
            )
            lines += [
                f"    raw_zero: {zero % STEPS}",
                "    sign: 1",
                f"    raw_min: {low[name] % STEPS}",
                f"    raw_max: {high[name] % STEPS}",
                f"    rad_min: {rad_min:.4f}",
                f"    rad_max: {rad_max:.4f}",
            ]
        else:
            print(f"{name:<14}{pose[name]:>9}  범위 없음 (기준 자세를 0으로 씀)")
            lines += [
                f"    raw_zero: {pose[name]}",
                "    sign: 1",
                "    # 범위 없음 (한 바퀴를 다 돈다)",
            ]
        lines += [
            f"    raw_pose: {pose[name]}  # 기준 자세에서 읽은 값",
            f"    homing_offset: {homing[name]}  # 보정 당시 EEPROM 값",
        ]

    text = "\n".join(lines) + "\n"
    print("\n" + text)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text)
        print("저장:", args.output)


if __name__ == "__main__":
    main()
