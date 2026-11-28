"""생성 파일 - 고치지 말 것.
원본 interfaces/mcu/messages.yaml, 다시 만들기 python3 interfaces/mcu/generate.py.

메시지 데이터(프레임의 DATA 부분) ↔ NamedTuple. 프레임 틀·CRC 는 mcu_frame.py.
"""

import struct
from typing import NamedTuple

VERSION = "B1"

ID_BASE_CMD = 0x200
ID_BASE_CTRL = 0x201
ID_BASE_TEST = 0x202
ID_BASE_CONFIG = 0x210
ID_BASE_CONFIG_ACK = 0x290
ID_BASE_ODOM = 0x281
ID_BASE_STATUS = 0x282
ID_BASE_INFO = 0x2F0
ID_EQ_CONFIG = 0x310
ID_EQ_CONFIG_ACK = 0x390
ID_EQ_BLOCK = 0x381
ID_EQ_SAMPLE = 0x382
ID_EQ_CMD = 0x300
ID_EQ_CTRL = 0x301
ID_EQ_STATUS = 0x384
ID_EQ_POS = 0x385
ID_EQ_INFO = 0x3F0

BASE_CTRL_CMD_ENABLE = 0x01
BASE_CTRL_CMD_DISABLE = 0x02
BASE_CTRL_CMD_CLEAR_FAULT = 0x03
BASE_CTRL_CMD_REQUEST_INFO = 0x04
BASE_CONFIG_PARAM_KP = 0x01
BASE_CONFIG_PARAM_KI = 0x02
BASE_CONFIG_PARAM_ACCEL_LIMIT = 0x03
BASE_CONFIG_PARAM_CMD_TIMEOUT = 0x04
BASE_CONFIG_PARAM_MAX_DUTY = 0x05
BASE_CONFIG_PARAM_STALL_DUTY = 0x06
BASE_CONFIG_PARAM_STALL_TIME = 0x07
BASE_CONFIG_PARAM_MOTOR_SIGN_L = 0x08
BASE_CONFIG_PARAM_MOTOR_SIGN_R = 0x09
BASE_CONFIG_PARAM_ENC_SIGN_L = 0x0A
BASE_CONFIG_PARAM_ENC_SIGN_R = 0x0B
BASE_CONFIG_PARAM_ALERT_ENABLE = 0x0C
BASE_CONFIG_PARAM_FF_GAIN = 0x0D
BASE_CONFIG_PARAM_FF_STATIC = 0x0E
BASE_CONFIG_PARAM_COUNTS_PER_REV = 0x0F
BASE_CONFIG_ACK_RESULT_OK = 0x00
BASE_CONFIG_ACK_RESULT_UNKNOWN_PARAM = 0x01
BASE_CONFIG_ACK_RESULT_OUT_OF_RANGE = 0x02
BASE_CONFIG_ACK_RESULT_BUSY = 0x03
BASE_STATUS_STATE_DISABLED = 0x00
BASE_STATUS_STATE_ENABLED = 0x01
BASE_STATUS_STATE_FAULT = 0x02
BASE_STATUS_STALL_L = 0x01
BASE_STATUS_STALL_R = 0x02
# 출력 중 카운트 변화 없음 (구동 전원 빠짐 포함)
BASE_STATUS_ENCODER_L = 0x04
BASE_STATUS_ENCODER_R = 0x08
# INA226 B 알림 (팩 B = 왼쪽)
BASE_STATUS_OVERCURRENT_L = 0x10
# INA226 A 알림 (팩 A = 오른쪽)
BASE_STATUS_OVERCURRENT_R = 0x20
# 프레임 오류 연속
BASE_STATUS_FRAME_ERRORS = 0x40
BASE_STATUS_FAULT_RESERVED = 0x80
# BASE_CMD 가 끊겨 감속 정지 중. 고장이 아니다 (software-architecture 4-4)
BASE_STATUS_CMD_TIMEOUT_ACTIVE = 0x01
# ALERT_ENABLE = 1
BASE_STATUS_ALERT_ARMED = 0x02
# 마지막 재시작이 독립 워치독 때문 (펌웨어가 멈췄었다)
BASE_STATUS_IWDG_RESET = 0x04
# BASE_TEST duty 를 내는 중
BASE_STATUS_TEST_MODE = 0x08
BASE_INFO_BOARD_EQUIPMENT = 0x01
BASE_INFO_BOARD_BASE = 0x02
EQ_CONFIG_PARAM_ACC_RATE_CODE = 0x01
EQ_CONFIG_PARAM_ACC_DATA_FORMAT = 0x02
EQ_CONFIG_PARAM_ACC_WATERMARK = 0x03
EQ_CONFIG_PARAM_RAMP_ACCEL = 0x10
EQ_CONFIG_PARAM_STROKE_MIN = 0x11
EQ_CONFIG_PARAM_STROKE_MAX = 0x12
EQ_CONFIG_PARAM_PARK_POS = 0x13
EQ_CONFIG_PARAM_HOME_SPEED = 0x14
EQ_CONFIG_PARAM_HOME_TIMEOUT_MS = 0x15
EQ_CONFIG_PARAM_HOME_BACKOFF = 0x16
EQ_CONFIG_PARAM_DWELL_MS = 0x17
EQ_CONFIG_PARAM_MAX_RPS_CENTI = 0x18
EQ_CONFIG_PARAM_DIR_SIGN = 0x19
EQ_CONFIG_PARAM_MICROSTEP = 0x1A
EQ_CONFIG_ACK_RESULT_OK = 0x00
EQ_CONFIG_ACK_RESULT_UNKNOWN_PARAM = 0x01
EQ_CONFIG_ACK_RESULT_OUT_OF_RANGE = 0x02
EQ_CONFIG_ACK_RESULT_BUSY = 0x03
EQ_BLOCK_SENSOR = 0x01
# 블록 마지막 샘플 시점의 상태
EQ_BLOCK_MOTION = 0x06
EQ_BLOCK_MOTION_SHIFT = 0x01
EQ_BLOCK_DIR_NEG = 0x08
# 이 블록 앞에서 센서 FIFO가 넘침(OVERRUN). 앞 블록과 샘플이 이어지지 않음
EQ_BLOCK_GAP = 0x10
# 시각이 워터마크 인터럽트 순간이 아님(밀린 FIFO를 이어 읽음)
EQ_BLOCK_TS_LATE = 0x20
# 블록 도중 운동 상태가 바뀜
EQ_BLOCK_MIXED = 0x40
EQ_BLOCK_BLOCK_RESERVED = 0x80
# 블록 안 순번 0..watermark-1 (오래된 샘플이 0)
EQ_SAMPLE_IDX = 0x1F
EQ_SAMPLE_IDX_SHIFT = 0x00
EQ_SAMPLE_SAMPLE_RESERVED = 0x60
EQ_SAMPLE_SAMPLE_RESERVED_SHIFT = 0x05
EQ_SAMPLE_SAMPLE_SENSOR = 0x80
EQ_CMD_ACTION_HOME = 0x01
EQ_CMD_ACTION_RUN = 0x02
EQ_CMD_ACTION_STOP = 0x03
EQ_CMD_ACTION_PARK = 0x04
EQ_CTRL_CMD_ENABLE = 0x01
EQ_CTRL_CMD_DISABLE = 0x02
EQ_CTRL_CMD_CLEAR_FAULT = 0x03
EQ_CTRL_CMD_REQUEST_INFO = 0x04
EQ_STATUS_STATE_DISABLED = 0x00
EQ_STATUS_STATE_ENABLED = 0x01
EQ_STATUS_STATE_FAULT = 0x02
EQ_STATUS_MODE_NO_HOME = 0x00
EQ_STATUS_MODE_HOMING = 0x01
EQ_STATUS_MODE_IDLE = 0x02
EQ_STATUS_MODE_RUNNING = 0x03
EQ_STATUS_MODE_PARKING = 0x04
EQ_STATUS_FAULT_NONE = 0x00
EQ_STATUS_FAULT_HOMING_TIMEOUT = 0x01
EQ_STATUS_FAULT_HOME_SWITCH_DURING_RUN = 0x02
EQ_STATUS_FAULT_TRAVEL_LIMIT = 0x03
EQ_STATUS_FAULT_SERIAL_FRAME_ERRORS = 0x04
# 원점 있음
EQ_STATUS_HOMED = 0x01
# 주차 위치에 멈춤
EQ_STATUS_PARKED = 0x02
# S_A DEVID 0xE5 확인
EQ_STATUS_SENSOR_A_OK = 0x04
EQ_STATUS_SENSOR_B_OK = 0x08
# 가속도 블록을 보내는 중
EQ_STATUS_MEASURING = 0x10
# 마지막 재시작이 워치독 때문
EQ_STATUS_IWDG_RESET = 0x20
# 원점 스위치 눌림
EQ_POS_HOME_SWITCH = 0x01
# 지금 방향 − (모터 쪽)
EQ_POS_DIR_NEG = 0x02
EQ_POS_MOTION = 0x0C
EQ_POS_MOTION_SHIFT = 0x02
EQ_INFO_BOARD_EQUIPMENT = 0x01
EQ_INFO_BOARD_BASE = 0x02


