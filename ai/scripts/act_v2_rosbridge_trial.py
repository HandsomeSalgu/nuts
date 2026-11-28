#!/usr/bin/env python3
"""ACT v2 (손목 + 머리 카메라, 관절 1~4) 를 GPU 서버에서 돌려 실물 팔을 움직이는 시험 스크립트.

#185. GPU 서버(H200)가 로봇 Pi 의 rosbridge(9090)에 붙어 영상 2장과 /joint_states 를
받고, 정책이 낸 관절 목표를 /teleop/joint_target 으로 보낸다. 조종 화면·키보드와 같은 입구라 로봇 쪽
joint_target_relay 의 범위 자르기와 '측정 위치에서 0.2 rad 넘게 먼 목표 버리기'가 그대로 걸린다
(11/16 결정: v2 추론은 H200).

기본은 보내지 않고 예측만 한다 (--execute 를 줘야 보낸다). 이 스크립트는 팔을 움직이는 코드다.
실행 전: 한 사람은 모터 배터리를 바로 뺄 수 있게 대기한다. 조종 화면·키보드 세션은 끊어 둔다.

로봇 Pi:   ros2 launch robot_moveit_config teleop_real.launch.py hardware:=real camera:=true \\
               head_camera:=true mount:=vehicle            (touch 는 끈다: Pi 부하를 줄인다)
GPU 서버:  export CUDA_VISIBLE_DEVICES=2; conda activate lerobot
           python act_v2_rosbridge_trial.py --model <pretrained_model 폴더>       # 예측만
           python act_v2_rosbridge_trial.py --model <...> --execute --seconds 15  # 실제로 보냄

안전장치 (act_v2_limits.py):
- 시작 자세(HOME_POSE)에서 관절마다 START_TOL 넘게 벗어나 있으면 시작하지 않는다 (h 로 맞춘다)
- 조종 세션이 열려 있으면 시작하지 않는다 (같은 입구에 목표가 섞인다)
- 첫 예측(chunk)의 끝 자세를 보여 주고 y 를 입력해야 시작한다
- 한 프레임 목표 변화 MAX_STEP, 측정 위치보다 MAX_LEAD 넘게 앞서지 않게, URDF 범위에서 MARGIN 안쪽
- 관절 측정값이나 영상이 끊기면 멈춘다. --seconds 가 지나거나 Enter, Ctrl+C 로 멈춘다
- 멈출 때 지금 측정 위치를 목표로 한 번 보내 그 자리에 세운다 (토크는 켜진 채)
- 망이 끊겨 목표가 더 오지 않으면 로봇 쪽 제어기는 마지막 목표에서 선다
끝나면 --log 에 프레임별 측정·예측·보낸 목표·추론 시간을 남긴다.
LeRobot 0.6.2 (커밋 3991580a), websocket-client 기준.
"""

import argparse
import base64
import io
import json
import math
import os
import select
import sys
import threading
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import act_v2_limits as lim  # noqa: E402

TASK = "approach_bolt"  # 녹화 task (convert.py 가 데이터셋 task 로 쓴다)
CAMERAS = {  # 데이터셋 키 이름 → 녹화와 같은 압축 토픽 (convert.py CAMERAS)
    "wrist": "/wrist/color/image_raw/compressed",
    "head": "/head_camera/image_raw/compressed",
}
IMAGE_SHAPE = (480, 640, 3)
JOINT_TOPIC = "/joint_states"
TARGET_TOPIC = "/teleop/joint_target"
STATE_TOPIC = "/teleop/state"


class RosBridge:
    """rosbridge v2 (JSON) 클라이언트. 받은 메시지는 토픽마다 마지막 것 하나만 둔다."""

    def __init__(self, url: str):
        import websocket  # websocket-client

        self.ws = websocket.create_connection(url, timeout=5)
        self.lock = threading.Lock()
        self.latest = {}  # topic → (받은 시각 단조 [s], msg dict)
        self.error = None
        self.running = True
        self.thread = threading.Thread(target=self._receive, daemon=True)
        self.thread.start()

    def _receive(self):
        while self.running:
            try:
                raw = self.ws.recv()
            except Exception as e:  # 끊김: 메인 루프가 stale 로 멈춘다
                self.error = f"{type(e).__name__}: {e}"
                return
            data = json.loads(raw)
            if data.get("op") == "publish":
                with self.lock:
                    self.latest[data["topic"]] = (time.monotonic(), data["msg"])

    def send(self, payload: dict):
        self.ws.send(json.dumps(payload))

    def subscribe(self, topic: str, msg_type: str, throttle_ms: int = 0):
        self.send(
            {
                "op": "subscribe",
                "topic": topic,
                "type": msg_type,
                "throttle_rate": throttle_ms,
                "queue_length": 1,
            }
        )

    def get(self, topic: str):
        with self.lock:
            return self.latest.get(topic, (None, None))

    def close(self):
        self.running = False
        try:
            self.ws.close()
        except Exception:
            pass


