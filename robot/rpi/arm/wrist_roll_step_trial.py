"""스텝 모드의 wrist_roll(ID 5)에 상대 이동 명령을 보내고 바퀴 수를 센다.

RPi5에서 실행한다. 이 스크립트는 모터를 움직인다 (여러 바퀴).
실행 전: 렌치는 공중(볼트/물체 없음), 렌치에 테이프 표시,
한 사람은 모터 배터리를 바로 뺄 수 있게 대기.
먼저 wrist_roll_mode_trial.py --mode 3 으로 스텝 모드로 바꿔 둔다. 모드가 3이 아니면 안 움직인다.

    tmux new -s step   # SSH 가 끊겨도 스크립트가 죽지 않게 (끊기면 finally 의 토크 끄기도 못 한다)
    conda activate lerobot
    python wrist_roll_step_trial.py --turns 0.25                    # 시험 A (1/4 -> 1 -> 3)
    python wrist_roll_step_trial.py --turns 1 --then-turns 0.5 --then-after 5   # 시험 B
    python wrist_roll_step_trial.py --turns 3                       # 시험 C (도는 중 USB 분리)
    python wrist_roll_step_trial.py --turns 7                       # 시험 D (다음은 7.9997)

순서: 모드/부호 확인 -> 속도/가속 낮추기 -> 토크 켜기 -> 1초 동안 움직이지 않는지 확인
      -> 확인 Enter -> Goal_Position 에 상대 칸 수 쓰기 -> 위치를 계속 읽어 바퀴 수 누적
      -> 멈추면 결과 출력 -> 토크 끔 (에러나 Ctrl+C 에도 토크를 끈다)
스텝 모드에서 Goal_Position 은 '현재 위치 기준 상대 이동'으로 알려져 있다 (이 시험으로 확인).
그래서 다른 스크립트처럼 '목표를 현재 위치로 맞추기'를 하면 그만큼 돌아 버린다. 여기선 안 한다.
Present_Position 은 0~4095 로 돌아가므로, 읽는 간격 사이에 반 바퀴 넘게 돌지 않는 속도에서만
바퀴 수가 맞다.
버스에는 ID 5 하나만 넣는다. LeRobot 0.6.2 (커밋 3991580a, rustypot 버스) 기준. 원시 값만 쓴다.
"""

import argparse
import time

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

MODEL = "sts3215"
JOINT = "wrist_roll"
MOTOR_ID = 5
STEP_MODE = 3
STEPS = 4096  # 1바퀴
MAX_STEPS = 32767  # Goal_Position 은 부호 bit15 라서 크기 15비트 (약 8바퀴 미만)
MAX_VELOCITY = 1000  # step/s, 첫 시험은 이보다 빠르게 돌리지 않는다
STILL_STEPS = 20  # 토크를 켠 뒤 1초 동안 이보다 많이 움직이면 멈춘다 (약 1.8°)
POLL = 0.02  # 위치 읽기 간격(초)
SETTLE = 1.0  # 위치가 이만큼 바뀌지 않으면 멈춘 것으로 본다(초)
JITTER = 2  # 이 칸 수 이하의 변화는 멈춘 상태의 떨림으로 본다


def turns_to_steps(turns: float) -> int:
    return round(turns * STEPS)


