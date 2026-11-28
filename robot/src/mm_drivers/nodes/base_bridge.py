#!/usr/bin/env python3
"""차체 브리지: NUCLEO #2(차체 MCU) ↔ ROS 2 (software-architecture 8장 base_bridge).

  MCU → /odom/wheel (nav_msgs/Odometry), TF odom → base_footprint,
        /base/status (mm_interfaces/BaseStatus)
  /cmd_vel (geometry_msgs/Twist) → BASE_CMD 50 Hz (바퀴 목표 각속도. 명령이 곧 하트비트)
  /base/enable · /base/disable · /base/clear_fault (std_srvs/Trigger) → BASE_CTRL
  /base/test_duty (geometry_msgs/Vector3, x = 왼쪽, y = 오른쪽 duty -1..1) → BASE_TEST
        (첫 구동 시험: 펌웨어가 속도 루프를 끄고 duty 를 그대로 낸다)

  ros2 run mm_drivers base_bridge.py
  ros2 run mm_drivers base_bridge.py --ros-args -p port:=/dev/pts/5   # 가짜 MCU (fake_base_mcu.py)

IMU·EKF 없이 바퀴 오도메트리만 쓰므로(-50 결정) TF odom → base_footprint 를
이 노드가 낸다 (publish_tf).
EKF 를 다시 넣으면 publish_tf:=false 로 끈다.
속도 루프·명령 타임아웃 정지·워치독은 MCU 펌웨어가 한다 (하드웨어 문서 3-2, 6-2 ①).
이 노드는 계산과 중계만 한다.
시리얼 프레임과 메시지는 interfaces/mcu/messages.yaml (mcu_frame.py, mcu_messages.py).
"""

import math
import os
import signal
import sys
import time

import rclpy
import serial
from geometry_msgs.msg import TransformStamped, Twist, Vector3
from mm_interfaces.msg import BaseStatus
from nav_msgs.msg import Odometry
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from rclpy.time import Time
from std_srvs.srv import Trigger
from tf2_ros import TransformBroadcaster

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcu_messages as mm  # noqa: E402
from base_core import (  # noqa: E402
    McuClock,
    WheelOdometry,
    Wheels,
    fresh_command,
    to_mrad,
    wheel_targets,
)
from mcu_frame import FrameParser, encode_frame  # noqa: E402

READ_TIMEOUT = 0.005  # [s] 시리얼 읽기가 이보다 오래 막히지 않게 (타이머·서비스가 밀리지 않게)
# BASE_CONFIG 로 보낼 수 있는 펌웨어 파라미터 (messages.yaml BASE_CONFIG.param).
# ROS 파라미터 mcu.<이름 소문자>. 값이 NaN(기본)이면 보내지 않아 펌웨어 기본값을 쓴다
CONFIG_PARAMS = {
    name[len("BASE_CONFIG_PARAM_") :].lower(): value
    for name, value in vars(mm).items()
    if name.startswith("BASE_CONFIG_PARAM_")
}
FAULT_BITS = {
    mm.BASE_STATUS_STALL_L: "STALL_L",
    mm.BASE_STATUS_STALL_R: "STALL_R",
    mm.BASE_STATUS_ENCODER_L: "ENCODER_L",
    mm.BASE_STATUS_ENCODER_R: "ENCODER_R",
    mm.BASE_STATUS_OVERCURRENT_L: "OVERCURRENT_L",
    mm.BASE_STATUS_OVERCURRENT_R: "OVERCURRENT_R",
    mm.BASE_STATUS_FRAME_ERRORS: "FRAME_ERRORS",
}
STATE_NAMES = {0: "DISABLED", 1: "ENABLED", 2: "FAULT"}
ACK_NAMES = {0: "OK", 1: "모르는 번호", 2: "범위 밖", 3: "ENABLED 라 거절"}


def fault_names(faults: int) -> list[str]:
    return [label for bit, label in FAULT_BITS.items() if faults & bit]


