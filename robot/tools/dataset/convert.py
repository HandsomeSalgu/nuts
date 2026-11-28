#!/usr/bin/env python3
"""recorder 에피소드(MCAP + episode.json) → LeRobot 데이터셋 v3.0 (-82 형식).

ROS 없이 돈다 (mcap + mcap-ros2-support 로 읽는다). 실기·시뮬 모두 같은 코드로 변환한다.

  python convert.py ~/episodes --repo-id a201/so101_fasten_sim --out ~/datasets/fasten_sim
  python convert.py ~/episodes ~/real_eps --repo-id a201/so101_fasten_mixed --out ~/datasets/mixed
  python convert.py ~/episodes --act-v1 --cameras wrist head --repo-id a201/act_v2 --out ~/v2
  python convert.py ~/episodes --act-v1 --cameras wrist head --trim-still 0.5 1.0 ...
      # 앞뒤로 팔이 멈춘 장면을 0.5 / 1.0 초만 남기고 자른다 (-185)
      # 손목 + 머리 카메라

인자로 에피소드 폴더나 그 폴더들을 담은 상위 폴더를 준다. 기본은 성공한 에피소드만 쓴다.
출력 폴더에 meta/a201_episodes.json (에피소드 번호 ↔ 원래 기록 ID·출처·결과)을 함께 남긴다.
"""

import argparse
import glob
import io
import json
import os
import sys
import time

import numpy as np
from mcap.reader import make_reader
from mcap_ros2.decoder import DecoderFactory

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from episode_core import (  # noqa: E402
    ACT_V1_JOINTS,
    CAMERAS,
    DEFAULT_JOINTS,
    JOINTS,
    MAIN_CAMERA,
    SPINDLE,
    SPINDLE_MODES,
    TOPIC_STATE,
    TOPIC_TARGET,
    UNITS,
    SequentialPicker,
    Track,
    action_track,
    build_frames,
    feature_names,
    select_episodes,
    state_track,
    trim_still,
)

FPS = 30
IMAGE_SHAPE = (480, 640, 3)  # (높이, 너비, 채널) -82. 머리 카메라도 같은 크기로 낸다 (-194)
ROBOT_TYPE = "so101_follower"
METADATA_FILE = "episode.json"
EPISODE_TABLE = os.path.join("meta", "a201_episodes.json")


def find_episodes(paths):
    """에피소드 폴더(episode.json 이 있는 곳)를 찾는다. 상위 폴더를 주면 한 단계 아래를 본다."""
    found = []
    for path in paths:
        path = os.path.expanduser(path)
        if os.path.isfile(os.path.join(path, METADATA_FILE)):
            found.append(path)
        else:
            found += sorted(
                os.path.dirname(p) for p in glob.glob(os.path.join(path, "*", METADATA_FILE))
            )
    metas = []
    for folder in dict.fromkeys(found):
        with open(os.path.join(folder, METADATA_FILE), encoding="utf-8") as f:
            meta = json.load(f)
        meta["_path"] = folder
        metas.append(meta)
    return metas


def mcap_files(folder):
    return sorted(glob.glob(os.path.join(folder, "*.mcap")))


def iter_raw(folder, topics):
    """(schema, channel, message) 를 기록 시각 순으로. 디코딩하지 않는다."""
    for path in mcap_files(folder):
        with open(path, "rb") as f:
            yield from make_reader(f).iter_messages(topics=topics, log_time_order=True)


def read_joint_messages(folder):
    """관절 상태·목표 메시지를 디코딩해 [(t, names, positions)] 두 목록으로."""
    decoders = {}
    factory = DecoderFactory()
    state, target = [], []
    for schema, channel, message in iter_raw(folder, [TOPIC_STATE, TOPIC_TARGET]):
        key = schema.id
        if key not in decoders:
            decoders[key] = factory.decoder_for(channel.message_encoding, schema)
        msg = decoders[key](message.data)
        row = (message.log_time, list(msg.name), list(msg.position))
        (state if channel.topic == TOPIC_STATE else target).append(row)
    return state, target


def image_key(camera):
    return f"observation.images.{camera}"


def image_topic(folder, camera):
    """그 카메라의 영상 토픽 (원본이 있으면 원본, 없으면 압축). 없으면 None."""
    for path in mcap_files(folder):
        with open(path, "rb") as f:
            topics = {c.topic for c in make_reader(f).get_summary().channels.values()}
        for topic in CAMERAS[camera]:
            if topic in topics:
                return topic
    return None


def image_track(folder, topic):
    times = [m.log_time for _, _, m in iter_raw(folder, [topic])]
    return Track(times, list(range(len(times))))


def image_picker(folder, topic, camera):
    """기록 순서대로 영상을 훑으며 고른 번호만 RGB 로 해독한다 (SequentialPicker)."""
    compressed = topic.endswith("/compressed")
    decoders = {}

    def decode(item):
        schema, channel, message = item
        if schema.id not in decoders:
            decoders[schema.id] = DecoderFactory().decoder_for(channel.message_encoding, schema)
        img = decode_image(decoders[schema.id](message.data), compressed)
        if img.shape != IMAGE_SHAPE:
            raise ValueError(f"{camera} 영상 크기 {img.shape} ≠ {IMAGE_SHAPE} (크기 안 바꿈)")
        return img

    return SequentialPicker(iter_raw(folder, [topic]), decode)