class TurnCounter:
    """0~4095 로 돌아가는 Present_Position 을 이어 붙여 시작점 기준 누적 칸 수를 센다."""

    def __init__(self, start: int) -> None:
        self.prev = start
        self.total = 0

    def update(self, now: int) -> int:
        delta = now - self.prev
        if delta > STEPS // 2:
            delta -= STEPS
        elif delta < -STEPS // 2:
            delta += STEPS
        self.total += delta
        self.prev = now
        return self.total


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--turns", type=float, required=True, help="돌 바퀴 수 (음수면 반대 방향)")
    parser.add_argument("--then-turns", type=float, help="시험 B: 도는 중에 추가로 보낼 바퀴 수")
    parser.add_argument(
        "--then-after", type=float, default=5.0, help="시험 B: 첫 명령 뒤 몇 초에 보낼지"
    )
    parser.add_argument(
        "--velocity", type=int, default=300, help="Goal_Velocity (step/s, 300 = 약 14초/바퀴)"
    )
    parser.add_argument("--acceleration", type=int, default=10, help="Acceleration")
    parser.add_argument(
        "--timeout", type=float, help="최대 관찰 시간(초). 없으면 예상 시간 x 2 + 5초"
    )
    args = parser.parse_args()

    commands = [turns_to_steps(args.turns)]
    if args.then_turns is not None:
        commands.append(turns_to_steps(args.then_turns))
    for steps in commands:
        if not 0 < abs(steps) <= MAX_STEPS:
            parser.error(f"한 번에 보낼 칸 수는 1~{MAX_STEPS} ({MAX_STEPS / STEPS:.2f}바퀴) 사이")
    if not 0 < args.velocity <= MAX_VELOCITY:
        parser.error(f"--velocity 는 1~{MAX_VELOCITY} (0 은 최대 속도라서 쓰지 않는다)")
    expected = sum(abs(s) for s in commands) / args.velocity
    timeout = args.timeout if args.timeout is not None else expected * 2 + 5.0

    motors = {JOINT: Motor(MOTOR_ID, MODEL, MotorNormMode.RANGE_M100_100)}
    bus = SerialMotorsBus(port=args.port, motors=motors)
    # 부호 변환은 rustypot 이 레지스터 정의대로 한다. 음수 칸 수가 bit15 부호로 가는지,
    # 스텝 모드 번호가 3 인지 버스에 쓰기 전에 정의로 확인한다 (통신 없음).
    definition = bus._definition(JOINT)
    goal = definition.register("goal_position")
    if (goal.encoding, goal.sign_bit) != ("sign_magnitude", 15):
        raise SystemExit(f"Goal_Position 정의가 예상과 다르다: {goal}")
    if definition.operating_modes.get("step") != STEP_MODE:
        raise SystemExit(f"스텝 모드 번호가 예상과 다르다: {definition.operating_modes}")

    bus.connect()
    torque_on = False
    trace: list[tuple[float, int, int]] = []  # (명령 후 시간, Present_Position, 누적 칸)
    try:
        mode = bus.read("Operating_Mode", JOINT, normalize=False)
        if mode != STEP_MODE:
            print(f"Operating_Mode 가 {mode} 라서 움직이지 않는다 (스텝 모드 {STEP_MODE} 필요).")
            return
        start = bus.read("Present_Position", JOINT, normalize=False)
        plan = " + ".join(f"{s / STEPS:+.3f}바퀴({s:+d}칸)" for s in commands)
        print(f"{JOINT}(ID {MOTOR_ID}) 현재 {start}, 명령 {plan}")
        print(f"속도 {args.velocity} step/s, 예상 {expected:.1f}초, 최대 관찰 {timeout:.1f}초")

        input("렌치 공중, 테이프 표시, 배터리 담당 대기 확인 후 Enter (취소는 Ctrl+C): ")
        bus.write("Goal_Velocity", JOINT, args.velocity, normalize=False)
        bus.write("Acceleration", JOINT, args.acceleration, normalize=False)
        # enable_torque 도중 에러가 나도 finally 에서 토크를 끄도록 먼저 표시한다.
        torque_on = True
        bus.enable_torque(JOINT)
        time.sleep(1.0)
        held = bus.read("Present_Position", JOINT, normalize=False)
        drift = TurnCounter(start).update(held)
        print(f"토크 켬. 1초 뒤 {held} (움직인 칸 {drift:+d})")
        if abs(drift) > STILL_STEPS:
            print("명령 전에 움직였다. 여기서 멈춘다.")
            return

        counter = TurnCounter(held)
        bus.write("Goal_Position", JOINT, commands[0], normalize=False)
        t0 = last_change = last_print = time.monotonic()
        moved_total = peak = 0
        sent_second = len(commands) == 1
        at_second = None
        print("  시간(s)  위치  누적칸   누적바퀴")
        while True:
            now = time.monotonic()
            try:
                pos = bus.read("Present_Position", JOINT, normalize=False)
            except Exception as e:  # 시험 C: USB 를 뽑으면 여기로 온다
                print(f"읽기 실패 {now - t0:.2f}s: {type(e).__name__}: {e}")
                last = counter.total
                print(f"마지막 누적 {last:+d}칸 ({last / STEPS:+.3f}바퀴). 이후는 테이프로 센다.")
                return
            total = counter.update(pos)
            trace.append((now - t0, pos, total))
            if abs(total) > abs(peak):
                peak = total
            # 멈춘 뒤 1~2칸 떨림은 움직임으로 보지 않는다 (안 그러면 timeout 까지 기다린다).
            if abs(total - moved_total) > JITTER:
                moved_total = total
                last_change = now
            # 와이파이 SSH 로 화면을 너무 자주 보내지 않게 0.2초마다만 출력한다.
            if now - last_print >= 0.2:
                last_print = now
                print(f"  {now - t0:7.2f}  {pos:4d}  {total:+6d}  {total / STEPS:+8.3f}", end="\r")

            if not sent_second and now - t0 >= args.then_after:
                at_second = total
                bus.write("Goal_Position", JOINT, commands[1], normalize=False)
                sent_second = True
                last_change = now
                print(f"\n  {now - t0:7.2f}s 추가 명령 {commands[1]:+d}칸 (이때 누적 {total:+d}칸)")
            if sent_second and now - last_change >= SETTLE:
                break
            if now - t0 >= timeout:
                print("\n최대 관찰 시간이 지났다.")
                break
            time.sleep(POLL)

        total = counter.total
        print(f"\n멈춤: 누적 {total:+d}칸 ({total / STEPS:+.3f}바퀴), {last_change - t0:.1f}초")
        # 11/06 시험 A: 이동이 끝나면 Present_Position 이 0 근처로 돌아가는 것으로 보였다.
        # 그 경우 마지막 누적값은 틀리므로, 이동 중 가장 멀리 간 값을 함께 본다.
        raw = [p for _, p, _ in trace]
        print(f"이동 중 최대 누적 {peak:+d}칸 ({peak / STEPS:+.3f}바퀴)")
        print(f"위치 원시값 범위 {min(raw)}~{max(raw)}")
        if at_second is None:
            error = total - commands[0]
            print(f"명령 {commands[0]:+d}칸 대비 오차 {error:+d}칸 ({error * 360 / STEPS:+.1f}°)")
        else:
            added = commands[0] + commands[1]
            replaced = at_second + commands[1]
            print(f"더해진다면 {added:+d}칸, 추가 명령 때 위치 기준으로 바뀐다면 {replaced:+d}칸")
            print(f"  실제와의 차이: 더해짐 {total - added:+d}칸, 바뀜 {total - replaced:+d}칸")
    finally:
        # disable_torque=True: 에러나 Ctrl+C 로 끝나도 토크를 끄고 연결을 닫는다.
        # USB 가 빠진 뒤에는 이 쓰기도 실패한다 (그때 서보가 어디서 멈추는지가 시험 C).
        try:
            bus.disconnect(disable_torque=torque_on)
            print("토크 끔" if torque_on else "연결 닫음")
        except Exception as e:
            print(f"연결 닫기 실패 (토크 상태 확인 필요): {type(e).__name__}: {e}")
        if trace:
            path = f"wrist_roll_step_{time.strftime('%Y%m%d_%H%M%S')}.csv"
            with open(path, "w", encoding="utf-8") as f:
                f.write("t_s,present_position,total_steps\n")
                f.writelines(f"{t:.3f},{p},{s}\n" for t, p, s in trace)
            print(f"읽은 값 {len(trace)}개 저장: {path}")


if __name__ == "__main__":
    main()
