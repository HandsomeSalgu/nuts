"""MCU 시리얼 프레임 (ROS 없이 테스트한다). base_bridge.py 가 쓴다.

  SOF 0xAA | ID (u16 LE) | LEN (u8, 0~8) | DATA | CRC-16/CCITT-FALSE (u16 LE, ID·LEN·DATA 에 대해)

규격은 interfaces/mcu/messages.yaml 의 frame, 하드웨어 문서 7-1.
진동 규격의 기준 구현(tools/vibration_ref/vib_ref.py)의
crc16_ccitt_false·encode_frame·FrameParser 를
그대로 옮겼다 (같은 테스트 벡터를 통과한다). 데이터 해석은 생성 모듈 mcu_messages.py.
"""

import struct

SOF = 0xAA
MAX_DATA = 8


def crc16_ccitt_false(data: bytes, crc: int = 0xFFFF) -> int:
    """poly 0x1021, init 0xFFFF, 반사 없음, xorout 0. 검사값 '123456789' → 0x29B1."""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def encode_frame(msg_id: int, data: bytes) -> bytes:
    if not 0 <= len(data) <= MAX_DATA:
        raise ValueError(f"LEN 은 0~{MAX_DATA}: {len(data)}")
    body = struct.pack("<HB", msg_id, len(data)) + data
    return bytes([SOF]) + body + struct.pack("<H", crc16_ccitt_false(body))


class FrameParser:
    """바이트 흐름 → [(ID, 데이터)]. SOF 를 찾고 LEN ≤ 8, CRC 가 맞을 때만 인정한다.

    틀리면 1바이트 밀어 다시 찾는다 (데이터 안의 0xAA 도 괜찮다).
    """

    def __init__(self) -> None:
        self.buf = bytearray()
        self.frames = 0
        self.crc_errors = 0
        self.skipped_bytes = 0

    def feed(self, chunk: bytes) -> list[tuple[int, bytes]]:
        self.buf += chunk
        out: list[tuple[int, bytes]] = []
        while True:
            i = self.buf.find(SOF)
            if i < 0:
                self.skipped_bytes += len(self.buf)
                self.buf.clear()
                break
            if i:
                self.skipped_bytes += i
                del self.buf[:i]
            if len(self.buf) < 4:
                break
            ln = self.buf[3]
            if ln > MAX_DATA:
                del self.buf[0]
                self.skipped_bytes += 1
                continue
            total = 4 + ln + 2
            if len(self.buf) < total:
                break
            body = bytes(self.buf[1 : 4 + ln])
            (crc,) = struct.unpack_from("<H", self.buf, 4 + ln)
            if crc != crc16_ccitt_false(body):
                self.crc_errors += 1
                del self.buf[0]
                self.skipped_bytes += 1
                continue
            (msg_id,) = struct.unpack_from("<H", body, 0)
            out.append((msg_id, body[3:]))
            self.frames += 1
            del self.buf[:total]
        return out
