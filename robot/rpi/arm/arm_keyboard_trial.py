"""키보드로 관절 5개를 조금씩 움직여 본다 (시험용).

RPi5에서 SSH 터미널로 실행한다. 이 스크립트는 모터를 움직인다.
실행 전: 한 사람은 모터 배터리를 바로 뺄 수 있게 대기한다.

    conda activate lerobot
    python arm_keyboard_trial.py --calib arm_calibration.yaml

    관절:   1  2  3  4  5
      +  :  q  w  e  r  t
      -  :  a  s  d  f  g
    나가기: x (팔을 받친 뒤 Enter 로 토크를 끈다)

- 한 번 누르면 STEP(약 2°)씩 목표를 옮긴다. 목표가 실제 위치보다 MAX_LEAD 넘게 앞서면 무시해서,
  키를 떼면 곧 멈춘다.
- 관절 1~4는 보정 범위에서 MARGIN 안쪽, 5는 0~4095 에서 MARGIN 안쪽으로 제한한다.
  범위 밖에서 시작한 관절은 범위 쪽으로만 움직인다.
- 토크를 켜기 전에 목표를 현재 위치로 맞춘다.
  에러나 Ctrl+C 로 끝나면 바로 토크를 끈다 (팔이 떨어진다).
- SSH 가 끊기면 프로그램이 죽고 모터는 마지막 목표에서 토크가 켜진 채 남는다. 그때는 배터리를 뺀다.
LeRobot 0.6.2 (커밋 3991580a) 기준. 원시 값(0~4095)만 쓴다.
"""

import argparse
import curses
import math

import yaml
from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
KEYS = {
    "q": ("shoulder_pan", 1),
    "a": ("shoulder_pan", -1),
    "w": ("shoulder_lift", 1),
    "s": ("shoulder_lift", -1),
    "e": ("elbow_flex", 1),
    "d": ("elbow_flex", -1),
    "r": ("wrist_flex", 1),
    "f": ("wrist_flex", -1),
    "t": ("wrist_roll", 1),
    "g": ("wrist_roll", -1),
}
STEPS = 4096
HALF = STEPS // 2
STEP = 23  # 키 한 번에 약 2°
MAX_LEAD = 57  # 목표가 실제 위치보다 5° 넘게 앞서지 않게 한다
MARGIN = 114  # 범위 끝에서 10° 안쪽까지만 허용


def wrap(delta: int) -> int:
    """원시 값 차이를 [-2048, 2048) 로 접는다."""
    return (delta + HALF) % STEPS - HALF


def outside(value: int, low: int, high: int) -> int:
    """범위 밖으로 벗어난 거리. 범위 안이면 0."""
    return max(low - value, 0, value - high)


def load_limits(path: str) -> tuple[dict, dict[str, tuple[int, int]]]:
    with open(path, encoding="utf-8") as f:
        calib = yaml.safe_load(f)["joints"]
    limits = {}
    for i, name in enumerate(JOINTS, start=1):
        if calib[name]["id"] != i:
            raise SystemExit(f"보정 파일의 {name} ID가 {i}가 아니다: {calib[name]}")
        if "raw_min" in calib[name]:
            limits[name] = (calib[name]["raw_min"] + MARGIN, calib[name]["raw_max"] - MARGIN)
        else:  # wrist_roll: 범위가 없어서 위치 모드의 한 바퀴(0~4095) 안쪽으로 둔다
            limits[name] = (MARGIN, STEPS - 1 - MARGIN)
    return calib, limits


def put(stdscr, row: int, text: str) -> None:
    """한 줄을 쓴다. 창이 작아 넘치는 부분은 버린다 (넘치면 curses 가 에러를 낸다)."""
    height, width = stdscr.getmaxyx()
    if row < height:
        try:
            stdscr.addstr(row, 0, text[: width - 1])
        except curses.error:
            pass


