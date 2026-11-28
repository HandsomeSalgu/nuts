"""CygLiDAR D2 드라이버의 순수 로직 (ROS 없이 테스트한다). d2_driver.py 가 쓴다.

패킷 틀·명령·2D 형식은 제조사 D2 SDK (github.com/CygLiDAR-ROS/cyglidar_d2, sdk/ 의
cygbot_constant.h·cygbot_parser.cpp·distance_processor.cpp) 와 같다.
명령과 센서 응답이 같은 틀을 쓴다.

  5A 77 FF | 길이 (LSB, MSB) | 페이로드 = 종류 1바이트 + 데이터 | 체크섬
  길이 = 페이로드 바이트 수 (종류 포함). 체크섬 = 길이 두 바이트부터 페이로드 끝까지 XOR.

  2D 거리 (종류 0x01): 앞 4바이트 + 161점 × 2바이트 (LSB 먼저) [mm], 0.75° 간격으로 120°.
    앞 4바이트는 시각 [µs] 2바이트 + 온도 2바이트 (둘 다 LSB 먼저). 쓰지 않고 건너뛴다.
    11/13 mm-01 실물에서 받은 바이트(test/d2_2d_packet.hex)가 이 형식과 맞는다 (시각 44440 µs).
    처음에 D1 SDK(앞 4바이트 없이 MSB 먼저)와 비교해 맞지 않았던 것은
    센서가 D2 이기 때문이다 (11/16 확인).
    제조사 드라이버는 점 순서를 뒤집어 LaserScan 의 angle_min(-60°, 오른쪽)부터 채운다. 여기도 같다
    (11/13 실물에서 왼쪽 + 확인).
    10000 mm 이상은 측정 실패 코드 (16000 무효, 16001 반사 약함, 16003 포화, 16008 가장자리 등) 라
    inf 로 낸다.
  장치 정보 (종류 0x10): 데이터 0~2 = 펌웨어 버전, 3~5 = 하드웨어 버전.
"""

import math
import struct
from dataclasses import dataclass
from functools import reduce

HEADER = bytes((0x5A, 0x77, 0xFF))
KIND_2D = 0x01
KIND_INFO = 0x10

POINTS_2D = 161
PREFIX_2D = 4  # 2D 데이터 앞의 시각·온도 바이트 수
DATA_2D = PREFIX_2D + 2 * POINTS_2D  # 326
STEP_2D = math.radians(0.75)  # [rad]
ANGLE_MIN = math.radians(-60.0)  # [rad] 오른쪽 끝
ANGLE_MAX = math.radians(60.0)  # [rad] 왼쪽 끝
MIN_RANGE_2D = 0.1  # [m] 제조사 SDK DISTANCE_MIN_VALUE_2D (100 mm). LaserScan range_min 기본값
MAX_VALID_MM = 10000  # 이 값 이상은 측정 실패 (제조사 SDK DISTANCE_MAX_VALUE_2D)
MAX_RANGE_2D = MAX_VALID_MM / 1000.0  # [m] LaserScan range_max 기본값
# 2D 만 받으므로 이보다 긴 길이는 잘못 잡은 머리로 보고 넘긴다.
# 3D(14401바이트) 같은 긴 길이를 믿으면 2D 데이터 속도로는 그만큼 쌓일 때까지
# 몇 초 동안 진짜 패킷이 묶인다
MAX_PAYLOAD = 1 + DATA_2D


def _xor(data: bytes) -> int:
    return reduce(lambda acc, b: acc ^ b, data, 0)


def command(payload: bytes) -> bytes:
    """페이로드(종류 + 데이터)를 패킷 틀에 넣는다."""
    body = struct.pack("<H", len(payload)) + payload
    return HEADER + body + bytes((_xor(body),))


RUN_2D = command(bytes((KIND_2D, 0x00)))
STOP = command(bytes((0x02, 0x00)))
DEVICE_INFO = command(bytes((KIND_INFO, 0x00)))


@dataclass(frozen=True)
class Packet:
    kind: int  # 페이로드 첫 바이트
    data: bytes


class PacketReader:
    """시리얼에서 읽은 조각을 이어 붙여 체크섬이 맞는 패킷만 돌려준다."""

    def __init__(self, max_payload: int = MAX_PAYLOAD):
        self.max_payload = max_payload
        self.bad_checksums = 0
        self.bad_lengths = 0  # 머리는 맞는데 길이가 0 이거나 max_payload 보다 길어 넘긴 수
        self._buf = bytearray()

    def feed(self, chunk: bytes) -> list[Packet]:
        self._buf += chunk
        packets = []
        while True:
            start = self._buf.find(HEADER)
            if start < 0:
                # 머리 앞부분이 끝에 걸려 있을 수 있어 마지막 두 바이트는 남긴다
                del self._buf[: max(0, len(self._buf) - (len(HEADER) - 1))]
                return packets
            del self._buf[:start]
            if len(self._buf) < 5:
                return packets
            length = self._buf[3] | self._buf[4] << 8
            if not 1 <= length <= self.max_payload:
                self.bad_lengths += 1
                del self._buf[:1]
                continue
            end = 5 + length + 1
            if len(self._buf) < end:
                return packets
            frame = bytes(self._buf[:end])
            if _xor(frame[3:-1]) != frame[-1]:
                self.bad_checksums += 1
                del self._buf[:1]
                continue
            del self._buf[:end]
            packets.append(Packet(frame[5], frame[6:-1]))


def ranges_2d(data: bytes) -> list[float]:
    """2D 데이터 → LaserScan ranges [m], angle_min(오른쪽)부터. 측정 실패는 inf."""
    if len(data) != DATA_2D:
        raise ValueError(f"2D 데이터는 {DATA_2D}바이트여야 함: {len(data)}바이트")
    mm = struct.unpack_from(f"<{POINTS_2D}H", data, PREFIX_2D)
    return [m / 1000.0 if m < MAX_VALID_MM else math.inf for m in reversed(mm)]


def versions(data: bytes) -> tuple[str, str]:
    """장치 정보 데이터 → (펌웨어, 하드웨어) 버전."""
    if len(data) < 6:
        raise ValueError(f"장치 정보는 6바이트 이상이어야 함: {len(data)}바이트")
    return ".".join(map(str, data[0:3])), ".".join(map(str, data[3:6]))


def nearest(ranges, angle_min: float, angle_increment: float, range_min: float, range_max: float):
    """range_min~range_max 안에서 가장 가까운 점 (각도 [rad], 거리 [m]). 없으면 None."""
    valid = [(r, i) for i, r in enumerate(ranges) if range_min <= r <= range_max]
    if not valid:
        return None
    dist, i = min(valid)
    return angle_min + i * angle_increment, dist
