#!/usr/bin/env python3
"""설비 NUCLEO #1 시험 도구: 게이트웨이 PC 에서 EQ_* 명령을 보내고 상태를 찍는다.

게이트웨이(equipment/gateway)의 SerialEquipment 가 생기기 전 첫 구동 시험용이다.
프레임·메시지 코드는 robot/src/mm_drivers/nodes 의 mcu_frame.py·mcu_messages.py
(interfaces/mcu/messages.yaml 생성)를 그대로 쓴다.
pyserial 이 필요하다 (`pip install pyserial` 또는 `uv run --with pyserial`).

  python3 firmware/equip_fw/tools/equip_cli.py --port /dev/ttyACM0      # 윈도우는 COM5 등
  > enable / home / run 2.0 / stop / park / disable / clear / info
  > config DWELL_MS 1000 / watch 5 (5초 동안 상태 찍기) / quit
"""

import argparse
import os
import sys
import threading
import time
from pathlib import Path

NODES = Path(__file__).resolve().parents[3] / "robot/src/mm_drivers/nodes"
sys.path.insert(0, str(NODES))
import mcu_messages as mm  # noqa: E402
from mcu_frame import FrameParser, encode_frame  # noqa: E402

MODES = {0: "NO_HOME", 1: "HOMING", 2: "IDLE", 3: "RUNNING", 4: "PARKING"}
STATES = {0: "DISABLED", 1: "ENABLED", 2: "FAULT"}
FAULTS = {
    0: "-",
    1: "HOMING_TIMEOUT",
    2: "HOME_SWITCH_DURING_RUN",
    3: "TRAVEL_LIMIT",
    4: "SERIAL_FRAME_ERRORS",
}
MOTIONS = {0: "STOP", 1: "ACCEL", 2: "CONST", 3: "DECEL"}
ACK_NAMES = {0: "OK", 1: "모르는 번호", 2: "범위 밖", 3: "운전 중이라 거절"}
CTRL = {
    "enable": mm.EQ_CTRL_CMD_ENABLE,
    "disable": mm.EQ_CTRL_CMD_DISABLE,
    "clear": mm.EQ_CTRL_CMD_CLEAR_FAULT,
    "info": mm.EQ_CTRL_CMD_REQUEST_INFO,
}
ACTIONS = {
    "home": mm.EQ_CMD_ACTION_HOME,
    "run": mm.EQ_CMD_ACTION_RUN,
    "stop": mm.EQ_CMD_ACTION_STOP,
    "park": mm.EQ_CMD_ACTION_PARK,
}
CONFIG = {
    name[len("EQ_CONFIG_PARAM_") :]: value
    for name, value in vars(mm).items()
    if name.startswith("EQ_CONFIG_PARAM_")
}
HOME_ERROR_NONE = -32768


class Link:
    def __init__(self, port: str, baud: int):
        import serial  # 설치가 필요하다 (위 설명)

        self.serial = serial.Serial(port, baud, timeout=0.05)
        self.parser = FrameParser()
        self.status = None
        self.watch_until = 0.0
        self.alive = True
        threading.Thread(target=self._read, daemon=True).start()

    def send(self, msg):
        self.serial.write(encode_frame(*mm.pack(msg)))

    def _read(self):
        while self.alive:
            for msg_id, data in self.parser.feed(self.serial.read(256)):
                try:
                    msg = mm.unpack(msg_id, data)
                except ValueError as err:
                    print(f"  버림: {err}")
                    continue
                self._show(msg)

    def _show(self, msg):
        watching = time.monotonic() < self.watch_until
        if isinstance(msg, mm.EqStatus):
            old = self.status
            self.status = msg
            if old is None or msg[:5] != old[:5] or watching:
                flags = [name for name, bit in (("HOMED", 1), ("PARKED", 2)) if msg.flags & bit]
                err = "-" if msg.home_error == HOME_ERROR_NONE else msg.home_error
                print(
                    f"  상태 {STATES.get(msg.state)} {MODES.get(msg.mode)} "
                    f"고장 {FAULTS.get(msg.fault)} {' '.join(flags)} 원점오차 {err}"
                )
        elif isinstance(msg, mm.EqPos) and watching:
            motion = MOTIONS[(msg.pos_flags & mm.EQ_POS_MOTION) >> mm.EQ_POS_MOTION_SHIFT]
            direction = "-" if msg.pos_flags & mm.EQ_POS_DIR_NEG else "+"
            switch = " 스위치" if msg.pos_flags & mm.EQ_POS_HOME_SWITCH else ""
            print(f"  위치 {msg.position} 스텝, {msg.step_hz} Hz {direction} {motion}{switch}")
        elif isinstance(msg, mm.EqInfo):
            dirty = "-dirty" if msg.dirty else ""
            print(f"  펌웨어 {msg.git:08x}{dirty}, 보드 {msg.board}, 판 {msg.proto}")
        elif isinstance(msg, mm.EqConfigAck):
            name = next((k for k, v in CONFIG.items() if v == msg.param), hex(msg.param))
            print(f"  설정 {name}: {ACK_NAMES.get(msg.result)}, 지금 값 {msg.applied}")


def run_line(link: Link, words: list[str]) -> bool:
    cmd = words[0].lower()
    if cmd in ("quit", "exit", "q"):
        return False
    if cmd in CTRL:
        link.send(mm.EqCtrl(CTRL[cmd]))
    elif cmd in ACTIONS:
        rps = float(words[1]) if cmd == "run" and len(words) > 1 else 0.0
        link.send(mm.EqCmd(ACTIONS[cmd], round(rps * 100), 1))
    elif cmd == "config" and len(words) == 3 and words[1].upper() in CONFIG:
        link.send(mm.EqConfig(CONFIG[words[1].upper()], 0, int(words[2])))
    elif cmd == "watch":
        link.watch_until = time.monotonic() + (float(words[1]) if len(words) > 1 else 5.0)
    else:
        print("  명령: enable home run <rps> stop park disable clear info")
        print("        config <이름> <값> | watch [초] | quit")
        print(f"  설정 이름: {', '.join(CONFIG)}")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", required=True, help="NUCLEO #1 가상 COM (/dev/ttyACM0, COM5)")
    parser.add_argument("--baud", type=int, default=921600)
    args = parser.parse_args()
    link = Link(args.port, args.baud)
    link.send(mm.EqCtrl(mm.EQ_CTRL_CMD_REQUEST_INFO))
    print("명령을 입력한다 (help). 끝내도 DISABLE 은 보내지 않는다 (설비는 마지막 명령대로 돈다)")
    try:
        while True:
            line = input("> ").split()
            if line and not run_line(link, line):
                break
    except (EOFError, KeyboardInterrupt):
        pass
    link.alive = False
    os._exit(0)


if __name__ == "__main__":
    main()
