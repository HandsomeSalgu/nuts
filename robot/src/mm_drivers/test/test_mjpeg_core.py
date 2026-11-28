"""mjpeg_core 단위 테스트 (ROS·OpenCV·카메라 없이). 저장소 루트에서 `pytest -q`."""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

from mjpeg_core import (  # noqa: E402
    COMPRESSED_FORMAT,
    EOI,
    FAIL_LIMIT,
    MAX_FPS,
    MAX_SIDE,
    MJPG,
    RAW_ENCODING,
    SOI,
    FailureTimer,
    check_params,
    fourcc_text,
    image_fields,
    jpeg_payload,
    raw_wanted,
)

JPEG = SOI + b"\xff\xe0\x00\x10JFIF\x00" + b"\x12\x34" * 10 + EOI


def test_params_ok():
    assert check_params("/dev/head_camera", 640, 480, 30.0) == ""
    assert check_params("/dev/video0", MAX_SIDE, 1, MAX_FPS) == ""


@pytest.mark.parametrize(
    "device,width,height,fps,word",
    [
        ("", 640, 480, 30.0, "video_device"),
        (None, 640, 480, 30.0, "video_device"),
        ("/dev/x", 0, 480, 30.0, "width"),
        ("/dev/x", MAX_SIDE + 1, 480, 30.0, "width"),
        ("/dev/x", 640, -1, 30.0, "height"),
        ("/dev/x", 640, 480, 0.0, "fps"),
        ("/dev/x", 640, 480, MAX_FPS + 1, "fps"),
    ],
)
def test_params_rejected(device, width, height, fps, word):
    assert word in check_params(device, width, height, fps)


def test_jpeg_kept_as_is():
    assert jpeg_payload(JPEG) == JPEG


def test_padding_after_eoi_cut():
    # 카메라 버퍼(bytesused)가 EOI 뒤에 0 을 채워 오는 경우
    assert jpeg_payload(JPEG + b"\x00" * 7) == JPEG


@pytest.mark.parametrize(
    "buffer",
    [
        b"",
        b"\x00\x00" + JPEG,  # SOI 로 시작하지 않음 (YUYV 등 다른 형식)
        SOI + b"\x12\x34",  # 끝 표시가 없음 (잘린 프레임)
        SOI,
        b"\xff\xd8\xd9",  # 시작 표시와 끝 표시가 겹침
        SOI[:1] + EOI,
    ],
)
def test_not_jpeg(buffer):
    assert jpeg_payload(buffer) is None


def test_fourcc():
    code = ord("M") | ord("J") << 8 | ord("P") << 16 | ord("G") << 24
    assert fourcc_text(float(code)) == MJPG
    assert fourcc_text(0.0) == "\0\0\0\0"


def test_raw_only_with_subscribers():
    assert raw_wanted(0) is False
    assert raw_wanted(1) is True
    assert raw_wanted(3) is True


def test_image_fields():
    assert image_fields((480, 640, 3)) == {
        "height": 480,
        "width": 640,
        "encoding": RAW_ENCODING,
        "is_bigendian": 0,
        "step": 1920,
    }


@pytest.mark.parametrize("shape", [None, (480, 640), (480, 640, 4), (0, 640, 3), (480, 0, 3)])
def test_image_fields_rejected(shape):
    assert image_fields(shape) is None


def test_format_names_jpeg():
    # web_video_server ros_compressed 는 format 에 "jpeg" 가 있어야 image/jpeg 로 보낸다
    assert "jpeg" in COMPRESSED_FORMAT
    assert RAW_ENCODING == "bgr8"


def test_failure_timer():
    timer = FailureTimer()
    assert timer.failed(10.0) is False  # 처음 못 받은 때부터 센다
    assert timer.failed(10.0 + FAIL_LIMIT) is False
    assert timer.failed(10.0 + FAIL_LIMIT + 0.01) is True
    timer.ok()
    assert timer.failed(20.0) is False
    assert timer.failed(20.5) is False


def test_failure_timer_limit():
    timer = FailureTimer(0.2)
    timer.failed(0.0)
    assert timer.failed(0.3) is True
