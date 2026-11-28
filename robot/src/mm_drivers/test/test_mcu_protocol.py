"""MCU 프레임·메시지 단위 테스트 (ROS 없이).

interfaces/mcu/messages.yaml 의 test_vectors 를 쓴다.
"""

import importlib.util
import math
import os
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "nodes"))

import mcu_messages as mm  # noqa: E402
from mcu_frame import FrameParser, crc16_ccitt_false, encode_frame  # noqa: E402

SPEC = yaml.safe_load((ROOT / "interfaces/mcu/messages.yaml").read_text(encoding="utf-8"))
VECTORS = SPEC["test_vectors"]
SIZES = {"u8": 1, "u16": 2, "u32": 4, "i16": 2, "i32": 4, "f32": 4}


def message_class(name: str):
    return getattr(mm, "".join(p.capitalize() for p in name.split("_")))


def test_crc_check_value():
    assert crc16_ccitt_false(b"123456789") == 0x29B1


def test_generated_files_match_yaml():
    gen_path = ROOT / "interfaces/mcu/generate.py"
    spec = importlib.util.spec_from_file_location("mcu_generate", gen_path)
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen.main(["--check"]) == 0, "python3 interfaces/mcu/generate.py 로 다시 만든다"


@pytest.mark.parametrize("vec", VECTORS, ids=[v["message"] for v in VECTORS])
def test_vector_encodes_to_frame(vec):
    msg = message_class(vec["message"])(**vec["value"])
    msg_id, data = mm.pack(msg)
    assert encode_frame(msg_id, data) == bytes.fromhex(vec["frame_hex"])


@pytest.mark.parametrize("vec", VECTORS, ids=[v["message"] for v in VECTORS])
def test_vector_frame_decodes_to_value(vec):
    frames = FrameParser().feed(bytes.fromhex(vec["frame_hex"]))
    assert len(frames) == 1
    msg = mm.unpack(*frames[0])
    assert mm.name(frames[0][0]) == vec["message"]
    for key, value in vec["value"].items():
        got = getattr(msg, key)
        assert got == (pytest.approx(value) if isinstance(value, float) else value), key


def test_parser_resyncs_after_garbage_and_bad_crc():
    good = encode_frame(mm.ID_BASE_ODOM, mm.pack(mm.BaseOdom(1, 2, 3))[1])
    bad = bytearray(good)
    bad[6] ^= 0xFF
    parser = FrameParser()
    # 쓰레기 + CRC 틀린 프레임 + 1바이트씩 들어오는 정상 프레임
    stream = b"\x00\xaa\x13" + bytes(bad) + good
    frames = [f for b in stream for f in parser.feed(bytes((b,)))]
    assert frames == [(mm.ID_BASE_ODOM, good[4:-2])]
    assert parser.crc_errors >= 1


def test_parser_skips_impossible_length():
    good = encode_frame(mm.ID_BASE_CTRL, b"\x01")
    frames = FrameParser().feed(b"\xaa\x00\x02\x09" + good)  # LEN 9 는 프레임이 아니다
    assert frames == [(mm.ID_BASE_CTRL, b"\x01")]


def test_unpack_unknown_id_and_wrong_length():
    assert mm.unpack(0x7FF, b"") is None
    with pytest.raises(ValueError):
        mm.unpack(mm.ID_BASE_ODOM, b"\x00" * 7)


def test_pack_rejects_out_of_range():
    with pytest.raises(ValueError):
        mm.pack(mm.BaseCmd(40000, 0, 0))


def test_encode_frame_rejects_long_data():
    with pytest.raises(ValueError):
        encode_frame(0x200, bytes(9))


def test_every_message_fits_in_eight_bytes():
    for m in SPEC["messages"]:
        assert sum(SIZES[f["type"]] for f in m["fields"]) <= 8, m["name"]


def test_bit_constants():
    assert mm.BASE_STATUS_STALL_L == 0x01
    assert mm.BASE_STATUS_CMD_TIMEOUT_ACTIVE == 0x01  # flags 바이트 (faults 와 다른 바이트)
    assert mm.EQ_BLOCK_MOTION == 0x06 and mm.EQ_BLOCK_MOTION_SHIFT == 1
    config = mm.unpack(mm.ID_BASE_CONFIG, bytes.fromhex("040000004040"))
    assert math.isclose(config.value, 3.0)
