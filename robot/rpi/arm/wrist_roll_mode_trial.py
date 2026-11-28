"""wrist_roll(ID 5) 하나의 Operating_Mode 를 바꾸고 다시 읽어 확인한다.

RPi5에서 실행한다. 이 스크립트는 모터 EEPROM 에 쓴다. 모터를 움직이지는 않는다 (토크를 켜지 않는다).

    conda activate lerobot
    python wrist_roll_mode_trial.py --mode 3

모드: 0 위치(기존 값), 1 속도(바퀴), 3 스텝(현재 위치 기준 상대 이동).
순서: 현재 값 읽기 -> 확인 Enter -> 토크 끔 + Lock 0 -> Operating_Mode 쓰기 -> Lock 1 -> 다시 읽기
버스에는 ID 5 하나만 넣어서 다른 모터에는 쓰지 않는다.
LeRobot 0.6.2 (커밋 3991580a) 기준. disable_torque() 가 Torque_Enable 0 과 Lock 0 을 쓴다.
"""

import argparse

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINT = "wrist_roll"
MOTOR_ID = 5
MODES = {0: "위치", 1: "속도", 3: "스텝"}
REGISTERS = ["Operating_Mode", "Lock", "Torque_Enable", "Present_Position"]


def read_all(bus: SerialMotorsBus) -> dict[str, int]:
    return {r: bus.read(r, JOINT, normalize=False) for r in REGISTERS}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--mode", type=int, required=True, choices=sorted(MODES))
    args = parser.parse_args()

    motors = {JOINT: Motor(MOTOR_ID, MODEL, MotorNormMode.RANGE_M100_100)}
    bus = SerialMotorsBus(port=args.port, motors=motors)
    # 모드 번호가 LeRobot 의 서보 정의와 같은지 쓰기 전에 확인한다 (통신 없음).
    defined = {v: k for k, v in bus._definition(JOINT).operating_modes.items()}
    if args.mode not in defined:
        raise SystemExit(f"모드 {args.mode} 가 서보 정의에 없다: {defined}")
    bus.connect()
    try:
        before = read_all(bus)
        print(f"{JOINT}(ID {MOTOR_ID}) 지금: {before}")
        if before["Operating_Mode"] == args.mode:
            print(f"이미 모드 {args.mode}({MODES[args.mode]})라서 쓰지 않는다.")
            return

        input(
            f"모드 {before['Operating_Mode']} -> {args.mode}({MODES[args.mode]}) 로 쓴다. "
            "토크가 꺼지니 렌치가 손으로 돌 수 있다. Enter (취소는 Ctrl+C): "
        )
        bus.disable_torque(JOINT)
        bus.write("Operating_Mode", JOINT, args.mode, normalize=False)
        # Lock 0 일 때 쓴 값이 EEPROM 에 저장된다. 다시 잠가 다른 EEPROM 값이 바뀌지 않게 한다.
        bus.write("Lock", JOINT, 1, normalize=False)

        after = read_all(bus)
        print(f"{JOINT}(ID {MOTOR_ID}) 쓴 뒤: {after}")
        ok = after["Operating_Mode"] == args.mode and after["Lock"] == 1
        print("확인 OK" if ok else "확인 실패: 위 값을 기록하고 사람과 다시 정한다.")
        print("전원을 껐다 켠 뒤 read_motor_settings.py 로 모드와 Lock 이 남았는지 확인한다.")
    finally:
        # disable_torque=False: 기본값(True)은 끊기 전에 Lock 0 을 다시 쓴다.
        bus.disconnect(disable_torque=False)


if __name__ == "__main__":
    main()
