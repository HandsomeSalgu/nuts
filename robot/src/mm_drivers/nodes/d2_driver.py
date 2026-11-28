#!/usr/bin/env python3
"""CygLiDAR D2 2D 드라이버: /scan (sensor_msgs/LaserScan) 을 낸다.

D2 의 USB-UART(/dev/lidar, robot/rpi/udev 규칙)를 열어 장치 정보를 묻고 2D 모드로 돌린다.
2D 만 낸다 (SLAM·Nav2 는 /scan 만 본다). 3D(/lidar/points)는 쓰는 곳이 생기면 더한다.
제조사 ROS 2 드라이버를 쓰지 않는 이유는 README (질문 28).

  ros2 run mm_drivers d2_driver.py
  ros2 run mm_drivers d2_driver.py --ros-args -p port:=/dev/ttyUSB0

포트를 못 열거나 읽다가 끊기면 오류를 남기고 종료 코드 1로 끝난다 (/scan 없이 떠 있지 않게).
끝낼 때 센서에 정지 명령을 보낸다.
"""

import os
import signal
import sys
import termios
import time

import rclpy
import serial
from rclpy.duration import Duration
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.signals import SignalHandlerOptions
from sensor_msgs.msg import LaserScan

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from d2_core import (  # noqa: E402
    ANGLE_MAX,
    ANGLE_MIN,
    DEVICE_INFO,
    KIND_2D,
    KIND_INFO,
    MAX_RANGE_2D,
    MIN_RANGE_2D,
    RUN_2D,
    STEP_2D,
    STOP,
    PacketReader,
    ranges_2d,
    versions,
)

INFO_WAIT = 3.0  # [s] 장치 정보 응답을 기다리는 시간. 제조사 드라이버도 묻고 3초 뒤 모드를 보낸다
# [s] 포트를 연 뒤 첫 명령까지 기다리는 시간.
# 열자마자 보낸 장치 정보 요청은 답이 없었고 (11/16 실물),
# 0.5초 기다린 11/13 원시 캡처는 답을 받았다
OPEN_SETTLE = 0.5
# [s] 2D 모드를 요청한 뒤(또는 마지막 스캔 뒤) 이만큼 스캔이 없으면 오류를 남기고 다시 요청한다
# (센서가 다시 켜졌거나 명령을 놓친 경우)
RETRY = 3.0
READ_TIMEOUT = 0.1  # [s] 읽기가 이보다 오래 막히지 않게 (Ctrl-C, 끊김 검사)


