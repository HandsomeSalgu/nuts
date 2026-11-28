"""d2_core 단위 테스트 (ROS 없이). 저장소 루트에서 `pytest -q`."""

import math
import os
import struct
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

from d2_core import (  # noqa: E402
    ANGLE_MAX,
    ANGLE_MIN,
    DEVICE_INFO,
    KIND_2D,
    KIND_INFO,
    MAX_RANGE_2D,
    MIN_RANGE_2D,
    POINTS_2D,
    RUN_2D,
    STEP_2D,
    STOP,
    PacketReader,
    command,
    nearest,
    ranges_2d,
    versions,
)


def frame(kind: int, data: bytes) -> bytes:
    """센서가 보내는 패킷. 명령과 같은 틀이다."""
    return command(bytes((kind,)) + data)


def scan_data(mm) -> bytes:
    """센서 순서(왼쪽 끝부터)의 거리 [mm] → 2D 데이터 (앞 4바이트 + LSB 먼저)."""
    return bytes(4) + struct.pack(f"<{len(mm)}H", *mm)


FLAT = scan_data([1000] * POINTS_2D)
# 11/13 mm-01 의 D2 에서 받은 패킷 그대로 (robot/rpi 진단 캡처, 앞 1 m 안팎에 물체)
HERE = os.path.dirname(__file__)
with open(os.path.join(HERE, "d2_2d_packet.hex"), encoding="ascii") as _f:
    REAL_2D = bytes.fromhex(_f.read().strip())
REAL_INFO = bytes.fromhex("5a77ff07001000030500020211")  # 11/13 같은 센서의 장치 정보 응답


def test_commands_match_vendor_sdk():
    # 제조사 D2 SDK cygbot_constant.h: SEND_DEPTH_2D 0x01, SEND_STOP 0x02, DEVICE_INFO 0x10,
    # 데이터 COMMAND_DATA 0x00. 체크섬은 길이부터 XOR (cygbot_parser.cpp calcCheckSum)
    assert RUN_2D == bytes([0x5A, 0x77, 0xFF, 0x02, 0x00, 0x01, 0x00, 0x03])
    assert STOP == bytes([0x5A, 0x77, 0xFF, 0x02, 0x00, 0x02, 0x00, 0x00])
    assert DEVICE_INFO == bytes([0x5A, 0x77, 0xFF, 0x02, 0x00, 0x10, 0x00, 0x12])


def test_real_2d_packet_decodes_to_plausible_ranges():
    packets = PacketReader().feed(REAL_2D)
    assert [(p.kind, len(p.data)) for p in packets] == [(KIND_2D, 326)]
    ranges = ranges_2d(packets[0].data)
    valid = [r for r in ranges if math.isfinite(r)]
    assert len(ranges) == POINTS_2D
    assert len(valid) == 109
    assert (min(valid), max(valid)) == (pytest.approx(0.738), pytest.approx(1.957))
    assert ranges[-1] == pytest.approx(1.219)  # 센서 첫 점(c3 04 = 1219 mm)이 왼쪽 끝


def test_real_2d_prefix_is_d2_timestamp_then_temperature():
    # D2 SDK distance_processor.cpp: 2D 데이터 0~1 = 시각 [µs], 2~3 = 온도 (LSB 먼저)
    data = PacketReader().feed(REAL_2D)[0].data
    timestamp_us, _temperature = struct.unpack_from("<HH", data, 0)
    assert timestamp_us == 44440  # D1 SDK 의 고정 지연 48 ms 와 비슷하다 (d2_driver latency)


def test_range_defaults_follow_d2_sdk():
    # DISTANCE_MIN_VALUE_2D 100 mm, DISTANCE_MAX_VALUE_2D 10000 mm
    assert (MIN_RANGE_2D, MAX_RANGE_2D) == (0.1, 10.0)
    mm = [1000] * POINTS_2D
    mm[-1] = 120  # 0.1~0.2 m 도 거리로 낸다 (11/13 에는 range_min 0.2 로 잘렸다)
    assert ranges_2d(scan_data(mm))[0] == pytest.approx(0.12)


def test_real_device_info_reply():
    packets = PacketReader().feed(REAL_INFO)
    assert [p.kind for p in packets] == [KIND_INFO]
    assert versions(packets[0].data) == ("0.3.5", "0.2.2")