def decode_jpeg(msg: dict) -> np.ndarray:
    """sensor_msgs/CompressedImage (rosbridge 는 data 를 base64 문자열로 준다) → RGB uint8 HWC."""
    from PIL import Image

    data = msg["data"]
    raw = base64.b64decode(data) if isinstance(data, str) else bytes(data)
    img = np.asarray(Image.open(io.BytesIO(raw)).convert("RGB"))
    if img.shape != IMAGE_SHAPE:
        raise ValueError(f"영상 크기 {img.shape} ≠ {IMAGE_SHAPE} (녹화·학습과 같아야 한다)")
    return img


def measured_joints(bridge: RosBridge):
    t, msg = bridge.get(JOINT_TOPIC)
    if msg is None:
        return None, {}
    return t, dict(zip(msg.get("name", []), msg.get("position", []), strict=False))


def observation(bridge: RosBridge, joints: dict) -> dict:
    """학습 데이터와 같은 키 (convert.py --act-v1 --cameras wrist head)."""
    obs = {"observation.state": np.array([joints[n] for n in lim.ARM_JOINTS], dtype=np.float32)}
    for camera, topic in CAMERAS.items():
        _, msg = bridge.get(topic)
        obs[f"observation.images.{camera}"] = decode_jpeg(msg)
    return obs


def image_times(bridge: RosBridge) -> dict:
    return {camera: bridge.get(topic)[0] for camera, topic in CAMERAS.items()}


def enter_pressed() -> bool:
    ready, _, _ = select.select([sys.stdin], [], [], 0)
    if ready:
        sys.stdin.readline()
        return True
    return False


def degs(values) -> str:
    return "  ".join(f"{math.degrees(v):7.1f}" for v in values)


def target_msg(values) -> dict:
    return {"name": list(lim.ARM_JOINTS), "position": [float(v) for v in values]}


