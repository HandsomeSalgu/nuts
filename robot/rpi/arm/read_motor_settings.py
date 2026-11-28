"""모터 5개에 저장된 설정을 읽어 출력한다 (읽기 전용).

RPi5에서 실행한다. 모터에 값을 쓰지 않는다. 토크도 바꾸지 않는다.

    conda activate lerobot
    python read_motor_settings.py --port /dev/servo_bus

이전 팀이 남긴 설정(동작 모드, 잠금, 기준점 오프셋, 위치 제한, 게인 등)을 확인해
보정 기준을 기록하고, 팔을 움직이기 전에 모드와 위치 제한을 확인하는 데 쓴다.
LeRobot 0.6.2 (커밋 3991580a) 기준. 모델에 없는 레지스터는 '없음'으로 표시한다.
"""

import argparse

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
REGISTERS = [
    "Torque_Enable",
    "Operating_Mode",
    "Lock",
    "Homing_Offset",
    "Min_Position_Limit",
    "Max_Position_Limit",
    "Present_Position",
    "P_Coefficient",
    "I_Coefficient",
    "D_Coefficient",
    "Acceleration",
    "Maximum_Acceleration",
    "Goal_Velocity",
    "Max_Torque_Limit",
    "Protection_Current",
    "Overload_Torque",
    "Present_Voltage",
    "Present_Temperature",
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    args = parser.parse_args()

    motors = {
        name: Motor(i, MODEL, MotorNormMode.RANGE_M100_100)
        for i, name in enumerate(JOINTS, start=1)
    }
    bus = SerialMotorsBus(port=args.port, motors=motors)

    # handshake=True: ID 1~5가 모두 응답하는지, 펌웨어가 같은지 읽어서 확인한다 (쓰기 없음).
    bus.connect()
    try:
        header = "  ".join(f"{name}({motors[name].id})".rjust(16) for name in JOINTS)
        print(f"{'register':<22}  {header}")
        for register in REGISTERS:
            if not bus._has_register(JOINTS[0], register):
                print(f"{register:<22}  {'없음'.rjust(16)}")
                continue
            try:
                values = bus.sync_read(register, normalize=False)
            except Exception as e:
                print(f"{register:<22}  오류 {type(e).__name__}: {e}")
                continue
            row = "  ".join(f"{values[name]:>16}" for name in JOINTS)
            print(f"{register:<22}  {row}")
    finally:
        # disable_torque=False: 기본값(True)은 끊기 전에 모든 모터에 토크 끄기를 쓴다.
        bus.disconnect(disable_torque=False)


if __name__ == "__main__":
    main()
