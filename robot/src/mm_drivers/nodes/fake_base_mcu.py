#!/usr/bin/env python3
"""가짜 차체 MCU: 펌웨어 없이 base_bridge 를 시험한다.

pty 를 열어 그 경로를 찍고(또는 파일에 쓰고), 펌웨어가 할 일을 흉내 낸다.
  - 상태 DISABLED → ENABLE → ENABLED, DISABLE, CLEAR_FAULT (FAULT → DISABLED)
  - BASE_CMD 목표로 바퀴 각속도가 가속 제한을 두고 따라간다 (ENABLED 일 때만)
  - BASE_CMD 가 CMD_TIMEOUT 넘게 없으면 목표 0 (감속 정지, CMD_TIMEOUT_ACTIVE, 횟수 +1). 고장 아님
  - BASE_ODOM 100 Hz (카운터 u16, µs u32), BASE_STATUS 10 Hz + 바뀔 때, 켜질 때·요청 시 BASE_INFO
  - BASE_CONFIG 에 BASE_CONFIG_ACK (ENABLED 면 BUSY)
  - --stall-after 초: 그만큼 ENABLED 로 움직인 뒤 STALL_L 고장 (고장 경로 시험)

  ros2 run mm_drivers fake_base_mcu.py              # 'pty: /dev/pts/N' 을 찍는다
  ros2 run mm_drivers base_bridge.py --ros-args -p port:=/dev/pts/N

ROS 를 쓰지 않는다 (python3 로 바로 돌려도 된다).
실제 펌웨어의 동작 기준은 software-architecture 4-4.
"""

import argparse
import math
import os
import select
import sys
import time
import tty

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcu_messages as mm  # noqa: E402
from mcu_frame import FrameParser, encode_frame  # noqa: E402

COUNTS_PER_REV = 1320


