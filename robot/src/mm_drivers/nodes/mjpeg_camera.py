#!/usr/bin/env python3
"""MJPEG USB 카메라: 카메라가 압축한 JPEG 를 풀지 않고 그대로 낸다.

머리 카메라 C920 에 쓴다.

usb_cam 0.8.1 은 JPEG 를 풀어(mjpeg2rgb) Image 로 내고, 녹화·웹용 압축 토픽은 image_transport 가
그것을 다시 JPEG 로 압축한다 (11/17 Pi: usb_cam 한 코어의 23 %). 풀지 않고 내는 usb_cam raw_mjpeg 는
0.8.1 에서 깨져 있어 (upstream issue #346·#389) 이 노드로 바꿨다.

  ros2 run mm_drivers mjpeg_camera.py --ros-args -r __ns:=/head_camera
  ros2 run mm_drivers mjpeg_camera.py --ros-args -r __ns:=/head_camera -p video_device:=/dev/video0

낸다 (이름공간 /head_camera 일 때):
  /head_camera/image_raw/compressed  sensor_msgs/CompressedImage, 카메라 JPEG 그대로.
                                     녹화·웹(ros_compressed)이 받는다
  /head_camera/image_raw             sensor_msgs/Image bgr8. 구독자가 있을 때만 풀어서 낸다
                                     (웹 mjpeg 형식이 이것을 받는다. 아무도 안 받으면 풀지 않는다)
파라미터: video_device (/dev/head_camera), width 640, height 480, fps 30,
frame_id (head_camera_optical_frame).
시각은 프레임을 받은 때. camera_info 는 내지 않는다 (보정값이 없고 쓰는 곳도 없다).

장치를 못 열거나 MJPG 형식·크기가 안 되거나, 1초 넘게 JPEG 를 못 받으면
오류를 남기고 종료 코드 1로 끝난다.
자동 초점·노출 끄기는 이 노드가 하지 않는다 (teleop_real.launch.py 가 v4l2-ctl 로 쓴다).
"""

import array
import os
import signal
import sys
import threading
import time

import cv2
import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException, SingleThreadedExecutor
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import CompressedImage, Image
from std_msgs.msg import Header

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mjpeg_core import (  # noqa: E402
    COMPRESSED_FORMAT,
    MJPG,
    FailureTimer,
    check_params,
    fourcc_text,
    image_fields,
    jpeg_payload,
    raw_wanted,
)

QUEUE = 5  # 발행 대기열 (reliable: web_video_server ros_compressed 가 reliable 로 구독한다)
RETRY_WAIT = 0.01  # [s] 읽기에 실패하면 이만큼 쉬고 다시 읽는다
SPIN_JOIN = 1.0  # [s] 끝낼 때 spin 스레드를 기다리는 시간


