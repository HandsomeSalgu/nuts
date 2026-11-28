"""손 시연으로 학습한 ACT 를 팔에서 돌려 본다 (ACT v1 시험용).

RPi5에서 SSH 터미널로 실행한다. 이 스크립트는 모터를 움직인다.
실행 전: 한 사람은 모터 배터리를 바로 뺄 수 있게 대기한다.

    conda activate lerobot
    python act_run_trial.py --calib arm_calibration.yaml \
        --model models/act_hand_v1/pretrained_model

- 관절 1~4만 버스에 넣는다. 5번 wrist_roll 은 건드리지 않는다.
- 입력은 녹화(record_hand_demo_trial.py)와 변환(ai/scripts/convert_hand_demo.py)과 같은 식으로
  만든 rad 값이다: rad = sign * wrap(raw - raw_zero) * 2π / 4096.
- 시작 전: 0 rad 자세(raw_zero)에서 --start-tol 도(1번은 --pan-tol) 넘게 벗어나면 시작하지 않는다.
  v1 시연 21개가 모두 0 rad 근처(±2°)에서 시작했다 (raw_pose 가 아님). 1번은 시연에서 거의
  안 움직여(표준편차 0.8°) 몇 도만 어긋나도 모델이 처음 보는 입력이 된다.
  토크를 켜기 전에 첫 예측(chunk)의 끝 자세를 보여 주고, y 를 입력해야 움직인다.
- 안전장치 (arm_keyboard_trial.py 와 같은 방식):
  목표는 보정 범위에서 MARGIN 안쪽으로 자른다. 한 프레임 목표 변화는 MAX_STEP 으로 자른다.
  Goal_Velocity/Acceleration 을 낮게 둔다. 토크를 켜기 전에 목표를 현재 위치로 맞춘다.
  --seconds 가 지나거나 Enter 를 누르면 마지막 목표에서 멈추고, 팔을 받친 뒤 Enter 로 토크를 끈다.
  에러나 Ctrl+C 로 끝나면 바로 토크를 끈다 (팔이 떨어진다).
- SSH 가 끊기면 프로그램이 죽고 모터는 마지막 목표에서 토크가 켜진 채 남는다. 그때는 배터리를 뺀다.
- 끝나면 --log 에 프레임별 현재 값/목표 값(원시)과 추론 시간을 저장한다.
LeRobot 0.6.2 (커밋 3991580a) 기준.
"""

import argparse
import math
import select
import sys
import time

import numpy as np
import torch
import yaml
from lerobot.common.control_utils import predict_action
from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus
from lerobot.policies.act.modeling_act import ACTPolicy
from lerobot.policies.factory import make_pre_post_processors
from lerobot.policies.utils import prepare_observation_for_inference

MODEL = "sts3215"
JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex"]  # ID 1~4
TASK = "reach the marked point and stop"  # convert_hand_demo.py 의 --task 기본값
STEPS = 4096
HALF = STEPS // 2
MARGIN = 114  # 범위 끝에서 10° 안쪽까지만 허용
MAX_STEP = 34  # 한 프레임(1/30초)에 목표를 약 3° 넘게 옮기지 않는다


def wrap(delta: int) -> int:
    """원시 값 차이를 [-2048, 2048) 로 접는다."""
    return (delta + HALF) % STEPS - HALF


def to_rad(calib: dict, name: str, raw: int) -> float:
    c = calib[name]
    return c["sign"] * wrap(raw - c["raw_zero"]) * 2 * math.pi / STEPS


def to_raw(calib: dict, name: str, rad: float) -> int:
    c = calib[name]
    return round(c["raw_zero"] + c["sign"] * rad * STEPS / (2 * math.pi))


def load_limits(path: str) -> tuple[dict, dict[str, tuple[int, int]]]:
    with open(path, encoding="utf-8") as f:
        calib = yaml.safe_load(f)["joints"]
    limits = {}
    for i, name in enumerate(JOINTS, start=1):
        if calib[name]["id"] != i:
            raise SystemExit(f"보정 파일의 {name} ID가 {i}가 아니다: {calib[name]}")
        limits[name] = (calib[name]["raw_min"] + MARGIN, calib[name]["raw_max"] - MARGIN)
    return calib, limits