def wait_ready(bridge: RosBridge, seconds: float = 5.0):
    """관절값과 영상 2장이 다 올 때까지 기다린다."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        now = time.monotonic()
        jt, joints = measured_joints(bridge)
        if not lim.stale(now, jt, image_times(bridge)) and all(n in joints for n in lim.ARM_JOINTS):
            return joints
        time.sleep(0.1)
    jt, _ = measured_joints(bridge)
    reason = lim.stale(time.monotonic(), jt, image_times(bridge)) or "관절 이름 없음"
    raise SystemExit(f"로봇 데이터가 안 옴: {reason} (런치·camera:=true head_camera:=true 확인)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--model", required=True, help="pretrained_model 폴더")
    ap.add_argument("--url", default="ws://192.168.0.10:9090", help="로봇 rosbridge 주소")
    ap.add_argument("--fps", type=int, default=30, help="녹화와 같게 둔다")
    ap.add_argument("--seconds", type=float, default=15.0, help="이 시간이 지나면 멈춘다")
    ap.add_argument("--n-action-steps", type=int, default=None, help="chunk 에서 실행할 개수")
    ap.add_argument("--task", default=TASK, help="학습 데이터의 task 문장")
    ap.add_argument("--execute", action="store_true", help="실제로 목표를 보낸다 (없으면 예측만)")
    ap.add_argument("--log", default="act_v2_run_log.npz", help="프레임 기록 파일")
    args = ap.parse_args()

    import torch
    from lerobot.common.control_utils import predict_action
    from lerobot.policies.act.modeling_act import ACTPolicy
    from lerobot.policies.factory import make_pre_post_processors
    from lerobot.policies.utils import prepare_observation_for_inference

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"모델 불러오는 중... ({device})")
    policy = ACTPolicy.from_pretrained(args.model)
    if args.n_action_steps is not None:
        policy.config.n_action_steps = args.n_action_steps
    policy.to(device)
    policy.eval()
    preprocessor, postprocessor = make_pre_post_processors(
        policy_cfg=policy.config,
        pretrained_path=args.model,
        preprocessor_overrides={"device_processor": {"device": str(device)}},
    )
    print(f"chunk_size {policy.config.chunk_size}, n_action_steps {policy.config.n_action_steps}")

    bridge = RosBridge(args.url)
    advertised = False
    sent_any = False
    try:
        # 와이파이 대역폭: 영상이 rosbridge 송신 큐를 채우면 관절값까지 밀려 버려진다
        # (11/18 실물, 'Write queue full'). 영상 10 Hz, 관절 30 Hz 로만 받는다.
        bridge.subscribe(JOINT_TOPIC, "sensor_msgs/msg/JointState", throttle_ms=33)
        bridge.subscribe(STATE_TOPIC, "mm_interfaces/msg/TeleopState")
        for topic in CAMERAS.values():
            bridge.subscribe(topic, "sensor_msgs/msg/CompressedImage", throttle_ms=100)
        joints = wait_ready(bridge)

        _, state = bridge.get(STATE_TOPIC)
        if state and state.get("session_id"):
            raise SystemExit(
                f"조종 세션이 열려 있음: {state['session_id']!r}. 조종 화면 '끊기'·키보드 x 뒤 다시"
            )
        far = lim.start_errors(joints)
        if far:
            text = ", ".join(f"{n} {math.degrees(d):+.1f}°" for n, d in far)
            raise SystemExit(f"시작 자세에서 벗어난 관절: {text}. 키보드 h 로 맞춘 뒤 다시")

        obs = observation(bridge, joints)
        t0 = time.monotonic()
        with torch.inference_mode():
            batch = preprocessor(prepare_observation_for_inference(dict(obs), device, args.task))
            chunk = postprocessor(policy.predict_action_chunk(batch))[0].cpu().numpy()
        print(f"첫 예측 {(time.monotonic() - t0) * 1000:.0f}ms (처음 한 번은 느리다)")
        now_state = obs["observation.state"]
        print(f"{'':10}{'pan':>7}  {'lift':>7}  {'elbow':>7}  {'wrist':>7}  (°)")
        print(f"{'지금':10}{degs(now_state)}")
        print(f"{'chunk 끝':10}{degs(chunk[-1])}")
        print(f"{'최대 변화':10}{degs(np.abs(chunk - now_state).max(axis=0))}")
        policy.reset()

        mode = "실제로 보냄" if args.execute else "예측만 (보내지 않음)"
        print(f"모드: {mode}. 멈춤: Enter 또는 Ctrl+C (그 자리에 선다)")
        if args.execute:
            ok = input("배터리 담당 대기, 팔 주변 확인 후 y 를 입력하면 시작한다: ")
            if ok.strip().lower() != "y":
                raise SystemExit("취소")
            advertise = {
                "op": "advertise",
                "topic": TARGET_TOPIC,
                "type": "sensor_msgs/msg/JointState",
            }
            bridge.send(advertise)
            advertised = True
            time.sleep(0.3)  # rosbridge 가 발행자를 만들 시간

        previous = [joints[n] for n in lim.ARM_JOINTS]
        period = 1.0 / args.fps
        log = {"t": [], "measured": [], "action": [], "sent": [], "infer": []}
        late = clipped = 0
        stop_reason = "시간 끝"
        start = next_t = time.monotonic()
        while time.monotonic() - start < args.seconds:
            if enter_pressed():
                stop_reason = "Enter"
                break
            now = time.monotonic()
            jt, joints = measured_joints(bridge)
            reason = lim.stale(now, jt, image_times(bridge)) or bridge.error
            if reason:
                stop_reason = reason
                break
            obs = observation(bridge, joints)
            t_infer = time.monotonic()
            action = predict_action(
                obs, policy, device, preprocessor, postprocessor, use_amp=False, task=args.task
            )
            infer = time.monotonic() - t_infer
            action = action.squeeze(0).cpu().numpy()
            sent, c = lim.limit_target(action, joints, previous)
            clipped += c
            if args.execute:
                bridge.send({"op": "publish", "topic": TARGET_TOPIC, "msg": target_msg(sent)})
                sent_any = True
            previous = sent
            log["t"].append(now - start)
            log["measured"].append(obs["observation.state"])
            log["action"].append(action)
            log["sent"].append(sent)
            log["infer"].append(infer)
            if len(log["t"]) % (args.fps // 5 or 1) == 0:
                now_deg = degs(obs["observation.state"])
                print(f"\r{now - start:5.1f}s {now_deg}  (Enter: 멈춤)", end="")
                sys.stdout.flush()
            next_t += period
            wait = next_t - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            else:
                late += 1
                next_t = time.monotonic()  # 밀린 프레임을 몰아서 처리하지 않는다
        print(f"\n멈춤: {stop_reason}")
        if log["t"]:
            infer_ms = np.array(log["infer"]) * 1000
            print(
                f"{len(log['t'])} 프레임, 늦은 프레임 {late}, 잘린 목표 {clipped}, "
                f"추론 평균 {infer_ms.mean():.1f}ms / 최대 {infer_ms.max():.0f}ms"
            )
            np.savez(
                args.log,
                **{k: np.array(v) for k, v in log.items()},
                joints=np.array(lim.ARM_JOINTS),
                fps=args.fps,
                executed=args.execute,
            )
            print(f"기록: {args.log}")
    except KeyboardInterrupt:
        print("\n멈춤: Ctrl+C")
    finally:
        if sent_any:
            # 지금 측정 위치를 목표로 보내 그 자리에 세운다 (토크는 켜진 채)
            _, joints = measured_joints(bridge)
            if all(n in joints for n in lim.ARM_JOINTS):
                hold = [joints[n] for n in lim.ARM_JOINTS]
                bridge.send({"op": "publish", "topic": TARGET_TOPIC, "msg": target_msg(hold)})
                print(f"{'끝 자세':10}{degs(hold)}  (°) 에 세움")
        if advertised:
            time.sleep(0.2)
            bridge.send({"op": "unadvertise", "topic": TARGET_TOPIC})
        bridge.close()


if __name__ == "__main__":
    main()