class MjpegCamera(Node):
    def __init__(self):
        super().__init__("mjpeg_camera")
        p = self.declare_parameter
        self.device = p("video_device", "/dev/head_camera").value
        self.width = int(p("width", 640).value)
        self.height = int(p("height", 480).value)
        self.fps = float(p("fps", 30.0).value)
        self.frame_id = p("frame_id", "head_camera_optical_frame").value
        error = check_params(self.device, self.width, self.height, self.fps)
        if error:
            raise ValueError(error)
        self.jpeg_pub = self.create_publisher(CompressedImage, "image_raw/compressed", QUEUE)
        self.raw_pub = self.create_publisher(Image, "image_raw", QUEUE)
        self.capture = None

    def open(self):
        """장치를 MJPG 로 연다. 안 되면 OSError."""
        capture = cv2.VideoCapture(self.device, cv2.CAP_V4L2)
        if not capture.isOpened():
            raise OSError(f"{self.device} 를 열지 못함")
        # 형식을 먼저 정해야 크기·fps 가 MJPG 기준으로 맞춰진다
        capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*MJPG))
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        capture.set(cv2.CAP_PROP_FPS, self.fps)
        # 풀지 않고 카메라 버퍼(JPEG 바이트)를 그대로 받는다
        capture.set(cv2.CAP_PROP_CONVERT_RGB, 0)
        got = (
            fourcc_text(capture.get(cv2.CAP_PROP_FOURCC)),
            int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)),
            int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        )
        if got != (MJPG, self.width, self.height):
            capture.release()
            raise OSError(f"{self.device}: {MJPG} {self.width}x{self.height} 요청, 받은 형식 {got}")
        self.capture = capture
        self.get_logger().info(
            f"{self.device} 열림: {MJPG} {self.width}x{self.height} "
            f"{capture.get(cv2.CAP_PROP_FPS):g} fps → {self.jpeg_pub.topic_name} (JPEG 그대로)"
        )

    def run(self):
        """프레임을 받아 낸다. 1초 넘게 JPEG 를 못 받으면 OSError."""
        fails = FailureTimer()
        while rclpy.ok():
            ok, frame = self.capture.read()
            stamp = self.get_clock().now().to_msg()
            payload = jpeg_payload(frame.tobytes()) if ok and frame is not None else None
            if payload is None:
                if fails.failed(time.monotonic()):
                    raise OSError(f"{self.device}: {fails.limit:g}초 넘게 JPEG 를 못 받음")
                if ok:
                    self.get_logger().warn(
                        "JPEG 가 아닌 프레임 버림 (MJPG 형식인지 확인)", throttle_duration_sec=5.0
                    )
                time.sleep(RETRY_WAIT)
                continue
            fails.ok()
            self._publish(payload, Header(stamp=stamp, frame_id=self.frame_id))

    def _publish(self, payload: bytes, header: Header):
        msg = CompressedImage(header=header, format=COMPRESSED_FORMAT)
        msg.data = array.array("B", payload)  # array 로 넣어야 바이트마다 검사하지 않는다
        self.jpeg_pub.publish(msg)
        if raw_wanted(self.raw_pub.get_subscription_count()):
            self._publish_raw(payload, header)

    def _publish_raw(self, payload: bytes, header: Header):
        image = cv2.imdecode(np.frombuffer(payload, np.uint8), cv2.IMREAD_COLOR)
        fields = image_fields(None if image is None else image.shape)
        if fields is None:
            self.get_logger().warn(
                "JPEG 를 풀지 못함 (image_raw 건너뜀)", throttle_duration_sec=5.0
            )
            return
        msg = Image(header=header, **fields)
        msg.data = array.array("B", image.tobytes())
        self.raw_pub.publish(msg)

    def close(self):
        if self.capture is not None:
            self.capture.release()
            self.capture = None


def _spin(executor):
    """매개변수 서비스 등을 받는다 (캡처는 주 스레드가 한다)."""
    try:
        executor.spin()
    except ExternalShutdownException:
        pass


def _interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    # 종료 신호(Ctrl-C, launch 의 SIGTERM)는 KeyboardInterrupt 로 받아 직접 닫는다.
    # d2_driver 와 같은 이유: rclpy 가 신호를 받으면 캡처 루프 도중에 컨텍스트를 먼저 닫아
    # publish 가 실패한다. SIGINT 도 직접 건다: 셸 스크립트에서 & 로 띄우면
    # SIGINT 무시를 물려받는다 (base_bridge 와 같다)
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGINT, _interrupt)
    signal.signal(signal.SIGTERM, _interrupt)
    node = MjpegCamera()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    spinner = threading.Thread(target=_spin, args=(executor,), daemon=True)
    spinner.start()
    code = 0
    try:
        node.open()
        node.run()
    except OSError as err:
        node.get_logger().error(
            f"{err}. 장치 이름 규칙·연결 확인 (robot/rpi/README.md '장치 이름 고정')"
        )
        code = 1
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        node.close()
        executor.shutdown()
        # spin 스레드가 끝난 뒤 노드를 지운다 (기다리는 중에 지우면 프로세스가 abort 로 끝난다)
        spinner.join(timeout=SPIN_JOIN)
        node.destroy_node()
        rclpy.try_shutdown()
    sys.exit(code)


if __name__ == "__main__":
    main()