class BaseCmd(NamedTuple):
    """BASE_CMD (agreed)."""

    left: int
    right: int
    seq: int


class BaseCtrl(NamedTuple):
    """BASE_CTRL (draft)."""

    cmd: int


class BaseTest(NamedTuple):
    """BASE_TEST (draft)."""

    left: int
    right: int


class BaseConfig(NamedTuple):
    """BASE_CONFIG (draft)."""

    param: int
    reserved: int
    value: float


class BaseConfigAck(NamedTuple):
    """BASE_CONFIG_ACK (draft)."""

    param: int
    result: int
    applied: float


class BaseOdom(NamedTuple):
    """BASE_ODOM (agreed)."""

    left: int
    right: int
    t_us: int


class BaseStatus(NamedTuple):
    """BASE_STATUS (draft)."""

    state: int
    faults: int
    flags: int
    reserved: int
    cmd_timeouts: int
    last_seq: int


class BaseInfo(NamedTuple):
    """BASE_INFO (draft)."""

    git: int
    board: int
    proto: int
    dirty: int
    reserved: int


class EqConfig(NamedTuple):
    """EQ_CONFIG (agreed)."""

    param: int
    reserved: int
    value: int


class EqConfigAck(NamedTuple):
    """EQ_CONFIG_ACK (agreed)."""

    param: int
    result: int
    applied: int