def run(stdscr, bus: SerialMotorsBus, calib: dict, limits: dict, goal: dict) -> None:
    curses.curs_set(0)
    stdscr.timeout(100)  # 키를 0.1초 기다리고, 없으면 화면만 새로 그린다
    message = ""
    while True:
        pos = bus.sync_read("Present_Position", normalize=False)
        stdscr.erase()
        put(stdscr, 0, "+ q w e r t / - a s d f g")
        put(stdscr, 1, "quit: x, then hold arm (joint 2, 3) and Enter. Ctrl+C drops the arm")
        put(stdscr, 2, f"{'joint':<16}{'now':>6}{'goal':>6}{'deg':>8}  limit")
        for row, name in enumerate(JOINTS, start=3):
            c = calib[name]
            deg = math.degrees(c["sign"] * wrap(pos[name] - c["raw_zero"]) * 2 * math.pi / STEPS)
            low, high = limits[name]
            put(stdscr, row, f"{name:<16}{pos[name]:>6}{goal[name]:>6}{deg:>8.1f}  {low}~{high}")
        put(stdscr, 9, message)
        stdscr.refresh()

        key = stdscr.getch()
        if key == -1:
            continue
        ch = chr(key) if 0 <= key < 256 else ""
        if ch == "x":
            return
        if ch not in KEYS:
            continue
        name, direction = KEYS[ch]
        new = goal[name] + direction * STEP
        low, high = limits[name]
        if outside(new, low, high) > outside(goal[name], low, high):
            message = f"{name}: at limit"
        elif abs(new - pos[name]) > MAX_LEAD:
            message = f"{name}: waiting for motor"
        else:
            bus.write("Goal_Position", name, new, normalize=False)
            goal[name] = new
            message = ""


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--calib", default="arm_calibration.yaml", help="보정 파일 경로")
    parser.add_argument("--velocity", type=int, default=200, help="Goal_Velocity (step/s)")
    parser.add_argument("--acceleration", type=int, default=10, help="Acceleration")
    args = parser.parse_args()
    if args.velocity <= 0:
        parser.error("--velocity 0 은 최대 속도라서 쓰지 않는다")

    calib, limits = load_limits(args.calib)
    motors = {
        name: Motor(i, MODEL, MotorNormMode.RANGE_M100_100)
        for i, name in enumerate(JOINTS, start=1)
    }
    bus = SerialMotorsBus(port=args.port, motors=motors)
    bus.connect()
    try:
        goal = bus.sync_read("Present_Position", normalize=False)
        print("현재 위치:", goal)
        print("조작: 관절 1~5  + q w e r t / - a s d f g")
        print("나가기: x -> 팔(특히 2, 3번)을 손으로 받친다 -> Enter 로 토크를 끈다")
        print("주의: Ctrl+C 로 끝내면 토크가 바로 꺼져 팔이 떨어진다. 나갈 때는 x 를 쓴다.")
        input("배터리 담당 대기, 팔 주변 확인 후 Enter 로 토크를 켠다 (취소는 Ctrl+C): ")
        bus.sync_write("Goal_Velocity", dict.fromkeys(JOINTS, args.velocity), normalize=False)
        bus.sync_write("Acceleration", dict.fromkeys(JOINTS, args.acceleration), normalize=False)
        # 토크를 켜는 순간 이전 목표로 튀지 않게, 목표를 현재 위치로 먼저 맞춘다.
        for name in JOINTS:
            bus.write("Goal_Position", name, goal[name], normalize=False)
        bus.enable_torque()
        curses.wrapper(run, bus, calib, limits, goal)
        input("팔(특히 2, 3번)을 손으로 받친 뒤 Enter 로 토크를 끈다: ")
    finally:
        # disable_torque=True: 에러나 Ctrl+C 로 끝나도 모든 관절의 토크를 끄고 연결을 닫는다.
        bus.disconnect(disable_torque=True)
        print("토크 끔")


if __name__ == "__main__":
    main()
