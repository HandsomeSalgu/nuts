"""모터 하나의 Homing_Offset 을 바꿔 지금 자세의 위치 값을 목표로 옮긴다 (172 리뷰 1).

RPi5에서 실행한다. 이 스크립트는 모터 EEPROM 에 쓴다. 모터를 움직이지는 않는다 (토크를 켜지 않는다).

    conda activate lerobot
    python homing_offset_trial.py --id 4 --target 2041

쓰기 전에 관절을 기준 자세(4번: 아래팔과 일직선)로 맞추고 쓰는 동안 그대로 잡고 있는다.
순서: 현재 값 읽기 -> 새 offset 계산/출력 -> 확인 Enter -> 토크 끔 + Lock 0 -> Homing_Offset 쓰기
-> Lock 1 -> 다시 읽어 Present_Position 이 목표 근처인지 확인
버스에는 --id 하나만 넣어서 다른 모터에는 쓰지 않는다.
LeRobot 0.6.2 (커밋 3991580a) 기준. Feetech 은 present = actual + sign * offset (sign = -1),
Homing_Offset 은 sign_magnitude bit 11 이라 -2047~2047 만 쓸 수 있다.
"""

import argparse

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINT = "joint"
STEPS = 4096
MAX_OFFSET = 2047
TOLERANCE = 10  # 쓰는 동안 손이 조금 움직여도 되는 범위(칸, 약 0.9도)
REGISTERS = ["Homing_Offset", "Present_Position", "Lock", "Torque_Enable", "Operating_Mode"]


def read_all(bus: SerialMotorsBus) -> dict[str, int]:
    return {r: bus.read(r, JOINT, normalize=False) for r in REGISTERS}


def wrap(steps: int) -> int:
    """[-2048, 2048) 로 접는다."""
    return (steps + STEPS // 2) % STEPS - STEPS // 2


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--id", type=int, required=True, choices=[1, 2, 3, 4])
    parser.add_argument("--target", type=int, required=True, help="기준 자세에서 읽혀야 할 값")
    args = parser.parse_args()
    if not 0 <= args.target < STEPS:
        raise SystemExit(f"--target 은 0~{STEPS - 1}: {args.target}")

    motors = {JOINT: Motor(args.id, MODEL, MotorNormMode.RANGE_M100_100)}
    bus = SerialMotorsBus(port=args.port, motors=motors)
    # 부호 규칙과 레지스터 형식이 이 스크립트의 가정과 같은지 쓰기 전에 확인한다 (통신 없음).
    definition = bus._definition(JOINT)
    reg = definition.register("homing_offset")
    if (reg.encoding, reg.sign_bit) != ("sign_magnitude", 11):
        raise SystemExit(f"Homing_Offset 형식이 다르다: {reg.encoding}, bit {reg.sign_bit}")
    sign = definition.homing_offset_sign
    if sign != -1:
        raise SystemExit(f"homing_offset_sign 이 -1 이 아니다: {sign}")

    bus.connect()
    try:
        before = read_all(bus)
        print(f"ID {args.id} 지금: {before}")
        if before["Torque_Enable"] != 0:
            raise SystemExit("토크가 켜져 있다. 다른 프로그램을 끄고 다시 실행한다.")
        if before["Operating_Mode"] != 0:
            raise SystemExit(f"위치 모드(0)가 아니다: {before['Operating_Mode']}")

        # present = actual + sign * offset -> 새 offset = 옛 offset + sign * (목표 - 지금)
        shift = wrap(args.target - before["Present_Position"])
        new_offset = before["Homing_Offset"] + sign * shift
        if abs(new_offset) > MAX_OFFSET:
            raise SystemExit(f"새 offset {new_offset} 이 ±{MAX_OFFSET} 밖이다. 사람과 다시 정한다.")

        input(
            f"Present_Position {before['Present_Position']} -> {args.target} "
            f"({shift:+d}칸, {shift * 360 / STEPS:+.1f}도) 가 되도록 "
            f"Homing_Offset {before['Homing_Offset']} -> {new_offset} 로 쓴다. "
            "관절을 기준 자세로 잡은 채 Enter (취소는 Ctrl+C): "
        )
        bus.disable_torque(JOINT)
        bus.write("Homing_Offset", JOINT, new_offset, normalize=False)
        # Lock 0 일 때 쓴 값이 EEPROM 에 저장된다. 다시 잠가 다른 EEPROM 값이 바뀌지 않게 한다.
        bus.write("Lock", JOINT, 1, normalize=False)

        after = read_all(bus)
        print(f"ID {args.id} 쓴 뒤: {after}")
        error = wrap(after["Present_Position"] - args.target)
        ok = after["Homing_Offset"] == new_offset and after["Lock"] == 1 and abs(error) <= TOLERANCE
        print(f"목표와 차이 {error:+d}칸")
        print("확인 OK" if ok else "확인 실패: 위 값을 기록하고 사람과 다시 정한다.")
        print("손으로 양 끝까지 움직여 read_motor_positions.py 로 범위를 확인한다.")
    finally:
        # disable_torque=False: 기본값(True)은 끊기 전에 Lock 0 을 다시 쓴다.
        bus.disconnect(disable_torque=False)


if __name__ == "__main__":
    main()