def test_scan_angles_cover_120_degrees():
    assert ANGLE_MIN == pytest.approx(math.radians(-60))
    assert ANGLE_MIN + (POINTS_2D - 1) * STEP_2D == pytest.approx(ANGLE_MAX)
    assert ANGLE_MAX == pytest.approx(math.radians(60))


def test_reader_joins_packet_split_into_single_bytes_after_garbage():
    reader = PacketReader()
    stream = b"\x00\x13\x5a\x77" + frame(KIND_2D, FLAT)
    packets = [p for byte in stream for p in reader.feed(bytes((byte,)))]
    assert [(p.kind, p.data) for p in packets] == [(KIND_2D, FLAT)]


def test_reader_returns_every_packet_in_one_read():
    reader = PacketReader()
    info = frame(KIND_INFO, bytes([1, 2, 3, 4, 5, 6]))
    packets = reader.feed(info + frame(KIND_2D, FLAT) + frame(KIND_2D, FLAT))
    assert [p.kind for p in packets] == [KIND_INFO, KIND_2D, KIND_2D]


def test_reader_drops_bad_checksum_and_finds_next_packet():
    reader = PacketReader()
    bad = bytearray(frame(KIND_2D, FLAT))
    bad[100] ^= 0xFF
    packets = reader.feed(bytes(bad) + frame(KIND_2D, FLAT))
    assert len(packets) == 1
    assert reader.bad_checksums == 1


def test_reader_does_not_wait_on_impossible_length():
    # 잘못 잡은 머리의 길이(65535)를 믿으면 그만큼 쌓일 때까지 진짜 패킷이 묶인다
    reader = PacketReader()
    packets = reader.feed(b"\x5a\x77\xff\xff\xff" + frame(KIND_2D, FLAT))
    assert len(packets) == 1
    assert reader.bad_lengths == 1


def test_reader_skips_zero_length():
    reader = PacketReader()
    packets = reader.feed(b"\x5a\x77\xff\x00\x00" + frame(KIND_2D, FLAT))
    assert len(packets) == 1
    assert reader.bad_lengths == 1


def test_reader_recovers_after_truncated_packet():
    # 앞 패킷이 중간에 끊기면 뒤 패킷 바이트까지 묶여 체크섬이 틀리고, 그 뒤 머리를 다시 찾는다
    reader = PacketReader()
    packets = reader.feed(frame(KIND_2D, FLAT)[:100] + frame(KIND_2D, FLAT))
    assert [(p.kind, p.data) for p in packets] == [(KIND_2D, FLAT)]
    assert reader.bad_checksums == 1


def test_reader_keeps_header_split_at_end_of_read():
    reader = PacketReader()
    whole = frame(KIND_2D, FLAT)
    assert reader.feed(b"\x01\x02" + whole[:2]) == []
    assert len(reader.feed(whole[2:])) == 1


def test_ranges_start_from_right_end_in_metres():
    mm = [1000] * POINTS_2D
    mm[0], mm[-1] = 1500, 2500  # 센서 첫 점 = 왼쪽 끝(+60°)
    ranges = ranges_2d(scan_data(mm))
    assert len(ranges) == POINTS_2D
    assert ranges[0] == pytest.approx(2.5)  # angle_min(-60°, 오른쪽)
    assert ranges[-1] == pytest.approx(1.5)


def test_failure_codes_become_inf():
    mm = [1000] * POINTS_2D
    mm[-1], mm[-2], mm[-3], mm[-4] = 9999, 10000, 16000, 16003
    ranges = ranges_2d(scan_data(mm))
    assert ranges[0] == pytest.approx(9.999)
    assert ranges[1:4] == [math.inf] * 3


def test_ranges_reject_wrong_length():
    with pytest.raises(ValueError):
        ranges_2d(FLAT[:-2])


def test_versions_read_firmware_then_hardware():
    assert versions(bytes([2, 1, 0, 1, 0, 3])) == ("2.1.0", "1.0.3")
    with pytest.raises(ValueError):
        versions(bytes([2, 1, 0]))


def test_nearest_skips_out_of_range_and_inf():
    ranges = [math.inf, 0.05, 3.0, 0.8, 9.0]
    angle, dist = nearest(ranges, -0.2, 0.1, 0.2, 8.0)
    assert dist == pytest.approx(0.8)
    assert angle == pytest.approx(0.1)  # 네 번째 점: -0.2 + 3 × 0.1
    assert nearest([math.inf, 0.05, 9.0], 0.0, 0.1, 0.2, 8.0) is None
