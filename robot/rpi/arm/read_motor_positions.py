"""모터 5개의 현재 위치(원시 값)를 주기적으로 읽어 출력한다 (읽기 전용).

RPi5에서 실행한다. 모터에 값을 쓰지 않는다. 토크도 바꾸지 않는다.

    conda activate lerobot
    python read_motor_positions.py --port /dev/servo_bus

Ctrl+C로 끝내면 관절별 최소/최대 값을 출력한다.
LeRobot 0.6.2 (커밋 3991580a) 기준. 캘리브레이션 전이라 normalize=False 로 0~4095 원시 값을 읽는다.
관절 이름과 ID는 LeRobot SO-101 순서(그리퍼 제외)를 가정한다. 실제 대응은 손으로 움직여 확인한다.
"""

import argparse
import time

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--period", type=float, default=0.2, help="읽기 간격(초)")
    args = parser.parse_args()

    motors = {
        name: Motor(i, MODEL, MotorNormMode.RANGE_M100_100)
        for i, name in enumerate(JOINTS, start=1)
    }
    bus = SerialMotorsBus(port=args.port, motors=motors)

    # handshake=True: ID 1~5가 모두 응답하는지, 펌웨어가 같은지 읽어서 확인한다 (쓰기 없음).
    bus.connect()
    try:
        torque = bus.sync_read("Torque_Enable", normalize=False)
        print(
            "토크 상태 (1=켜짐, 0=꺼짐):",
            {f"{name}(ID {motors[name].id})": v for name, v in torque.items()},
        )
        print("손으로 움직일 때 토크가 켜진 관절은 억지로 움직이지 않는다.\n")

        header = "  ".join(f"{name}({motors[name].id})".rjust(16) for name in JOINTS)
        print(f"{'time':>6}  {header}")
        start = time.monotonic()
        low: dict[str, int] = {}
        high: dict[str, int] = {}
        while True:
            pos = bus.sync_read("Present_Position", normalize=False)
            for name, value in pos.items():
                low[name] = min(low.get(name, value), value)
                high[name] = max(high.get(name, value), value)
            row = "  ".join(f"{pos[name]:>16}" for name in JOINTS)
            print(f"{time.monotonic() - start:6.1f}  {row}")
            time.sleep(args.period)
    except KeyboardInterrupt:
        print("\n관절별 최소 / 최대 / 범위:")
        for name in JOINTS:
            if name in low:
                lo, hi = low[name], high[name]
                print(f"  {name}(ID {motors[name].id}): {lo} / {hi} / {hi - lo}")
    finally:
        # disable_torque=False: 기본값(True)은 끊기 전에 모든 모터에 토크 끄기를 쓴다.
        bus.disconnect(disable_torque=False)


if __name__ == "__main__":
    main()