class EqBlock(NamedTuple):
    """EQ_BLOCK (agreed)."""

    seq: int
    flags: int
    t_last_us: int
    steps: int


class EqSample(NamedTuple):
    """EQ_SAMPLE (agreed)."""

    seq: int
    sensor_idx: int
    x: int
    y: int
    z: int


class EqCmd(NamedTuple):
    """EQ_CMD (draft)."""

    action: int
    rps_centi: int
    measure: int


class EqCtrl(NamedTuple):
    """EQ_CTRL (draft)."""

    cmd: int


class EqStatus(NamedTuple):
    """EQ_STATUS (draft)."""

    state: int
    mode: int
    fault: int
    flags: int
    home_error: int
    overruns_a: int
    overruns_b: int


class EqPos(NamedTuple):
    """EQ_POS (draft)."""

    position: int
    step_hz: int
    pos_flags: int
    reserved: int


class EqInfo(NamedTuple):
    """EQ_INFO (draft)."""

    git: int
    board: int
    proto: int
    dirty: int
    reserved: int


_FORMATS = {
    ID_BASE_CMD: ("BASE_CMD", "<hhH", BaseCmd),
    ID_BASE_CTRL: ("BASE_CTRL", "<B", BaseCtrl),
    ID_BASE_TEST: ("BASE_TEST", "<hh", BaseTest),
    ID_BASE_CONFIG: ("BASE_CONFIG", "<BBf", BaseConfig),
    ID_BASE_CONFIG_ACK: ("BASE_CONFIG_ACK", "<BBf", BaseConfigAck),
    ID_BASE_ODOM: ("BASE_ODOM", "<HHI", BaseOdom),
    ID_BASE_STATUS: ("BASE_STATUS", "<BBBBHH", BaseStatus),
    ID_BASE_INFO: ("BASE_INFO", "<IBBBB", BaseInfo),
    ID_EQ_CONFIG: ("EQ_CONFIG", "<BBi", EqConfig),
    ID_EQ_CONFIG_ACK: ("EQ_CONFIG_ACK", "<BBi", EqConfigAck),
    ID_EQ_BLOCK: ("EQ_BLOCK", "<BBIH", EqBlock),
    ID_EQ_SAMPLE: ("EQ_SAMPLE", "<BBhhh", EqSample),
    ID_EQ_CMD: ("EQ_CMD", "<BHB", EqCmd),
    ID_EQ_CTRL: ("EQ_CTRL", "<B", EqCtrl),
    ID_EQ_STATUS: ("EQ_STATUS", "<BBBBhBB", EqStatus),
    ID_EQ_POS: ("EQ_POS", "<iHBB", EqPos),
    ID_EQ_INFO: ("EQ_INFO", "<IBBBB", EqInfo),
}
_IDS = {cls: msg_id for msg_id, (_name, _fmt, cls) in _FORMATS.items()}


def name(msg_id: int) -> str:
    return _FORMATS[msg_id][0] if msg_id in _FORMATS else f"0x{msg_id:03X}"


def pack(msg: NamedTuple) -> tuple[int, bytes]:
    """메시지 → (ID, 데이터). 범위를 넘는 값은 ValueError."""
    msg_id = _IDS[type(msg)]
    try:
        return msg_id, struct.pack(_FORMATS[msg_id][1], *msg)
    except struct.error as err:
        raise ValueError(f"{_FORMATS[msg_id][0]}: {err}") from err


def unpack(msg_id: int, data: bytes):
    """(ID, 데이터) → 메시지. 모르는 ID 는 None, 길이가 틀리면 ValueError."""
    if msg_id not in _FORMATS:
        return None
    msg_name, fmt, cls = _FORMATS[msg_id]
    if len(data) != struct.calcsize(fmt):
        size = struct.calcsize(fmt)
        raise ValueError(f"{msg_name}: {size}바이트여야 함: {len(data)}바이트")
    return cls(*struct.unpack(fmt, data))
