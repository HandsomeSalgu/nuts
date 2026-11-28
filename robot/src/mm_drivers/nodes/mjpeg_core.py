"""MJPEG 카메라 캡처(mjpeg_camera.py)의 ROS·OpenCV 없는 부분.

카메라가 USB 로 보낸 JPEG 한 장을 확인하고, ROS 메시지에 넣을 값을 만든다.
"""

SOI = b"\xff\xd8"  # JPEG 시작 표시
EOI = b"\xff\xd9"  # JPEG 끝 표시
# CompressedImage.format. usb_cam(mjpeg2rgb, rgb8) 뒤의 image_transport compressed 가
# 붙이던 값과 같게 둔다 (web_video_server ros_compressed 는 "jpeg" 가 들어 있는지만 본다,
# 변환기는 format 을 보지 않는다)
COMPRESSED_FORMAT = "rgb8; jpeg compressed bgr8"
RAW_ENCODING = "bgr8"  # cv2.imdecode 결과 그대로 낸다 (rgb8 로 바꾸는 계산을 아낀다)
MAX_SIDE = 4096  # [px] 크기 상한 (C920 최대 1920×1080)
MAX_FPS = 60.0
FAIL_LIMIT = 1.0  # [s] 영상을 이만큼 이어서 못 받으면 끝낸다
MJPG = "MJPG"  # V4L2 형식 이름 (FOURCC)


def check_params(device: str, width: int, height: int, fps: float) -> str:
    """잘못된 값이면 이유, 맞으면 빈 문자열."""
    if not isinstance(device, str) or not device:
        return f"video_device 가 비었다: {device!r}"
    for name, value in (("width", width), ("height", height)):
        if not 0 < value <= MAX_SIDE:
            return f"{name} 는 1~{MAX_SIDE} px 여야 한다: {value}"
    if not 0.0 < fps <= MAX_FPS:
        return f"fps 는 0 보다 크고 {MAX_FPS:g} 이하여야 한다: {fps}"
    return ""


def jpeg_payload(buffer: bytes) -> bytes | None:
    """카메라 버퍼에서 JPEG 한 장 (SOI ~ 마지막 EOI). JPEG 가 아니면 None.

    끝에 붙은 채움 바이트는 자른다."""
    if not buffer.startswith(SOI):
        return None
    end = buffer.rfind(EOI)
    if end < len(SOI):
        return None
    return buffer[: end + len(EOI)]


def fourcc_text(code: float) -> str:
    """OpenCV CAP_PROP_FOURCC 값(실수) → 'MJPG' 같은 네 글자."""
    value = int(code)
    return "".join(chr((value >> (8 * i)) & 0xFF) for i in range(4))


def raw_wanted(subscribers: int) -> bool:
    """풀린 영상(image_raw)은 구독자가 있을 때만 만든다 (웹 mjpeg 형식·시뮬과 같은 경로)."""
    return subscribers > 0


def image_fields(shape) -> dict | None:
    """풀린 영상 배열 모양 (높이, 너비, 3) → sensor_msgs/Image 의 크기 칸. 모양이 다르면 None."""
    if shape is None or len(shape) != 3 or shape[2] != 3 or shape[0] <= 0 or shape[1] <= 0:
        return None
    height, width, channels = (int(v) for v in shape)
    return {
        "height": height,
        "width": width,
        "encoding": RAW_ENCODING,
        "is_bigendian": 0,
        "step": width * channels,
    }


class FailureTimer:
    """영상을 못 받은 시간이 FAIL_LIMIT 를 넘었는지 본다 (한 장이라도 받으면 다시 센다)."""

    def __init__(self, limit: float = FAIL_LIMIT):
        self.limit = limit
        self.since = None  # 이어서 못 받기 시작한 시각 [s]

    def ok(self) -> None:
        self.since = None

    def failed(self, now: float) -> bool:
        if self.since is None:
            self.since = now
        return now - self.since > self.limit
