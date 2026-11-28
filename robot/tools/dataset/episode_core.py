"""MCAP 에피소드 → LeRobot 프레임 변환의 순수 로직 (numpy·ROS·lerobot 없이 테스트한다).

#160. convert.py 가 MCAP 을 읽어 여기 함수로 30fps 프레임 목록을 만든 뒤 LeRobot 에 쓴다.

형식:
  observation.state  = 측정 관절 (/joint_states), 도
  action             = 보낸 목표 (/teleop/joint_target), 도. 일부 관절만 온 목표는 마지막 목표에
                       덮어쓴다 (joint_target_relay.py 와 같은 규칙, 처음 목표 전에는 측정값)
  observation.images.wrist = 그 시각에 가장 가까운 손목 영상
  observation.images.head  = 그 시각에 가장 가까운 머리 영상 (카메라를 고를 때만, -194)

잠정 형식 (11/04, AI 파트와 합의): 관절 5개(shoulder_pan … wrist_flex + 주축 wrist_roll), 도.
gripper.pos 는 뺀다 (서보 5개라 실물에 없는 관절). 주축은 끝없이 도는 관절이라 절대 각도가
의미 없으므로 **에피소드 시작 기준 누적 각도**로 바꾼다 (spindle="relative").
⚠️ 실물 드라이버가 주축 각도를 누적값으로 내는지 한 바퀴마다 감는지는 드라이버 담당과 확인한다.
어느 쪽이든 unwrap_spindle 이 이어 붙이므로 결과는 같다.
"""

import bisect
import math

# URDF 관절 이름 → SO-101 표준 키. 6번은 도구 구동이라 의미 미정, 도 단위 원값
JOINTS = ("shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper")
FEATURE_NAMES = [f"{j}.pos" for j in JOINTS]
# ACT v1 (-53 결정): 관절 1~4, rad.
# 5번 wrist_roll 은 주축(연속 회전)이라 위치가 의미 없어 뺀다
ACT_V1_JOINTS = JOINTS[:4]
# 잠정 형식 (11/04): 관절 1~5, 도, 주축은 에피소드 시작 기준 누적 각도
DEFAULT_JOINTS = JOINTS[:5]
SPINDLE = "wrist_roll"
UNITS = ("deg", "rad")
SPINDLE_MODES = ("relative", "absolute")


def feature_names(joints):
    return [f"{j}.pos" for j in joints]


def select(values, joints, unit):
    """6관절 rad 튜플에서 joints 만 골라 unit(deg·rad) 으로."""
    out = [values[JOINTS.index(j)] for j in joints]
    return [math.degrees(v) for v in out] if unit == "deg" else list(out)


TOPIC_TARGET = "/teleop/joint_target"
TOPIC_STATE = "/joint_states"
TOPIC_IMAGE = "/wrist/color/image_raw"
TOPIC_IMAGE_COMPRESSED = "/wrist/color/image_raw/compressed"
# 머리 카메라 (C920, 차체 고정, usb_cam)
TOPIC_HEAD_IMAGE = "/head_camera/image_raw"
TOPIC_HEAD_IMAGE_COMPRESSED = "/head_camera/image_raw/compressed"
# 카메라 이름 → (원본 토픽, 압축 토픽). 데이터셋 키는 observation.images.<이름>
CAMERAS = {
    "wrist": (TOPIC_IMAGE, TOPIC_IMAGE_COMPRESSED),
    "head": (TOPIC_HEAD_IMAGE, TOPIC_HEAD_IMAGE_COMPRESSED),
}
# 기준 카메라: 프레임 영상 번호(frames[k][0])와 image_gap_* 통계가 이 카메라 것이다
MAIN_CAMERA = "wrist"


class Track:
    """시각 [ns] 순으로 정렬된 값 목록."""

    def __init__(self, times, values):
        order = sorted(range(len(times)), key=times.__getitem__)
        self.times = [times[i] for i in order]
        self.values = [values[i] for i in order]

    def __len__(self):
        return len(self.times)

    def latest(self, t):
        """t 이전(같은 시각 포함)의 마지막 값. 없으면 None."""
        i = bisect.bisect_right(self.times, t) - 1
        return self.values[i] if i >= 0 else None

    def nearest_index(self, t):
        """t 에 가장 가까운 항목의 번호 (같은 거리면 앞쪽)."""
        i = bisect.bisect_left(self.times, t)
        if i == 0:
            return 0
        if i == len(self.times):
            return i - 1
        return i - 1 if t - self.times[i - 1] <= self.times[i] - t else i


def state_track(messages):
    """JointState 목록 [(t, names, positions)] → 팔 관절 6개가 모두 든 메시지만 Track(rad 튜플).

    Isaac 은 바퀴만 든 메시지도 같은 토픽에 낸다. 그런 메시지는 버린다.
    """
    times, values = [], []
    for t, names, positions in messages:
        pos = dict(zip(names, positions, strict=False))
        if all(j in pos for j in JOINTS):
            times.append(t)
            values.append(tuple(float(pos[j]) for j in JOINTS))
    return Track(times, values)