def observation(calib: dict, pos: dict) -> dict[str, np.ndarray]:
    """학습 데이터와 같은 키. 카메라가 없어 environment_state 에도 같은 값을 넣었다."""
    state = np.array([to_rad(calib, n, pos[n]) for n in JOINTS], dtype=np.float32)
    return {"observation.state": state, "observation.environment_state": state.copy()}


def enter_pressed() -> bool:
    ready, _, _ = select.select([sys.stdin], [], [], 0)
    if ready:
        sys.stdin.readline()
        return True
    return False


def degs(values) -> str:
    return "  ".join(f"{math.degrees(v):7.1f}" for v in values)


def preview(policy, preprocessor, postprocessor, obs: dict) -> np.ndarray:
    """토크를 켜기 전에 첫 chunk 를 예측해 본다 (rad, (chunk_size, 4)). 모터에 쓰지 않는다."""
    with torch.inference_mode():
        # 복사본을 넘긴다 (prepare_observation_for_inference 가 받은 dict 값을 텐서로 바꾼다).
        batch = preprocessor(
            prepare_observation_for_inference(dict(obs), torch.device("cpu"), TASK)
        )
        chunk = postprocessor(policy.predict_action_chunk(batch))
    return chunk[0].cpu().numpy()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default="/dev/servo_bus")
    parser.add_argument("--calib", default="arm_calibration.yaml", help="보정 파일 경로")
    parser.add_argument("--model", required=True, help="pretrained_model 폴더")
    parser.add_argument("--fps", type=int, default=30, help="녹화와 같게 둔다")
    parser.add_argument("--seconds", type=float, default=10.0, help="이 시간이 지나면 멈춘다")
    parser.add_argument("--n-action-steps", type=int, default=None, help="chunk 에서 실행할 개수")
    parser.add_argument("--start-tol", type=float, default=3.0, help="관절 2~4 시작 허용 차이 (°)")
    parser.add_argument("--pan-tol", type=float, default=1.5, help="관절 1 시작 허용 차이 (°)")
    parser.add_argument("--velocity", type=int, default=300, help="Goal_Velocity (step/s)")
    parser.add_argument("--acceleration", type=int, default=20, help="Acceleration")
    parser.add_argument("--log", default="act_run_log.npz", help="프레임 기록 파일")
    args = parser.parse_args()
    if args.velocity <= 0:
        parser.error("--velocity 0 은 최대 속도라서 쓰지 않는다")

    calib, limits = load_limits(args.calib)

    print("모델 불러오는 중...")
    policy = ACTPolicy.from_pretrained(args.model)  # 설정의 cuda 는 CPU 로 바뀐다 (경고 출력)
    if args.n_action_steps is not None:
        policy.config.n_action_steps = args.n_action_steps
    policy.eval()
    preprocessor, postprocessor = make_pre_post_processors(
        policy_cfg=policy.config,
        pretrained_path=args.model,
        preprocessor_overrides={"device_processor": {"device": "cpu"}},
    )
    print(
        f"chunk_size {policy.config.chunk_size}, n_action_steps {policy.config.n_action_steps}, "
        f"device {policy.config.device}"
    )

    motors = {
        name: Motor(i, MODEL, MotorNormMode.RANGE_M100_100)
        for i, name in enumerate(JOINTS, start=1)
    }
    bus = SerialMotorsBus(port=args.port, motors=motors)
    bus.connect()
    try:
        pos = bus.sync_read("Present_Position", normalize=False)
        off = {n: math.degrees(to_rad(calib, n, pos[n])) for n in JOINTS}
        print("시작 자세(0 rad)와 차이(°):", "  ".join(f"{n} {d:+.1f}" for n, d in off.items()))
        tol = {n: args.pan_tol if n == "shoulder_pan" else args.start_tol for n in JOINTS}
        far = [n for n in JOINTS if abs(off[n]) > tol[n]]
        if far:
            raise SystemExit(f"허용 차이를 넘은 관절: {far}. watch_base_pose.py 로 맞춘 뒤 다시")

        obs = observation(calib, pos)
        t0 = time.monotonic()
        chunk = preview(policy, preprocessor, postprocessor, obs)
        print(f"첫 예측 {(time.monotonic() - t0) * 1000:.0f}ms (처음 한 번은 느리다)")
        print(f"{'':10}{'pan':>7}  {'lift':>7}  {'elbow':>7}  {'wrist':>7}  (°)")
        print(f"{'지금':10}{degs(obs['observation.state'])}")
        print(f"{'chunk 끝':10}{degs(chunk[-1])}")
        print(f"{'최대 변화':10}{degs(np.abs(chunk - obs['observation.state']).max(axis=0))}")
        policy.reset()

        print("나가기: Enter -> 마지막 목표에서 멈춤 -> 팔(특히 2, 3번)을 받치고 Enter 로 토크 끔")
        print("주의: Ctrl+C 로 끝내면 토크가 바로 꺼져 팔이 떨어진다.")
        if (
            input("배터리 담당 대기, 팔 주변 확인 후 y 를 입력하면 시작한다: ").strip().lower()
            != "y"
        ):
            raise SystemExit("취소")

        bus.sync_write("Goal_Velocity", dict.fromkeys(JOINTS, args.velocity), normalize=False)
        bus.sync_write("Acceleration", dict.fromkeys(JOINTS, args.acceleration), normalize=False)
        # 토크를 켜는 순간 이전 목표로 튀지 않게, 목표를 현재 위치로 먼저 맞춘다.
        goal = bus.sync_read("Present_Position", normalize=False)
        bus.sync_write("Goal_Position", goal, normalize=False)
        bus.enable_torque()

        period = 1.0 / args.fps
        log_pos, log_goal, log_infer = [], [], []
        late = clipped = 0
        start = time.monotonic()
        next_t = start
        while time.monotonic() - start < args.seconds and not enter_pressed():
            pos = bus.sync_read("Present_Position", normalize=False)
            t_infer = time.monotonic()
            action = predict_action(
                observation(calib, pos),
                policy,
                torch.device("cpu"),
                preprocessor,
                postprocessor,
                use_amp=False,
                task=TASK,
            )
            infer = time.monotonic() - t_infer
            action = action.squeeze(0).cpu().numpy()
            for i, name in enumerate(JOINTS):
                low, high = limits[name]
                target = to_raw(calib, name, float(action[i]))
                limited = min(max(target, goal[name] - MAX_STEP), goal[name] + MAX_STEP)
                limited = min(max(limited, low), high)
                clipped += limited != target
                goal[name] = limited
            bus.sync_write("Goal_Position", goal, normalize=False)
            log_pos.append([pos[n] for n in JOINTS])
            log_goal.append([goal[n] for n in JOINTS])
            log_infer.append(infer)
            if len(log_pos) % (args.fps // 5 or 1) == 0:  # 화면은 0.2초마다
                now = observation(calib, pos)["observation.state"]
                print(
                    f"\r{time.monotonic() - start:5.1f}s {degs(now)}  (Enter: 멈춤)",
                    end="",
                    flush=True,
                )
            next_t += period
            wait = next_t - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            else:
                late += 1
                next_t = time.monotonic()  # 밀린 프레임을 몰아서 처리하지 않는다
        print()

        infer_ms = np.array(log_infer) * 1000
        print(
            f"{len(log_pos)} 프레임, 늦은 프레임 {late}, 잘린 목표 {clipped}, "
            f"추론 평균 {infer_ms.mean():.1f}ms / 최대 {infer_ms.max():.0f}ms"
        )
        pos = bus.sync_read("Present_Position", normalize=False)
        print(f"{'끝 자세':10}{degs(observation(calib, pos)['observation.state'])}  (°)")
        np.savez(
            args.log,
            pos=np.array(log_pos, dtype=np.int32),
            goal=np.array(log_goal, dtype=np.int32),
            infer=np.array(log_infer),
            joints=np.array(JOINTS),
            fps=args.fps,
        )
        print(f"기록: {args.log}")
        input("팔(특히 2, 3번)을 손으로 받친 뒤 Enter 로 토크를 끈다: ")
    finally:
        # disable_torque=True: 에러나 Ctrl+C 로 끝나도 모든 관절의 토크를 끄고 연결을 닫는다.
        bus.disconnect(disable_torque=True)
        print("토크 끔")


if __name__ == "__main__":
    main()
