"""act_v2_offline_check 의 torch 없이 도는 부분 테스트 (데이터셋 점검, 영상 변환).

python -m pytest -q ai/scripts/test_act_v2_offline_check.py
"""

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import act_v2_offline_check as oc  # noqa: E402

NAMES = [f"{j}.pos" for j in oc.lim.ARM_JOINTS]


def make_meta(tmp_path, *, names=NAMES, cameras=("wrist", "head"), unit="rad", shape=(480, 640, 3)):
    """convert.py --act-v1 --cameras wrist head 가 남기는 것과 같은 모양의 meta."""
    joint = {"dtype": "float32", "shape": [len(names)], "names": list(names)}
    features = {"observation.state": joint, "action": dict(joint)}
    for camera in cameras:
        features[f"observation.images.{camera}"] = {"dtype": "video", "shape": list(shape)}
    meta = tmp_path / "meta"
    meta.mkdir()
    (meta / "info.json").write_text(json.dumps({"features": features}))
    (meta / "a201_episodes.json").write_text(json.dumps({"unit": unit}))
    return tmp_path


def test_converter_output_passes(tmp_path):
    assert oc.check_dataset(make_meta(tmp_path)) == []


def test_missing_head_camera(tmp_path):
    problems = oc.check_dataset(make_meta(tmp_path, cameras=("wrist",)))
    assert any("observation.images.head" in p for p in problems)


def test_joint_order_and_unit(tmp_path):
    swapped = [NAMES[1], NAMES[0], *NAMES[2:]]
    problems = oc.check_dataset(make_meta(tmp_path, names=swapped, unit="deg"))
    assert any("관절 순서" in p for p in problems)
    assert any("rad" in p for p in problems)


def test_five_joints_rejected(tmp_path):
    problems = oc.check_dataset(make_meta(tmp_path, names=[*NAMES, "wrist_roll.pos"]))
    assert any("모양" in p for p in problems)


def test_wrong_image_size(tmp_path):
    problems = oc.check_dataset(make_meta(tmp_path, shape=(720, 1280, 3)))
    assert any("IMAGE_SHAPE" in p for p in problems)


def test_image_to_hwc_uint8_like_the_robot_path():
    chw_float = np.zeros((3, 480, 640), dtype=np.float32)
    chw_float[0] = 1.0  # 빨강
    img = oc.hwc_uint8(chw_float)
    assert img.shape == (480, 640, 3) and img.dtype == np.uint8
    assert tuple(img[0, 0]) == (255, 0, 0)
    chw_uint8 = (chw_float * 255).astype(np.uint8)
    assert np.array_equal(oc.hwc_uint8(chw_uint8), img)


def test_observation_keys_match_the_robot_script():
    item = {
        "observation.state": np.arange(4, dtype=np.float64),
        "observation.images.wrist": np.zeros((3, 480, 640), dtype=np.uint8),
        "observation.images.head": np.zeros((3, 480, 640), dtype=np.uint8),
    }
    obs = oc.observation(item)
    assert set(obs) == {"observation.state", "observation.images.wrist", "observation.images.head"}
    assert obs["observation.state"].dtype == np.float32
    assert obs["observation.images.head"].shape == oc.trial.IMAGE_SHAPE