def action_track(messages, states: Track):
    """목표 목록 [(t, names, positions)] → 6관절 전체 목표 Track(rad 튜플).

    일부 관절만 온 목표는 마지막 목표에 덮어쓰고, 아직 목표가 없던 관절은 그 시각의
    측정값으로 채운다.
    모르는 관절 이름은 무시한다. 측정값이 아직 없을 때 온 목표는 채울 수 없어 버린다.
    """
    current = {}
    times, values = [], []
    for t, names, positions in sorted(messages, key=lambda m: m[0]):
        measured = states.latest(t)
        if measured is None and len(current) < len(JOINTS):
            continue
        for j, v in zip(JOINTS, measured or (), strict=False):
            current.setdefault(j, v)
        for name, value in zip(names, positions, strict=False):
            if name in current and math.isfinite(value):
                current[name] = float(value)
        times.append(t)
        values.append(tuple(current[j] for j in JOINTS))
    return Track(times, values)


def _unwrap_near(value, ref):
    """value 에 2π 의 정수배를 더해 ref 에 가장 가깝게."""
    return value + 2 * math.pi * round((ref - value) / (2 * math.pi))


def _with(values, i, x):
    return values[:i] + (x,) + values[i + 1 :]


def unwrap_spindle(states: Track, actions: Track):
    """주축 각도를 2π 경계에서 이어 붙인다 (누적 각도). 다른 관절은 그대로.

    Isaac·실물 드라이버가 연속 관절 각도를 한 바퀴마다 감아 내도 이어진 값이 된다.
    목표는 첫 값을 그 시각 측정값 근처로 맞춘 뒤 이어 붙인다 (측정과 목표가 다른 바퀴에서
    시작해 2π 차이가 나지 않게).
    """
    i = JOINTS.index(SPINDLE)
    out, prev = [], None
    for v in states.values:
        prev = v[i] if prev is None else _unwrap_near(v[i], prev)
        out.append(_with(v, i, prev))
    states = Track(states.times, out)
    out, prev = [], None
    for t, v in zip(actions.times, actions.values, strict=True):
        if prev is None:
            measured = states.latest(t)
            prev = v[i] if measured is None else measured[i]
        prev = _unwrap_near(v[i], prev)
        out.append(_with(v, i, prev))
    return states, Track(actions.times, out)


