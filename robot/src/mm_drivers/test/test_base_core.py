"""base_core 단위 테스트 (ROS 없이): 카운터·시각 이어 붙이기, 오도메트리, 명령 변환."""

import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

from base_core import (  # noqa: E402
    McuClock,
    WheelOdometry,
    Wheels,
    counter_delta,
    fresh_command,
    to_mrad,
    wheel_targets,
)

# CAD 값 (sim/mm_base_export frames.json), 11 펄스 × 4 × 1:30
WHEELS = Wheels(radius=0.03375, separation=0.247, counts_per_rev=1320)


def test_counter_delta_crosses_wrap_both_ways():
    assert counter_delta(0xFFF0, 0x0010) == 32
    assert counter_delta(0x0010, 0xFFF0) == -32
    assert counter_delta(100, 100) == 0


def test_clock_unwraps_u32_and_detects_mcu_restart():
    clock = McuClock()
    assert clock.unwrap(0xFFFF_FF00) == 0xFFFF_FF00
    assert clock.unwrap(0x0000_0100) == 0x1_0000_0100  # 넘침
    assert clock.unwrap(0x0000_0050) is None  # 조금 뒤로 = MCU 가 다시 켜짐
    clock.reset()
    assert clock.unwrap(0x50) == 0x50


def test_clock_uses_smallest_delay_as_offset():
    clock = McuClock()
    # MCU 1.000 s 에 잰 값이 Pi 10.003 s 에, 1.010 s 값이 10.011 s 에 도착 (지연 3 ms, 1 ms)
    clock.stamp(1_000_000, 10.003)
    assert clock.stamp(1_010_000, 10.011) == pytest.approx(10.011)  # 오프셋 9.001
    assert clock.stamp(1_020_000, 10.030) == pytest.approx(10.021)  # 늦게 와도 같은 오프셋


def feed(odom, steps, dl, dr, dt=0.01, start=(0, 0), t0=0.0):
    left, right = start
    odom.update(left & 0xFFFF, right & 0xFFFF, t0)
    pose = None
    for i in range(1, steps + 1):
        left, right = left + dl, right + dr
        pose = odom.update(left & 0xFFFF, right & 0xFFFF, t0 + i * dt)
    return pose


def test_first_frame_only_sets_baseline():
    odom = WheelOdometry(WHEELS)
    assert odom.update(1234, 5678, 0.0) is None


def test_straight_across_counter_wrap():
    odom = WheelOdometry(WHEELS)
    pose = feed(odom, 100, 13, 13, start=(0xFFFF - 500, 0xFFFF - 500))  # 1300 카운트
    assert pose.x == pytest.approx(1300 * WHEELS.metres_per_count)
    assert pose.y == pytest.approx(0.0, abs=1e-12)
    assert pose.yaw == pytest.approx(0.0, abs=1e-12)
    assert pose.v == pytest.approx(13 * WHEELS.metres_per_count / 0.01)
    assert pose.w == pytest.approx(0.0, abs=1e-12)


def test_spin_in_place_returns_to_start():
    odom = WheelOdometry(WHEELS)
    step = 10
    counts = round(math.pi * WHEELS.separation / WHEELS.metres_per_count)  # 360° 에 바퀴마다
    pose = feed(odom, counts // step, -step, step)
    turned = (counts // step) * step * WHEELS.metres_per_count * 2 / WHEELS.separation
    assert pose.yaw == pytest.approx(math.atan2(math.sin(turned), math.cos(turned)), abs=1e-9)
    assert math.hypot(pose.x, pose.y) == pytest.approx(0.0, abs=1e-9)
    assert pose.w > 0  # 왼쪽으로 돈다 (+)


def test_faster_right_wheel_turns_left():
    pose = feed(WheelOdometry(WHEELS), 200, 5, 10)
    assert pose.yaw > 0 and pose.y > 0 and pose.x > 0


def test_restart_keeps_pose_and_takes_new_baseline():
    odom = WheelOdometry(WHEELS)
    pose = feed(odom, 10, 10, 10)
    odom.reset_baseline()
    assert odom.update(0, 0, 5.0) is None  # MCU 가 다시 켜져 카운터 0
    again = odom.update(10, 10, 5.01)
    assert again.x == pytest.approx(pose.x + 10 * WHEELS.metres_per_count)


def test_wheel_targets_keep_curvature_when_limited():
    left, right = wheel_targets(0.2, 0.0, WHEELS, max_wheel=20.0)
    assert left == pytest.approx(0.2 / WHEELS.radius) and right == pytest.approx(left)
    left, right = wheel_targets(1.0, 2.0, WHEELS, max_wheel=10.0)
    assert max(abs(left), abs(right)) == pytest.approx(10.0)
    v_left = 1.0 - 2.0 * WHEELS.separation / 2
    v_right = 1.0 + 2.0 * WHEELS.separation / 2
    assert left / right == pytest.approx(v_left / v_right)
    left, right = wheel_targets(0.0, 1.0, WHEELS, max_wheel=20.0)
    assert left == pytest.approx(-right) and right > 0  # 제자리 왼쪽 회전


def test_to_mrad_rounds_and_clamps():
    assert to_mrad(1.2345) == 1234 or to_mrad(1.2345) == 1235
    assert to_mrad(-40.0) == -32767
    assert to_mrad(40.0) == 32767


def test_fresh_command_goes_to_zero_after_timeout():
    assert fresh_command(10.0, None, (0.3, 0.1), 0.5) == (0.0, 0.0)
    assert fresh_command(10.0, 9.6, (0.3, 0.1), 0.5) == (0.3, 0.1)
    assert fresh_command(10.0, 9.4, (0.3, 0.1), 0.5) == (0.0, 0.0)