def decode_image(msg, compressed):
    """sensor_msgs/Image(rgb8·bgr8·rgba8·bgra8) 또는 CompressedImage(JPEG·PNG) → RGB uint8 HWC."""
    if compressed:
        from PIL import Image  # lerobot 이 함께 설치한다

        return np.asarray(Image.open(io.BytesIO(bytes(msg.data))).convert("RGB"))
    channels = {"rgb8": 3, "bgr8": 3, "rgba8": 4, "bgra8": 4}.get(msg.encoding)
    if channels is None:
        raise ValueError(f"지원하지 않는 영상 인코딩: {msg.encoding}")
    rows = np.frombuffer(bytes(msg.data), np.uint8).reshape(msg.height, msg.step)
    img = rows[:, : msg.width * channels].reshape(msg.height, msg.width, channels)[:, :, :3]
    return img[:, :, ::-1].copy() if msg.encoding.startswith("bgr") else img.copy()


def convert_episode(dataset, meta, task, joints, unit, spindle, cameras, trim=None):
    """cameras[0] 이 기준 카메라(MAIN_CAMERA). 나머지는 프레임 시각에 가장 가까운 영상을 붙인다.

    trim = (앞 초, 뒤 초) 면 앞뒤로 팔이 멈춘 프레임을 그만큼만 남긴다 (episode_core.trim_still)."""
    folder = meta["_path"]
    topics = {}
    for camera in cameras:
        topics[camera] = image_topic(folder, camera)
        if topics[camera] is None:
            raise ValueError(f"{camera} 영상 토픽이 없음 ({' / '.join(CAMERAS[camera])})")
    state_msgs, target_msgs = read_joint_messages(folder)
    states = state_track(state_msgs)
    actions = action_track(target_msgs, states)
    main, *others = cameras
    images = image_track(folder, topics[main])
    extra = {camera: image_track(folder, topics[camera]) for camera in others}
    frames, stats = build_frames(
        FPS,
        images,
        states,
        actions,
        joints=joints,
        unit=unit,
        spindle=spindle,
        extra_images=extra,
    )
    if not frames:
        counts = ", ".join(f"{c} {len(t)}" for c, t in ((main, images), *extra.items()))
        raise ValueError(f"프레임 없음 (영상 {counts}, 상태 {len(states)}, 목표 {len(actions)})")
    if trim is not None:
        frames, cut_start, cut_end = trim_still(frames, FPS, trim[0], trim[1], unit=unit)
        stats["trim_start_s"] = cut_start / FPS
        stats["trim_end_s"] = cut_end / FPS
        stats["frames"] = len(frames)
        stats["duration_s"] = (len(frames) - 1) / FPS if frames else 0.0

    # Track 번호 → 기록 순서 번호 (iter_raw 가 시각 순이라 같지만 명시). 프레임마다 줄지 않으므로
    # 카메라마다 한 번만 훑으며 쓸 영상만 해독한다
    pickers = {camera: image_picker(folder, topics[camera], camera) for camera in cameras}
    for idx, state, action, extra_idx in frames:
        frame = {
            "observation.state": np.asarray(state, np.float32),
            "action": np.asarray(action, np.float32),
            image_key(main): pickers[main].get(images.values[idx]),
            "task": task,
        }
        for camera, j in extra_idx.items():
            frame[image_key(camera)] = pickers[camera].get(extra[camera].values[j])
        dataset.add_frame(frame)
    dataset.save_episode()
    return stats


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("episodes", nargs="+", help="에피소드 폴더 또는 그 상위 폴더")
    ap.add_argument("--repo-id", required=True, help="데이터셋 이름 (예: a201/so101_fasten_sim)")
    ap.add_argument("--out", required=True, help="출력 폴더 (없어야 한다)")
    ap.add_argument("--source", nargs="*", choices=["sim", "real"], help="출처로 거르기")
    ap.add_argument("--split", nargs="*", choices=["train", "eval"], help="구분으로 거르기")
    ap.add_argument("--include-failures", action="store_true", help="실패 에피소드도 넣는다")
    ap.add_argument("--task", help="모든 에피소드의 task 문장 (기본: 기록의 task)")
    ap.add_argument(
        "--joints",
        nargs="+",
        choices=list(JOINTS),
        help="state·action 에 넣을 관절 (기본: 잠정 형식 관절 1~5, gripper 없음)",
    )
    ap.add_argument("--unit", choices=UNITS, help="관절 단위 (기본 deg, -82)")
    ap.add_argument(
        "--spindle",
        choices=SPINDLE_MODES,
        default="relative",
        help="주축(wrist_roll) 값: relative = 에피소드 시작 기준 누적 각도 (기본, 잠정 형식), "
        "absolute = 측정 원값",
    )
    ap.add_argument(
        "--cameras",
        nargs="+",
        choices=list(CAMERAS),
        default=[MAIN_CAMERA],
        help=f"넣을 카메라 (기본: {MAIN_CAMERA} 만). 예: --cameras wrist head (-194). "
        f"{MAIN_CAMERA} 는 꼭 넣는다 (프레임 기준)",
    )
    ap.add_argument(
        "--trim-still",
        nargs=2,
        type=float,
        metavar=("START", "END"),
        help="앞뒤로 팔이 멈춘 장면을 START / END 초만 남기고 자른다 (예: 0.5 1.0, -185). "
        "기본은 자르지 않음",
    )
    ap.add_argument(
        "--act-v1",
        action="store_true",
        help="ACT v1 (-158·-53 결정): 관절 1~4, rad. --joints·--unit 을 주면 그것이 우선",
    )
    args = ap.parse_args()

    if args.trim_still and min(args.trim_still) < 0:
        sys.exit("--trim-still 은 0 이상이어야 한다")
    if MAIN_CAMERA not in args.cameras:
        sys.exit(f"--cameras 에 {MAIN_CAMERA} 가 있어야 한다 (프레임 기준 카메라)")
    cameras = [MAIN_CAMERA] + [c for c in dict.fromkeys(args.cameras) if c != MAIN_CAMERA]
    out = os.path.expanduser(args.out)
    if os.path.exists(out):
        sys.exit(f"출력 폴더가 이미 있음: {out}")
    metas = select_episodes(
        find_episodes(args.episodes),
        sources=args.source,
        splits=args.split,
        include_failures=args.include_failures,
    )
    if not metas:
        sys.exit("변환할 에피소드가 없음 (경로·거르기 조건 확인)")

    from lerobot.datasets.lerobot_dataset import LeRobotDataset  # 무거워서 인자 검사 뒤에

    joints = list(args.joints or (ACT_V1_JOINTS if args.act_v1 else DEFAULT_JOINTS))
    unit = args.unit or ("rad" if args.act_v1 else "deg")
    joints = [j for j in JOINTS if j in joints]  # URDF 순서로
    joint = {"dtype": "float32", "shape": (len(joints),), "names": feature_names(joints)}
    features = {
        "observation.state": joint,
        "action": dict(joint),
        **{
            image_key(camera): {
                "dtype": "video",
                "shape": IMAGE_SHAPE,
                "names": ["height", "width", "channels"],
            }
            for camera in cameras
        },
    }
    dataset = LeRobotDataset.create(
        repo_id=args.repo_id,
        fps=FPS,
        features=features,
        root=out,
        robot_type=ROBOT_TYPE,
        use_videos=True,
    )
    table, failed = [], []
    for meta in metas:
        t0 = time.time()
        try:
            stats = convert_episode(
                dataset,
                meta,
                args.task or meta["task"],
                joints,
                unit,
                args.spindle,
                cameras,
                args.trim_still,
            )
        except Exception as exc:  # 한 에피소드가 깨져도 나머지는 변환한다
            dataset.clear_episode_buffer()
            failed.append((meta["episode_id"], str(exc)))
            print(f"[건너뜀] {meta['episode_id']}: {exc}", flush=True)
            continue
        row = {k: meta.get(k) for k in ("episode_id", "source", "split", "outcome", "task")}
        row.update(episode_index=len(table), **stats)
        table.append(row)
        other_gaps = "".join(
            f", {c} 차이 최대 {stats[f'{c}_gap_max_ms']:.1f}ms"
            f" (기준 영상과 {stats[f'{c}_vs_main_max_ms']:.1f}ms)"
            for c in cameras[1:]
        )
        print(
            f"[{row['episode_index']}] {meta['episode_id']} {stats['frames']}프레임 "
            f"{stats['duration_s']:.1f}s"
            + (
                f" (멈춤 자름 앞 {stats['trim_start_s']:.1f}s 뒤 {stats['trim_end_s']:.1f}s)"
                if "trim_start_s" in stats
                else ""
            )
            + f" 영상 차이 최대 {stats['image_gap_max_ms']:.1f}ms"
            f"{other_gaps} ({time.time() - t0:.1f}s 걸림)",
            flush=True,
        )
    dataset.finalize()

    with open(os.path.join(out, EPISODE_TABLE), "w", encoding="utf-8") as f:
        json.dump(
            {
                "converter": "robot/tools/dataset/convert.py",
                "joints": joints,
                "unit": unit,
                "spindle": args.spindle if SPINDLE in joints else None,
                "cameras": cameras,
                "units_note": "6번(gripper.pos)을 넣으면 실물에 없는 빈 관절 값이다 (서보 5개). "
                "spindle=relative 면 wrist_roll 은 에피소드 첫 프레임 측정값을 0 으로 둔 누적 각도",
                "episodes": table,
                "skipped": [{"episode_id": e, "reason": r} for e, r in failed],
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(f"완료: {len(table)}개 에피소드 → {out} (건너뜀 {len(failed)}개)")
    return 0 if table else 1


if __name__ == "__main__":
    sys.exit(main())