def frame_times(fps, tracks, held=()):
    """1/fps 간격 시각 [ns] 목록. 모든 트랙(held 포함)에 값이 생긴 뒤부터, tracks 가 끝날 때까지.

    held 트랙(보낸 목표)은 마지막 값을 유지하는 신호라 끝을 정하지 않는다. 조종자가 팔을 멈춰
    목표가 더 오지 않아도 영상·관절 상태가 있는 동안은 프레임을 만든다.
    """
    if any(len(tr) == 0 for tr in (*tracks, *held)):
        return []
    start = max(tr.times[0] for tr in (*tracks, *held))
    end = min(tr.times[-1] for tr in tracks)
    step = 1e9 / fps
    count = int((end - start) // step) + 1 if end >= start else 0
    return [start + round(k * step) for k in range(count)]


def build_frames(
    fps,
    images: Track,
    states: Track,
    actions: Track,
    joints=JOINTS,
    unit="deg",
    spindle="absolute",
    extra_images=None,
):
    """1/fps 시각마다 (영상 번호, state, action, 다른 카메라 영상 번호) 목록과 영상 시각 차이 통계.

    state·action 은 joints 만, unit(deg·rad) 으로. spindle="relative" 면 주축(wrist_roll)을
    이어 붙인 뒤 첫 프레임의 측정값을 0 으로 둔다 (state·action 에 같은 값을 뺀다).
    extra_images = {카메라 이름: Track} (예: 머리 카메라, -194). 프레임은 모든 카메라에 영상이
    있는 구간에서만 만들고, 카메라마다 그 시각에 가장 가까운 영상을 고른다. 네 번째 값은
    {카메라 이름: 영상 번호} (다른 카메라가 없으면 빈 dict).
    """
    if spindle not in SPINDLE_MODES:
        raise ValueError(f"spindle 은 {SPINDLE_MODES} 중 하나: {spindle}")
    extra_images = dict(extra_images or {})
    times = frame_times(fps, (images, *extra_images.values(), states), held=(actions,))
    i = JOINTS.index(SPINDLE)
    offset = 0.0
    if spindle == "relative" and times:
        states, actions = unwrap_spindle(states, actions)
        offset = states.latest(times[0])[i]
    frames, gaps = [], []
    extra_gaps = {name: [] for name in extra_images}
    pair_gaps = {name: [] for name in extra_images}
    for t in times:
        idx = images.nearest_index(t)
        gaps.append(abs(images.times[idx] - t))
        extra = {}
        for name, track in extra_images.items():
            j = track.nearest_index(t)
            extra[name] = j
            extra_gaps[name].append(abs(track.times[j] - t))
            pair_gaps[name].append(abs(track.times[j] - images.times[idx]))
        s, a = states.latest(t), actions.latest(t)
        s, a = _with(s, i, s[i] - offset), _with(a, i, a[i] - offset)
        frames.append((idx, select(s, joints, unit), select(a, joints, unit), extra))
    stats = {
        "frames": len(frames),
        "image_gap_max_ms": _max_ms(gaps),
        "image_gap_mean_ms": _mean_ms(gaps),
        "duration_s": (times[-1] - times[0]) / 1e9 if times else 0.0,
        # relative 일 때 0 으로 둔 주축 시작 각도 (이어 붙인 뒤 값, 도). 실물·시뮬 비교용
        "spindle_start_deg": math.degrees(offset),
    }
    for name in extra_images:
        # <이름>_gap_*: 프레임 시각과의 차이
        # <이름>_vs_main_*: 같은 프레임의 기준 카메라 영상과의 차이
        stats[f"{name}_gap_max_ms"] = _max_ms(extra_gaps[name])
        stats[f"{name}_gap_mean_ms"] = _mean_ms(extra_gaps[name])
        stats[f"{name}_vs_main_max_ms"] = _max_ms(pair_gaps[name])
        stats[f"{name}_vs_main_mean_ms"] = _mean_ms(pair_gaps[name])
    return frames, stats


STILL_RAD = 0.005  # [rad] 관절이 이보다 덜 바뀌면 멈춰 있는 것으로 본다 (약 0.3°)


def trim_still(frames, fps, keep_start, keep_end, unit="deg", still_rad=STILL_RAD):
    """앞뒤로 팔이 멈춰 있는 프레임을 keep_start / keep_end 초만 남기고 잘라낸다.

    녹화 시작 뒤 출발까지, 도착 뒤 녹화를 멈추기까지 가만히 있는 장면이 길면 정책이 '가만히 있기'를
    배운다 (11/17 실물 시연: 출발 전 2.6~11.1초). 움직임은 state 와 action 둘 다로 본다: 첫(마지막)
    프레임과 관절마다 still_rad 넘게 다르면 움직인 것. frames 는 build_frames 의 결과
    (state·action 은 unit 단위). 한 번도 안 움직였으면 그대로 돌려준다.
    (잘린 프레임 목록, 앞에서 자른 수, 뒤에서 자른 수)."""
    if not frames:
        return frames, 0, 0
    limit = math.degrees(still_rad) if unit == "deg" else still_rad

    def differs(frame, ref):
        return any(
            abs(x - y) > limit
            for a, b in ((frame[1], ref[1]), (frame[2], ref[2]))
            for x, y in zip(a, b, strict=True)
        )

    first, last = frames[0], frames[-1]
    moving = [k for k, f in enumerate(frames) if differs(f, first)]
    if not moving:
        return frames, 0, 0
    settling = [k for k, f in enumerate(frames) if differs(f, last)]
    # 출발 직전 정지 프레임과 도착한 첫 프레임은 늘 남기고, 그 앞/뒤로 keep 초만큼 더 남긴다
    begin = max(0, moving[0] - 1 - round(keep_start * fps))
    end = min(len(frames), settling[-1] + 2 + round(keep_end * fps))
    return frames[begin:end], begin, len(frames) - end


def _max_ms(gaps):
    return max(gaps) / 1e6 if gaps else 0.0


def _mean_ms(gaps):
    return sum(gaps) / len(gaps) / 1e6 if gaps else 0.0


class SequentialPicker:
    """기록 순서대로 오는 영상 메시지에서 정해진 번호의 것만 꺼낸다 (한 번만 훑는다).

    번호는 줄지 않는 순서로 묻는다 (build_frames 의 영상 번호가 그렇다). 같은 번호를 다시 물으면
    앞서 꺼낸 값을 그대로 준다. decode 는 고른 메시지에만 부른다 (영상 해독이 비싸서).
    """

    def __init__(self, messages, decode):
        self._it = iter(messages)
        self._decode = decode
        self._next = 0  # 다음에 읽을 메시지 번호
        self._last = None  # (번호, 해독한 값)

    def get(self, index):
        if self._last is not None and self._last[0] == index:
            return self._last[1]
        if index < self._next:
            raise ValueError(f"영상 번호가 줄었다: {index} < {self._next}")
        message = None
        while self._next <= index:
            message = next(self._it, None)
            if message is None:
                raise IndexError(f"영상 {index} 번이 없다 ({self._next} 개뿐)")
            self._next += 1
        self._last = (index, self._decode(message))
        return self._last[1]


def select_episodes(metas, *, sources=None, splits=None, include_failures=False):
    """episode.json 목록에서 변환할 것을 고른다. 버림(discard)은 폴더가 없으므로 오지 않는다."""
    out = []
    for meta in metas:
        if sources and meta.get("source") not in sources:
            continue
        if splits and meta.get("split") not in splits:
            continue
        if meta.get("outcome") != "success" and not include_failures:
            continue
        out.append(meta)
    return sorted(out, key=lambda m: m.get("start_ns", 0))
