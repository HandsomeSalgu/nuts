"""서보 버스에서 응답하는 모터 ID를 확인한다 (읽기 전용).

RPi5에서 실행한다. 모터에 값을 쓰지 않는다. 토크도 바꾸지 않는다.

    conda activate lerobot
    python scan_motor_ids.py --port /dev/servo_bus

LeRobot 0.6.2 (커밋 3991580a) 기준. 버스가 쓰는 통신 속도를 하나씩 바꿔 가며
broadcast ping으로 응답하는 ID와 모델 번호를 모은다. 같은 ID가 여러 개면
응답이 섞여 오류가 나거나 하나만 보일 수 있다.
"""

import argparse

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    args = parser.parse_args()

    # 이름과 ID는 스캔에 쓰지 않는다. 모델 정의(통신 속도 목록, 모델 번호)를 얻으려고 하나만 둔다.
    bus = SerialMotorsBus(
        port=args.port, motors={"probe": Motor(1, MODEL, MotorNormMode.RANGE_M100_100)}
    )
    definition = bus._definition("probe")
    expected_model = bus._model_number(MODEL)

    # handshake=False: 등록한 모터가 있는지 확인하지 않고 포트만 연다.
    bus.connect(handshake=False)
    try:
        baudrates = sorted(
            definition.baudrates, key=lambda rate: (rate != bus.default_baudrate, rate)
        )
        print(f"{MODEL} 모델 번호: {expected_model}, 확인할 통신 속도: {baudrates}")
        for baudrate in baudrates:
            bus.set_baudrate(baudrate)
            try:
                found = bus._scan(definition)
            except Exception as e:  # 같은 ID가 겹치면 응답이 섞여 여기로 온다
                print(f"{baudrate:>8} baud: 오류 {type(e).__name__}: {e}")
                continue
            if not found:
                print(f"{baudrate:>8} baud: 응답 없음")
                continue
            for motor_id, model_nb in sorted(found.items()):
                mark = "" if model_nb == expected_model else f"  (모델 번호가 {MODEL}와 다름)"
                print(f"{baudrate:>8} baud: ID {motor_id}, 모델 번호 {model_nb}{mark}")
    finally:
        bus.set_baudrate(bus.default_baudrate)
        # disable_torque=False: 기본값(True)은 끊기 전에 모든 모터에 토크 끄기를 쓴다.
        bus.disconnect(disable_torque=False)


if __name__ == "__main__":
    main()