class BaseBridge(Node):
    def __init__(self):
        super().__init__("base_bridge")
        p = self.declare_parameter
        self.port = p("port", "/dev/base_mcu").value
        self.baud = p("baud", 921600).value
        self.wheels = Wheels(
            radius=p("wheel_radius", 0.03375).value,  # [m] CAD (sim/mm_base_export), 실측으로 보정
            separation=p("wheel_separation", 0.247).value,  # [m] CAD
            counts_per_rev=p("counts_per_rev", 1320).value,  # 11 펄스 × 4체배 × 1:30
        )
        self.odom_frame = p("odom_frame", "odom").value
        self.base_frame = p("base_frame", "base_footprint").value
        self.publish_tf = p("publish_tf", True).value
        self.max_wheel = p("max_wheel_speed", 15.0).value  # [rad/s] 바퀴 각속도 상한 (≈ 0.5 m/s)
        self.cmd_timeout = p("cmd_timeout", 0.5).value  # [s] /cmd_vel 이 이만큼 없으면 0 을 보낸다
        self.link_timeout = p("link_timeout", 0.5).value  # [s] MCU 프레임이 이만큼 없으면 끊김
        self.mcu_config = {name: p(f"mcu.{name}", math.nan).value for name in sorted(CONFIG_PARAMS)}

        self.odom_pub = self.create_publisher(Odometry, "odom/wheel", 10)
        self.status_pub = self.create_publisher(BaseStatus, "base/status", 10)
        self.tf = TransformBroadcaster(self) if self.publish_tf else None
        self.create_subscription(Twist, "cmd_vel", self._on_cmd_vel, 10)
        self.create_subscription(Vector3, "base/test_duty", self._on_test_duty, 10)
        self.create_service(Trigger, "base/enable", self._srv(mm.BASE_CTRL_CMD_ENABLE))
        self.create_service(Trigger, "base/disable", self._srv(mm.BASE_CTRL_CMD_DISABLE))
        self.create_service(Trigger, "base/clear_fault", self._srv(mm.BASE_CTRL_CMD_CLEAR_FAULT))
        self.create_timer(1.0 / p("cmd_rate", 50.0).value, self._send_cmd)
        self.create_timer(0.1, self._check_link)

        self.serial = None
        self.parser = FrameParser()
        self.clock = McuClock()
        self.odom = WheelOdometry(self.wheels)
        self.cmd = (0.0, 0.0)  # 마지막 /cmd_vel (v, w)
        self.cmd_at = None  # 받은 시각 (monotonic)
        self.test_duty = (0.0, 0.0)  # 마지막 /base/test_duty (왼쪽, 오른쪽)
        self.test_at = None
        self.seq = 0
        self.last_frame_at = None  # monotonic
        self.link_ok = False
        self.status = BaseStatus()
        self.config_sent = False
        self.reported_crc = 0

    # ---------------------------------------------------------------- 시리얼
    def open(self):
        # exclusive: 브리지가 둘 뜨면 두 번째는 열지 못하고 끝난다 (프레임을 나눠 가지지 않게)
        self.serial = serial.Serial(self.port, self.baud, timeout=READ_TIMEOUT, exclusive=True)
        self.serial.reset_input_buffer()
        self.get_logger().info(f"{self.port} 열림 ({self.baud} bps)")
        self._send(mm.BaseCtrl(mm.BASE_CTRL_CMD_REQUEST_INFO))

    def _send(self, msg):
        msg_id, data = mm.pack(msg)
        self.serial.write(encode_frame(msg_id, data))

    def step(self):
        """받은 바이트를 처리한다. 끊기면 OSError (serial.SerialException 도 OSError)."""
        chunk = self.serial.read(self.serial.in_waiting or 1)
        if not chunk:
            return
        arrival = self.get_clock().now().nanoseconds * 1e-9
        for msg_id, data in self.parser.feed(chunk):
            try:
                msg = mm.unpack(msg_id, data)
            except ValueError as err:
                self.get_logger().warn(f"프레임 버림: {err}", throttle_duration_sec=5.0)
                continue
            self.last_frame_at = time.monotonic()
            if isinstance(msg, mm.BaseOdom):
                self._on_odom(msg, arrival)
            elif isinstance(msg, mm.BaseStatus):
                self._on_status(msg)
            elif isinstance(msg, mm.BaseInfo):
                self._on_info(msg)
            elif isinstance(msg, mm.BaseConfigAck):
                self._on_config_ack(msg)
        if self.parser.crc_errors > self.reported_crc:
            self.get_logger().warn(
                f"CRC 틀린 프레임 누적 {self.parser.crc_errors}개", throttle_duration_sec=5.0
            )
            self.reported_crc = self.parser.crc_errors

    # ---------------------------------------------------------------- MCU → ROS
    def _on_odom(self, msg, arrival: float):
        t_us = self.clock.unwrap(msg.t_us)
        if t_us is None:
            self.get_logger().warn(
                "MCU 시각이 뒤로 감: MCU 가 다시 켜졌다. 카운터 기준·설정을 새로 잡는다"
            )
            self.clock.reset()
            self.odom.reset_baseline()
            self.config_sent = False
            t_us = self.clock.unwrap(msg.t_us)
        stamp = self.clock.stamp(t_us, arrival)
        pose = self.odom.update(msg.left, msg.right, stamp)
        if pose is None:
            return

        odom = Odometry()
        odom.header.stamp = Time(nanoseconds=int(stamp * 1e9)).to_msg()
        odom.header.frame_id = self.odom_frame
        odom.child_frame_id = self.base_frame
        odom.pose.pose.position.x = pose.x
        odom.pose.pose.position.y = pose.y
        odom.pose.pose.orientation.z = math.sin(pose.yaw / 2.0)
        odom.pose.pose.orientation.w = math.cos(pose.yaw / 2.0)
        odom.twist.twist.linear.x = pose.v
        odom.twist.twist.angular.z = pose.w
        # 바퀴 오도메트리만: x·y·yaw 는 쌓이는 오차, 나머지(z·roll·pitch)는 쓰지 않음
        odom.pose.covariance = _diag(0.01, 0.01, 1e6, 1e6, 1e6, 0.05)
        odom.twist.covariance = _diag(0.001, 1e6, 1e6, 1e6, 1e6, 0.01)
        self.odom_pub.publish(odom)

        if self.tf is not None:
            tf = TransformStamped()
            tf.header = odom.header
            tf.child_frame_id = self.base_frame
            tf.transform.translation.x = pose.x
            tf.transform.translation.y = pose.y
            tf.transform.rotation = odom.pose.pose.orientation
            self.tf.sendTransform(tf)

    def _on_status(self, msg):
        old = self.status
        status = BaseStatus()
        status.state = msg.state
        status.link_ok = True
        status.faults = msg.faults
        status.fault_names = fault_names(msg.faults)
        status.cmd_timeout_active = bool(msg.flags & mm.BASE_STATUS_CMD_TIMEOUT_ACTIVE)
        status.iwdg_reset = bool(msg.flags & mm.BASE_STATUS_IWDG_RESET)
        status.cmd_timeouts = msg.cmd_timeouts
        status.last_seq = msg.last_seq
        status.firmware = old.firmware
        self.status = status
        self.status_pub.publish(status)

        state = STATE_NAMES.get(msg.state, str(msg.state))
        if msg.state != old.state or not old.link_ok:
            self.get_logger().info(f"MCU 상태 {state}")
        if msg.faults and msg.faults != old.faults:
            self.get_logger().error(f"MCU 고장: {', '.join(status.fault_names)}")
        if status.iwdg_reset and not old.iwdg_reset:
            self.get_logger().warn("MCU 가 워치독으로 다시 켜졌다 (펌웨어가 멈췄었다)")
        if msg.state == mm.BASE_STATUS_STATE_DISABLED and not self.config_sent:
            self._send_config()

    def _on_info(self, msg):
        firmware = f"{msg.git:08x}" + ("-dirty" if msg.dirty else "")
        self.status.firmware = firmware
        self.get_logger().info(f"MCU 펌웨어 {firmware}, 보드 {msg.board}, 메시지 판 {msg.proto}")

    def _on_config_ack(self, msg):
        name = next((k for k, v in CONFIG_PARAMS.items() if v == msg.param), hex(msg.param))
        if msg.result == mm.BASE_CONFIG_ACK_RESULT_OK:
            self.get_logger().info(f"MCU 설정 {name} = {msg.applied:g}")
        else:
            result = ACK_NAMES.get(msg.result, msg.result)
            self.get_logger().warn(f"MCU 설정 {name} 거절 ({result}), 지금 값 {msg.applied:g}")

    def _send_config(self):
        """설정한 mcu.* 파라미터를 BASE_CONFIG 로 보낸다 (DISABLED 일 때, MCU 가 켜질 때마다)."""
        self.config_sent = True
        for name, value in self.mcu_config.items():
            if not math.isnan(value):
                self._send(mm.BaseConfig(CONFIG_PARAMS[name], 0, float(value)))

    # ---------------------------------------------------------------- ROS → MCU
    def _on_test_duty(self, msg: Vector3):
        self.test_duty = (msg.x, msg.y)
        self.test_at = time.monotonic()

    def _on_cmd_vel(self, msg: Twist):
        self.cmd = (msg.linear.x, msg.angular.z)
        self.cmd_at = time.monotonic()

    def _send_cmd(self):
        """BASE_CMD 를 cmd_rate 로 보낸다. 명령이 하트비트다.

        ⚠️ 안전 로직 (사람 검토 대상): /cmd_vel 이 cmd_timeout 보다 오래되면
        0 을 보낸다 (fresh_command).
        """
        if self.serial is None:
            return
        now = time.monotonic()
        if self.test_at is not None and now - self.test_at <= self.cmd_timeout:
            # 첫 구동 시험: 펌웨어가 속도 루프를 끄고 duty 를 그대로 낸다 (ENABLED 일 때만 받는다)
            left, right = (max(-1000, min(1000, round(d * 1000))) for d in self.test_duty)
            self._send(mm.BaseTest(left, right))
            return
        v, w = fresh_command(now, self.cmd_at, self.cmd, self.cmd_timeout)
        left, right = wheel_targets(v, w, self.wheels, self.max_wheel)
        self.seq = (self.seq + 1) & 0xFFFF
        self._send(mm.BaseCmd(to_mrad(left), to_mrad(right), self.seq))

    def _srv(self, cmd: int):
        label = {
            mm.BASE_CTRL_CMD_ENABLE: "ENABLE",
            mm.BASE_CTRL_CMD_DISABLE: "DISABLE",
            mm.BASE_CTRL_CMD_CLEAR_FAULT: "고장 해제",
        }[cmd]

        def handle(_request, response):
            if self.serial is None or not self.link_ok:
                response.success = False
                response.message = f"{label} 못 보냄: MCU 연결 없음"
                return response
            if cmd == mm.BASE_CTRL_CMD_ENABLE:
                # ⚠️ 안전 로직 (사람 검토 대상): 켜지자마자 옛 명령으로 튀지 않게 남은 명령을 지운다
                self.cmd, self.cmd_at = (0.0, 0.0), None
            self._send(mm.BaseCtrl(cmd))
            state = STATE_NAMES.get(self.status.state, "?")
            response.success = True
            response.message = f"{label} 보냄 (지금 {state}, 결과는 /base/status)"
            self.get_logger().info(response.message)
            return response

        return handle

    def _check_link(self):
        now = time.monotonic()
        ok = self.last_frame_at is not None and now - self.last_frame_at < self.link_timeout
        if ok == self.link_ok:
            return
        self.link_ok = ok
        if not ok:
            self.get_logger().error(
                f"MCU 프레임이 {self.link_timeout:.1f}초 넘게 없음 (전원·USB·펌웨어 확인)"
            )
            self.status.link_ok = False
            self.status_pub.publish(self.status)

    def close(self):
        """⚠️ 안전 로직 (사람 검토 대상): 끝낼 때 0 명령 몇 번 뒤 DISABLE.

        못 보내도 MCU 명령 타임아웃이 세운다.
        """
        if self.serial is None or not self.serial.is_open:
            return
        try:
            for _ in range(3):
                self.seq = (self.seq + 1) & 0xFFFF
                self._send(mm.BaseCmd(0, 0, self.seq))
            self._send(mm.BaseCtrl(mm.BASE_CTRL_CMD_DISABLE))
            self.serial.flush()
            self.get_logger().info("0 명령과 DISABLE 보냄")
        except OSError as err:
            self.get_logger().warn(f"끝내며 DISABLE 을 보내지 못함: {err} (MCU 타임아웃이 세운다)")
        finally:
            self.serial.close()


def _diag(*values: float) -> list[float]:
    cov = [0.0] * 36
    for i, value in enumerate(values):
        cov[i * 7] = value
    return cov


def _interrupt(_signum, _frame):
    raise KeyboardInterrupt


def main():
    # d2_driver 와 같은 이유로 신호를 직접 받는다 (정리 중 0 명령·DISABLE 을 보내야 한다).
    # SIGINT 도 직접 건다: 셸 스크립트에서 & 로 띄우면 SIGINT 무시를 물려받아 Ctrl-C 정리를 건너뛴다
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    signal.signal(signal.SIGINT, _interrupt)
    signal.signal(signal.SIGTERM, _interrupt)
    node = BaseBridge()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    code = 0
    try:
        node.open()
        while True:
            node.step()
            executor.spin_once(timeout_sec=0)
    except OSError as err:
        node.get_logger().error(
            f"{node.port}: {err}. 장치 이름 규칙·연결 확인 (robot/rpi/README.md '장치 이름 고정')"
        )
        code = 1
    except KeyboardInterrupt:
        pass
    finally:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        node.close()
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()
    sys.exit(code)


if __name__ == "__main__":
    main()