class FakeBase:
    def __init__(self, stall_after: float | None):
        self.state = mm.BASE_STATUS_STATE_DISABLED
        self.faults = 0
        self.config = {
            mm.BASE_CONFIG_PARAM_CMD_TIMEOUT: 0.2,
            mm.BASE_CONFIG_PARAM_ACCEL_LIMIT: 20.0,  # [rad/s²]
        }
        self.target = [0.0, 0.0]  # [rad/s]
        self.speed = [0.0, 0.0]
        self.angle = [0.0, 0.0]  # [rad] 누적
        self.cmd_at = None
        self.timeout_active = False
        self.timeouts = 0
        self.last_seq = 0
        self.stall_after = stall_after
        self.enabled_for = 0.0
        self.t0 = time.monotonic()

    def micros(self) -> int:
        return int((time.monotonic() - self.t0) * 1e6) & 0xFFFFFFFF

    def handle(self, msg) -> list:
        """받은 메시지 → 보낼 메시지들."""
        out = []
        if isinstance(msg, mm.BaseCmd):
            self.last_seq = msg.seq
            self.cmd_at = time.monotonic()
            self.timeout_active = False
            if self.state == mm.BASE_STATUS_STATE_ENABLED:
                self.target = [msg.left / 1000.0, msg.right / 1000.0]
        elif isinstance(msg, mm.BaseCtrl):
            out += self._ctrl(msg.cmd)
        elif isinstance(msg, mm.BaseConfig):
            if self.state == mm.BASE_STATUS_STATE_ENABLED:
                result = mm.BASE_CONFIG_ACK_RESULT_BUSY
            else:
                self.config[msg.param] = msg.value
                result = mm.BASE_CONFIG_ACK_RESULT_OK
            applied = self.config.get(msg.param, 0.0)
            out.append(mm.BaseConfigAck(msg.param, result, applied))
        return out

    def _ctrl(self, cmd: int) -> list:
        before = self.state
        if cmd == mm.BASE_CTRL_CMD_ENABLE and self.state == mm.BASE_STATUS_STATE_DISABLED:
            self.state = mm.BASE_STATUS_STATE_ENABLED
            self.target = [0.0, 0.0]
        elif cmd == mm.BASE_CTRL_CMD_DISABLE and self.state != mm.BASE_STATUS_STATE_FAULT:
            self.state = mm.BASE_STATUS_STATE_DISABLED
        elif cmd == mm.BASE_CTRL_CMD_CLEAR_FAULT and self.state == mm.BASE_STATUS_STATE_FAULT:
            self.state, self.faults = mm.BASE_STATUS_STATE_DISABLED, 0
        elif cmd == mm.BASE_CTRL_CMD_REQUEST_INFO:
            return [self.info()]
        return [self.status()] if self.state != before else []

    def tick(self, dt: float) -> list:
        """시간을 dt 만큼 진행. 상태가 바뀌면 BASE_STATUS 를 돌려준다."""
        out = []
        timeout = self.config[mm.BASE_CONFIG_PARAM_CMD_TIMEOUT]
        if self.cmd_at is not None and time.monotonic() - self.cmd_at > timeout:
            if not self.timeout_active:
                self.timeout_active, self.timeouts = True, (self.timeouts + 1) & 0xFFFF
                out.append(self.status())
            self.target = [0.0, 0.0]
        if self.state != mm.BASE_STATUS_STATE_ENABLED:
            self.target = [0.0, 0.0]
            self.speed = [0.0, 0.0]
        step = self.config[mm.BASE_CONFIG_PARAM_ACCEL_LIMIT] * dt
        for i in range(2):
            self.speed[i] += max(-step, min(step, self.target[i] - self.speed[i]))
            self.angle[i] += self.speed[i] * dt
        if self.state == mm.BASE_STATUS_STATE_ENABLED and self.stall_after is not None:
            self.enabled_for += dt
            if self.enabled_for > self.stall_after:
                self.state, self.faults = mm.BASE_STATUS_STATE_FAULT, mm.BASE_STATUS_STALL_L
                self.stall_after = None
                out.append(self.status())
        return out

    def odom(self):
        counts = [int(a * COUNTS_PER_REV / (2 * math.pi)) & 0xFFFF for a in self.angle]
        return mm.BaseOdom(counts[0], counts[1], self.micros())

    def status(self):
        flags = mm.BASE_STATUS_CMD_TIMEOUT_ACTIVE if self.timeout_active else 0
        return mm.BaseStatus(self.state, self.faults, flags, 0, self.timeouts, self.last_seq)

    def info(self):
        return mm.BaseInfo(0xFA4EB45E, mm.BASE_INFO_BOARD_BASE, 1, 0, 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pty-file", help="pty 경로를 이 파일에 쓴다 (스크립트용)")
    parser.add_argument("--stall-after", type=float, help="ENABLED 로 이 초만큼 뒤 STALL_L 고장")
    args = parser.parse_args()

    master, slave = os.openpty()
    tty.setraw(master)
    tty.setraw(slave)  # 줄 단위 처리·에코 없이 바이트 그대로
    os.set_blocking(master, False)  # 아무도 안 열었을 때 버퍼가 차도 멈추지 않게 (그때는 버린다)
    path = os.ttyname(slave)
    if args.pty_file:
        with open(args.pty_file, "w", encoding="ascii") as f:
            f.write(path)
    print(f"pty: {path}", flush=True)

    base = FakeBase(args.stall_after)
    frames = FrameParser()

    def send(msgs):
        for msg in msgs:
            try:
                os.write(master, encode_frame(*mm.pack(msg)))
            except BlockingIOError:
                pass

    send([base.info(), base.status()])
    last = time.monotonic()
    next_odom = next_status = last
    try:
        while True:
            ready, _, _ = select.select([master], [], [], 0.002)
            if ready:
                try:
                    chunk = os.read(master, 4096)
                except (BlockingIOError, OSError):  # 상대가 아직 열지 않았거나 닫음
                    chunk = b""
                for msg_id, data in frames.feed(chunk):
                    msg = mm.unpack(msg_id, data)
                    if msg is not None:
                        send(base.handle(msg))
            now = time.monotonic()
            send(base.tick(now - last))
            last = now
            if now >= next_odom:
                send([base.odom()])
                next_odom += 0.01
            if now >= next_status:
                send([base.status()])
                next_status += 0.1
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