class D2Driver(Node):
    def __init__(self):
        super().__init__("d2_driver")
        self.port = self.declare_parameter("port", "/dev/lidar").value
        self.baud = self.declare_parameter("baud", 3000000).value  # 센서 기본값
        # [s] 측정 → 받기 지연. D1 제조사 드라이버의 값이다.
        # D2 제조사 드라이버는 패킷 앞의 시각 [µs] (실물 44 ms) + 받는 데 걸린 시간을 뺀다.
        # 거의 같아 고정값으로 둔다
        self.latency = Duration(seconds=self.declare_parameter("latency", 0.048).value)

        self.scan = LaserScan()
        self.scan.header.frame_id = self.declare_parameter("frame_id", "lidar_link").value
        self.scan.angle_min = ANGLE_MIN
        self.scan.angle_max = ANGLE_MAX
        self.scan.angle_increment = STEP_2D
        # [m] 제조사 D2 SDK 의 2D 범위 (slam 설정과 같다)
        self.scan.range_min = self.declare_parameter("range_min", MIN_RANGE_2D).value
        self.scan.range_max = self.declare_parameter("range_max", MAX_RANGE_2D).value
        self.pub = self.create_publisher(LaserScan, "scan", qos_profile_sensor_data)

        self.reader = PacketReader()
        self.serial = None
        self.info_seen = False
        self.asked_at = None  # 장치 정보를 물은 시각 (monotonic)
        self.run_at = None  # 2D 모드를 켠 시각
        self.last_scan_at = None
        self.reported_bad = 0

    def open(self):
        """포트를 열고 장치 정보를 묻는다. 못 열면 serial.SerialException."""
        self.serial = serial.Serial(self.port, self.baud, timeout=READ_TIMEOUT)
        time.sleep(OPEN_SETTLE)
        self.serial.reset_input_buffer()
        self.serial.write(DEVICE_INFO)
        self.asked_at = time.monotonic()
        self.get_logger().info(f"{self.port} 열림 ({self.baud} bps), 장치 정보 요청")

    def step(self):
        """받은 바이트를 처리한다. 읽다가 끊기면 OSError (serial.SerialException 도 OSError 다)."""
        chunk = self.serial.read(self.serial.in_waiting or 1)
        scans = []
        for packet in self.reader.feed(chunk):
            if packet.kind == KIND_2D:
                scans.append(packet)
            elif packet.kind == KIND_INFO and not self.info_seen:
                self._on_info(packet)
        if scans:
            # 밀린 패킷이 한 번에 오면 모두 지금 시각으로 찍히므로 가장 새 것만 낸다
            self._publish(scans[-1])
        now = time.monotonic()
        if self.run_at is None:
            if self.info_seen or now - self.asked_at > INFO_WAIT:
                if not self.info_seen:
                    self.get_logger().warn(
                        f"장치 정보 응답이 {INFO_WAIT:.0f}초 안에 없음. 그래도 2D 모드를 요청한다"
                    )
                self._request_2d(now)
        elif now - max(self.last_scan_at or 0.0, self.run_at) > RETRY:
            self.get_logger().error(
                f"2D 스캔이 {RETRY:.0f}초 넘게 없어 2D 모드를 다시 요청한다 "
                "(센서 전원·배선, baud 확인)"
            )
            self._request_2d(now)
        self._report_dropped()

    def _request_2d(self, now: float):
        self.serial.write(RUN_2D)
        self.run_at = now
        self.get_logger().info("2D 모드 요청")

    def _on_info(self, packet):
        self.info_seen = True
        try:
            fw, hw = versions(packet.data)
        except ValueError as err:
            self.get_logger().warn(f"장치 정보를 읽지 못함: {err}")
            return
        self.get_logger().info(f"CygLiDAR D2 응답: 펌웨어 {fw}, 하드웨어 {hw}")

    def _publish(self, packet):
        try:
            self.scan.ranges = ranges_2d(packet.data)
        except ValueError as err:
            self.get_logger().warn(f"2D 패킷 버림: {err}", throttle_duration_sec=5.0)
            return
        self.scan.header.stamp = (self.get_clock().now() - self.latency).to_msg()
        self.pub.publish(self.scan)
        if self.last_scan_at is None:
            self.get_logger().info(f"/scan 발행 시작 (frame {self.scan.header.frame_id})")
        self.last_scan_at = time.monotonic()

    def _report_dropped(self):
        dropped = self.reader.bad_checksums + self.reader.bad_lengths
        if dropped > self.reported_bad:
            self.get_logger().warn(
                f"버린 패킷 누적: 체크섬 틀림 {self.reader.bad_checksums}개, "
                f"길이 이상 {self.reader.bad_lengths}개 (잡음 또는 baud 불일치)",
                throttle_duration_sec=5.0,
            )
            self.reported_bad = dropped

    def close(self):
        """센서를 멈추고 포트를 닫는다."""
        if self.serial is None or not self.serial.is_open:
            return
        try:
            self.serial.write(STOP)
            self.serial.flush()
            self.get_logger().info("정지 명령 보냄")
        except (OSError, termios.error) as err:  # 연결이 끊긴 뒤면 쓰기·flush(tcdrain)가 실패한다
            self.get_logger().warn(f"정지 명령을 보내지 못함: {err}")
        finally:
            self.serial.close()


def _interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    # 종료 신호(Ctrl-C, launch 가 보내는 SIGTERM)는 KeyboardInterrupt 로 받아 정지 명령을 보낸 뒤
    # 직접 닫는다. rclpy 가 신호를 받으면 루프 도중에 컨텍스트를 먼저 닫아 spin_once·로그가 실패한다
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGTERM, _interrupt)
    node = D2Driver()
    # 읽기 사이사이에 돌려 파라미터 조회 등에 답한다
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    code = 0
    try:
        node.open()
        while True:
            node.step()
            executor.spin_once(timeout_sec=0)
    except OSError as err:  # serial.SerialException 포함. 뽑히면 in_waiting 이 OSError 를 낸다
        node.get_logger().error(
            f"{node.port}: {err}. 장치 이름 규칙·연결 확인 (robot/rpi/README.md '장치 이름 고정')"
        )
        code = 1
    except KeyboardInterrupt:
        pass
    finally:
        # 정리 중 두 번째 신호(launch 는 SIGINT 뒤 SIGTERM 을 보낸다)가 정지 명령을 끊지 않게 한다
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        node.close()
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()
    sys.exit(code)


if __name__ == "__main__":
    main()
