"""ACT v2 시연 녹화 검사와 위치 계획 (demo_session.py 가 쓴다, ROS 없이 테스트한다). #185.

녹화 하나(episode.json 의 message_counts, duration)에 카메라 2대 영상, 관절 측정값, 보낸 관절 목표가
충분히 들어갔는지 본다. 모자라면 학습에 못 쓰므로 그 자리에서 다시 찍게 한다.
"""

import json
import os
import re

TASK = "approach_bolt"  # 녹화 task = 데이터셋 task (act_v2_rosbridge_trial.py TASK 와 같음)

# 녹화 토픽 (teleop_real.launch.py RECORD_* , head_camera:=true) → 최소 초당 개수.
# 11/16 시험 녹화: 손목 29.65 / 머리 29.57 / 관절 49.4 Hz.
# teleop_node 는 조종 세션 동안 관절 목표를 50 Hz 로 낸다.
MIN_RATES = {
    "/wrist/color/image_raw/compressed": 20.0,
    "/head_camera/image_raw/compressed": 20.0,
    "/joint_states": 30.0,
    "/teleop/joint_target": 10.0,
}
NAMES = {
    "/wrist/color/image_raw/compressed": "손목 영상",
    "/head_camera/image_raw/compressed": "머리 영상",
    "/joint_states": "관절 측정값",
    "/teleop/joint_target": "관절 목표 (조종 세션)",
}
MIN_DURATION = 1.0  # [s] 이보다 짧으면 잘못 누른 것으로 본다
MAX_DURATION = 60.0  # [s] 이보다 길면 멈추기를 잊은 것으로 본다

# 설비 위치 계획: 대상 나사 1개, 설비를 옮겨 가며 위치마다 PER_POSITION 개 (11/17 결정)
POSITIONS = {
    "A": "기준",
    "B": "왼쪽 3 cm",
    "C": "오른쪽 3 cm",
    "D": "앞 3 cm (로봇에서 먼 쪽)",
    "E": "뒤 3 cm (로봇 쪽)",
}
PER_POSITION = 4

POS_NOTE = re.compile(r"pos=([A-Za-z0-9]+)")


def check_episode(meta: dict) -> list[str]:
    """녹화 하나의 문제 목록 (비면 학습에 쓸 수 있음)."""
    problems = []
    duration = float(meta.get("duration") or 0.0)
    if duration < MIN_DURATION:
        problems.append(f"너무 짧음 {duration:.1f}s (잘못 누름?)")
    elif duration > MAX_DURATION:
        problems.append(f"너무 김 {duration:.1f}s (멈추기를 잊음?)")
    counts = meta.get("message_counts") or {}
    for topic, rate in MIN_RATES.items():
        n = int(counts.get(topic, 0))
        if n == 0:
            problems.append(f"{NAMES[topic]} 없음 ({topic})")
        elif duration >= MIN_DURATION and n / duration < rate:
            problems.append(f"{NAMES[topic]} 초당 {n / duration:.1f}개 < {rate:.0f}")
    return problems


def summary(meta: dict) -> str:
    """'4.2s 손목 125 머리 124 관절 210 목표 208' 처럼 한 줄."""
    counts = meta.get("message_counts") or {}
    short = {
        "/wrist/color/image_raw/compressed": "손목",
        "/head_camera/image_raw/compressed": "머리",
        "/joint_states": "관절",
        "/teleop/joint_target": "목표",
    }
    parts = [f"{short[t]} {int(counts.get(t, 0))}" for t in MIN_RATES]
    return f"{float(meta.get('duration') or 0.0):.1f}s " + " ".join(parts)


def position_of(meta: dict) -> str | None:
    match = POS_NOTE.search(meta.get("notes") or "")
    return match.group(1).upper() if match else None


def count_done(episodes_dir: str, task: str = TASK) -> dict[str, int]:
    """이미 찍은 성공 녹화 수 (위치별). 도우미를 다시 켜도 이어서 센다."""
    done = {p: 0 for p in POSITIONS}
    if not os.path.isdir(episodes_dir):
        return done
    for name in os.listdir(episodes_dir):
        path = os.path.join(episodes_dir, name, "episode.json")
        try:
            with open(path, encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        if meta.get("task") != task or meta.get("outcome") != "success":
            continue
        if meta.get("source") != "real" or check_episode(meta):
            continue
        pos = position_of(meta)
        if pos in done:
            done[pos] += 1
    return done


def next_position(done: dict[str, int], current: str | None = None) -> str | None:
    """지금 위치가 덜 찼으면 그대로, 다 찼으면 계획 순서상 다음 덜 찬 위치. 다 끝났으면 None."""
    if current in done and done[current] < PER_POSITION:
        return current
    for pos in POSITIONS:
        if done[pos] < PER_POSITION:
            return pos
    return None
