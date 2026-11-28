/* 모형 설비 펌웨어 앱 (NUCLEO #1). 설명은 equip_app.h.
 *
 * ⚠️ 사람 검토 필수 (CLAUDE.md 모터 제어·정지·워치독, 11/16 AI 초안 허용).
 *    ⚠️ 표시한 함수는 줄 단위로 검토하고 README.md '첫 구동 시험' 을 마친 뒤 머지한다.
 *
 * 상태 (software-architecture 4-5, equipment-protocol.md 5.2)
 *   DISABLED: EN 꺼짐.                  ENABLE → ENABLED / NO_HOME
 *   ENABLED : NO_HOME → HOME → HOMING → IDLE ⇄ RUN → RUNNING, PARK → PARKING → IDLE(주차), STOP → 감속 → IDLE
 *   FAULT   : EN 꺼짐, 고장 코드 래치.   CLEAR_FAULT → DISABLED
 * 원점은 켜질 때·DISABLE·고장 뒤 없어진다 (EN 이 꺼지면 블록이 밀릴 수 있다). 다시 HOME 해야 RUN·PARK 를 받는다.
 * 좌표: 스텝, 원점 = 스위치가 눌린 자리에서 HOME_BACKOFF 만큼 물러난 곳 = 0, + = 모터에서 멀어짐.
 */
#include "equip_app.h"

#include <math.h>
#include <string.h>

#include "equip_port.h"
#include "mcu_frame.h"
#include "mcu_messages.h"

#if defined(__has_include)
#if __has_include("fw_version.h")
#include "fw_version.h" /* tools/make_version.sh 가 빌드 전에 만든다 */
#endif
#endif
#ifndef FW_GIT_HASH
#define FW_GIT_HASH 0x00000000u
#endif
#ifndef FW_GIT_DIRTY
#define FW_GIT_DIRTY 1u
#endif

#define PROTO_VERSION 1u
#define REPORT_DIV 100u       /* EQ_POS·EQ_STATUS 10 Hz */
#define DT (1.0f / (float)EQUIP_TICK_HZ)
#define V_START 200.0f        /* [스텝/s] 시작·끝 속도. 이보다 느리게는 내지 않는다 */
#define FULL_STEPS 200
#define LIMIT_MARGIN 200      /* [스텝] 이동 한계 여유 (STROKE_MAX 너머, 0 아래) */
#define FRAME_ERROR_LIMIT 20u /* ENABLED 에서 정상 프레임 없이 CRC 오류가 이만큼 이어지면 FAULT */
#define HOME_ERROR_NONE INT16_MIN

enum { MOTION_STOP = 0, MOTION_ACCEL = 1, MOTION_CONST = 2, MOTION_DECEL = 3 };
enum { HOME_SEEK, HOME_BACKOFF };

typedef struct {
    int32_t ramp_accel, stroke_min, stroke_max, park_pos, home_speed, home_timeout_ms, home_backoff;
    int32_t dwell_ms, max_rps_centi, dir_sign, microstep;
    int32_t acc_rate_code, acc_data_format, acc_watermark;
} config_t;

/* 출발값: 1/16 스텝(축 한 바퀴 3200 스텝), 리드 8 mm 면 9600 스텝 = 24 mm. 실물 스트로크로 게이트웨이가 바꾼다 */
static const config_t DEFAULTS = {
    .ramp_accel = 6400,
    .stroke_min = 800,
    .stroke_max = 9600,
    .park_pos = 5200,
    .home_speed = 800,
    .home_timeout_ms = 30000,
    .home_backoff = 400,
    .dwell_ms = 500,
    .max_rps_centi = 500,
    .dir_sign = 1,
    .microstep = 16,
    .acc_rate_code = 0x0E,
    .acc_data_format = 0x0B,
    .acc_watermark = 16,
};

static struct {
    config_t cfg;
    uint8_t state, mode, fault;
    bool homed, parked, iwdg_reset, measuring, status_dirty, stop_requested;
    int16_t home_error;
    uint32_t tick;
    /* 운동: 인터럽트와 같이 쓰는 것은 volatile */
    volatile int32_t pos;
    volatile int8_t dir; /* +1 = 모터에서 멀어짐 */
    volatile bool stepping;
    volatile bool has_target;
    volatile int32_t target;
    volatile bool home_hit, switch_fault, travel_fault;
    volatile int32_t pos_at_switch;
    float v;    /* 지금 스텝 속도 [스텝/s] */
    float vmax; /* 이번 이동의 최고 속도 */
    uint8_t motion;
    bool pending; /* 멈춘 뒤 시작할 이동 */
    int32_t pending_target;
    float pending_v;
    uint8_t home_phase;
    uint32_t home_started;
    bool home_ref_valid;
    bool dwelling;
    uint32_t dwell_until;
    float run_v;
    uint32_t crc_seen, crc_run;
    mcu_parser_t parser;
} s;

/* ---------------------------------------------------------------- 보내기 */
static void send(uint16_t id, const uint8_t *data, uint8_t len)
{
    uint8_t frame[MCU_MAX_FRAME];
    size_t n = mcu_frame_encode(id, data, len, frame);
    equip_port_send(frame, n);
}

static void send_status(void)
{
    uint8_t flags = 0;
    flags |= s.homed ? MCU_EQ_STATUS_HOMED : 0u;
    flags |= s.parked ? MCU_EQ_STATUS_PARKED : 0u;
    flags |= s.iwdg_reset ? MCU_EQ_STATUS_IWDG_RESET : 0u;
    /* SENSOR_*_OK·MEASURING: 가속도계(ADXL345) 코드가 들어오면 채운다 (README '아직 없는 것') */
    mcu_eq_status_t m = {s.state, s.mode, s.fault, flags, s.home_error, 0, 0};
    uint8_t b[MCU_LEN_EQ_STATUS];
    mcu_pack_eq_status(&m, b);
    send(MCU_ID_EQ_STATUS, b, MCU_LEN_EQ_STATUS);
    s.status_dirty = false;
}

static void send_pos(void)
{
    uint8_t flags = 0;
    flags |= equip_port_home_pressed() ? MCU_EQ_POS_HOME_SWITCH : 0u;
    flags |= (s.stepping && s.dir < 0) ? MCU_EQ_POS_DIR_NEG : 0u;
    flags |= (uint8_t)(s.motion << MCU_EQ_POS_MOTION_SHIFT) & MCU_EQ_POS_MOTION;
    float hz = s.stepping ? s.v : 0.0f;
    mcu_eq_pos_t m = {s.pos, (uint16_t)(hz > 65535.0f ? 65535.0f : hz), flags, 0};
    uint8_t b[MCU_LEN_EQ_POS];
    mcu_pack_eq_pos(&m, b);
    send(MCU_ID_EQ_POS, b, MCU_LEN_EQ_POS);
}

static void send_info(void)
{
    mcu_eq_info_t m = {FW_GIT_HASH, MCU_EQ_INFO_BOARD_EQUIPMENT, PROTO_VERSION, FW_GIT_DIRTY, 0};
    uint8_t b[MCU_LEN_EQ_INFO];
    mcu_pack_eq_info(&m, b);
    send(MCU_ID_EQ_INFO, b, MCU_LEN_EQ_INFO);
}

static void send_ack(uint8_t param, uint8_t result, int32_t applied)
{
    mcu_eq_config_ack_t m = {param, result, applied};
    uint8_t b[MCU_LEN_EQ_CONFIG_ACK];
    mcu_pack_eq_config_ack(&m, b);
    send(MCU_ID_EQ_CONFIG_ACK, b, MCU_LEN_EQ_CONFIG_ACK);
}

/* ---------------------------------------------------------------- 운동 */
static float steps_per_rev(void)
{
    return (float)(FULL_STEPS * s.cfg.microstep);
}

/* ⚠️ 사람 검토 필수: 펄스를 바로 멈춘다 (가감속 없이) */
static void halt(void)
{
    equip_port_step_rate(0u);
    s.stepping = false;
    s.has_target = false;
    s.pending = false;
    s.v = 0.0f;
    s.motion = MOTION_STOP;
}

static void set_dir(int8_t dir)
{
    s.dir = dir;
    equip_port_dir_pin((dir > 0) != (s.cfg.dir_sign < 0));
}

/* ⚠️ 사람 검토 필수: 감속해 멈춘다 (지금 속도의 정지 거리만큼 더 간 자리를 목표로) */
static void begin_stop(void)
{
    if (!s.stepping) {
        return;
    }
    float d = s.v * s.v / (2.0f * (float)s.cfg.ramp_accel);
    s.target = s.pos + s.dir * ((int32_t)ceilf(d) + 1);
    s.has_target = true;
    s.vmax = 0.0f;
}

/* ⚠️ 사람 검토 필수: target 까지 사다리꼴 이동. 움직이는 중이면 먼저 감속해 선 뒤 시작한다 (방향은 멈췄을 때만 바꾼다) */
static void move_to(int32_t target, float vmax)
{
    if (s.stepping) {
        int8_t want = target > s.pos ? 1 : -1;
        float d = s.v * s.v / (2.0f * (float)s.cfg.ramp_accel);
        if (want == s.dir && (float)((target - s.pos) * s.dir) > d + 1.0f) {
            s.target = target; /* 같은 방향이고 설 수 있는 거리면 그대로 바꾼다 */
            s.has_target = true;
            s.vmax = vmax;
            return;
        }
        s.pending = true;
        s.pending_target = target;
        s.pending_v = vmax;
        begin_stop();
        return;
    }
    if (target == s.pos) {
        s.motion = MOTION_STOP;
        return;
    }
    set_dir(target > s.pos ? 1 : -1);
    s.target = target;
    s.has_target = true;
    s.vmax = vmax;
    s.v = fminf(V_START, vmax);
    s.motion = MOTION_ACCEL;
    s.stepping = true;
    equip_port_step_rate((uint32_t)s.v);
}

/* 목표 없이 일정 속도 (원점 찾기) */
static void seek(int8_t dir, float v)
{
    set_dir(dir);
    s.has_target = false;
    s.vmax = v;
    s.v = v;
    s.motion = MOTION_CONST;
    s.stepping = true;
    equip_port_step_rate((uint32_t)v);
}

/* ⚠️ 사람 검토 필수: 1 kHz 가감속. 정지 거리 안이면 감속, 아니면 vmax 까지 가속. 목표 도달은 인터럽트가 멈춘다 */
static void ramp_update(void)
{
    if (!s.stepping) {
        s.v = 0.0f;
        s.motion = MOTION_STOP;
        return;
    }
    if (!s.has_target) {
        return; /* 원점 찾기: 일정 속도 */
    }
    int32_t remaining = (s.target - s.pos) * s.dir;
    if (remaining <= 0) { /* 지나쳤다 (일어나면 안 된다) */
        halt();
        return;
    }
    float a = (float)s.cfg.ramp_accel;
    float d_stop = s.v * s.v / (2.0f * a);
    float floor_v = fminf(V_START, s.vmax > 0.0f ? s.vmax : V_START);
    if ((float)remaining <= d_stop + 1.0f || s.v > s.vmax + 0.5f) {
        s.v = fmaxf(floor_v, s.v - a * DT);
        s.motion = MOTION_DECEL;
    } else if (s.v < s.vmax) {
        s.v = fminf(s.vmax, s.v + a * DT);
        s.motion = s.v >= s.vmax ? MOTION_CONST : MOTION_ACCEL;
    } else {
        s.motion = MOTION_CONST;
    }
    equip_port_step_rate((uint32_t)s.v);
}

/* ---------------------------------------------------------------- 상태 */
/* ⚠️ 사람 검토 필수: 출력 끄기 (DISABLE·FAULT). 원점도 잃는다 */
static void driver_off(void)
{
    halt();
    equip_port_driver_enable(false);
    s.homed = false;
    s.parked = false;
    s.home_ref_valid = false;
    s.stop_requested = false;
    s.dwelling = false;
    s.mode = MCU_EQ_STATUS_MODE_NO_HOME;
    s.status_dirty = true;
}

/* ⚠️ 사람 검토 필수: 고장 래치 */
static void enter_fault(uint8_t code)
{
    driver_off();
    s.state = MCU_EQ_STATUS_STATE_FAULT;
    if (s.fault == MCU_EQ_STATUS_FAULT_NONE) {
        s.fault = code;
    }
}

static void start_homing(void)
{
    s.home_ref_valid = s.homed; /* 원점이 이어져 있었으면 원점 오차를 잴 수 있다 */
    s.homed = false;
    s.parked = false;
    s.home_hit = false;
    s.mode = MCU_EQ_STATUS_MODE_HOMING;
    s.home_started = s.tick;
    s.status_dirty = true;
    if (equip_port_home_pressed()) { /* 이미 눌려 있다: 그 자리를 스위치로 보고 물러난다 (오차는 모름) */
        s.home_error = HOME_ERROR_NONE;
        s.pos = -s.cfg.home_backoff;
        s.home_phase = HOME_BACKOFF;
        move_to(0, (float)s.cfg.home_speed);
    } else {
        s.home_phase = HOME_SEEK;
        seek(-1, (float)s.cfg.home_speed); /* 모터 쪽으로 */
    }
}

static void homing_update(void)
{
    if (s.tick - s.home_started > (uint32_t)s.cfg.home_timeout_ms) {
        enter_fault(MCU_EQ_STATUS_FAULT_HOMING_TIMEOUT);
        return;
    }
    if (s.home_phase == HOME_SEEK) {
        if (!s.home_hit) {
            return;
        }
        int32_t err = s.pos_at_switch + s.cfg.home_backoff; /* 기대 위치 = -HOME_BACKOFF */
        s.home_error = !s.home_ref_valid ? HOME_ERROR_NONE
                       : err > INT16_MAX ? INT16_MAX
                       : err < -INT16_MAX ? -INT16_MAX
                                          : (int16_t)err;
        s.pos = -s.cfg.home_backoff; /* 좌표를 다시 잡는다 (펄스는 인터럽트가 이미 멈췄다) */
        s.home_phase = HOME_BACKOFF;
        move_to(0, (float)s.cfg.home_speed);
        return;
    }
    if (!s.stepping && !s.pending) {
        s.homed = true;
        s.mode = MCU_EQ_STATUS_MODE_IDLE;
        s.status_dirty = true;
    }
}

static void start_run_leg(void)
{
    int32_t mid = (s.cfg.stroke_min + s.cfg.stroke_max) / 2;
    move_to(s.pos < mid ? s.cfg.stroke_max : s.cfg.stroke_min, s.run_v);
}

/* 왕복: 끝에 닿으면 DWELL_MS 머문 뒤 반대 끝으로 */
static void running_update(void)
{
    if (s.stepping || s.pending) {
        return;
    }
    if (!s.dwelling) {
        s.dwelling = true;
        s.dwell_until = s.tick + (uint32_t)s.cfg.dwell_ms;
        return;
    }
    if ((int32_t)(s.tick - s.dwell_until) >= 0) {
        s.dwelling = false;
        start_run_leg();
    }
}

static void mode_update(void)
{
    if (!s.stepping && s.pending) {
        s.pending = false;
        move_to(s.pending_target, s.pending_v);
    }
    if (s.stop_requested) {
        if (!s.stepping) {
            s.stop_requested = false;
            s.status_dirty = true;
        }
        return;
    }
    switch (s.mode) {
    case MCU_EQ_STATUS_MODE_HOMING:
        homing_update();
        break;
    case MCU_EQ_STATUS_MODE_RUNNING:
        running_update();
        break;
    case MCU_EQ_STATUS_MODE_PARKING:
        if (!s.stepping && !s.pending) {
            s.mode = MCU_EQ_STATUS_MODE_IDLE;
            s.parked = s.pos == s.cfg.park_pos;
            s.status_dirty = true;
        }
        break;
    default:
        break;
    }
}

/* ---------------------------------------------------------------- 명령 */
/* ⚠️ 사람 검토 필수: ENABLE·DISABLE·고장 해제 (드라이버 EN) */
static void handle_ctrl(uint8_t cmd)
{
    switch (cmd) {
    case MCU_EQ_CTRL_CMD_ENABLE:
        if (s.state == MCU_EQ_STATUS_STATE_DISABLED) {
            halt();
            s.state = MCU_EQ_STATUS_STATE_ENABLED;
            s.mode = MCU_EQ_STATUS_MODE_NO_HOME;
            equip_port_driver_enable(true);
            s.status_dirty = true;
        }
        break;
    case MCU_EQ_CTRL_CMD_DISABLE:
        if (s.state == MCU_EQ_STATUS_STATE_ENABLED) {
            driver_off();
            s.state = MCU_EQ_STATUS_STATE_DISABLED;
        }
        break;
    case MCU_EQ_CTRL_CMD_CLEAR_FAULT:
        if (s.state == MCU_EQ_STATUS_STATE_FAULT) {
            s.fault = MCU_EQ_STATUS_FAULT_NONE;
            s.state = MCU_EQ_STATUS_STATE_DISABLED;
            s.status_dirty = true;
        }
        break;
    case MCU_EQ_CTRL_CMD_REQUEST_INFO:
        send_info();
        break;
    default:
        break;
    }
}

/* ⚠️ 사람 검토 필수: HOME·RUN·STOP·PARK (받을 수 있는 모드만, equipment-protocol.md 5.2) */
static void handle_cmd(const mcu_eq_cmd_t *m)
{
    s.measuring = m->measure != 0u;
    if (s.state != MCU_EQ_STATUS_STATE_ENABLED) {
        return;
    }
    bool moving_mode = s.mode == MCU_EQ_STATUS_MODE_RUNNING || s.mode == MCU_EQ_STATUS_MODE_PARKING;
    bool idle = s.mode == MCU_EQ_STATUS_MODE_IDLE;
    switch (m->action) {
    case MCU_EQ_CMD_ACTION_HOME:
        if ((s.mode == MCU_EQ_STATUS_MODE_NO_HOME || idle) && !s.stepping) {
            s.stop_requested = false;
            start_homing();
        }
        break;
    case MCU_EQ_CMD_ACTION_RUN: {
        if (!s.homed || !(idle || moving_mode) || m->rps_centi == 0u ||
            m->rps_centi > (uint32_t)s.cfg.max_rps_centi) {
            break;
        }
        s.run_v = (float)m->rps_centi / 100.0f * steps_per_rev();
        s.stop_requested = false;
        s.parked = false;
        if (s.mode == MCU_EQ_STATUS_MODE_RUNNING) {
            if (s.stepping && s.has_target && s.vmax > 0.0f) {
                s.vmax = s.run_v; /* 속도만 바꾼다 (가감속으로 따라간다) */
            }
        } else {
            s.mode = MCU_EQ_STATUS_MODE_RUNNING;
            s.dwelling = false;
            s.pending = false;
            if (!s.stepping) {
                start_run_leg();
            }
            /* 주차 중이었으면 그 이동이 끝난 뒤 running_update 가 왕복을 시작한다 */
        }
        s.status_dirty = true;
        break;
    }
    case MCU_EQ_CMD_ACTION_STOP:
        if (s.mode == MCU_EQ_STATUS_MODE_HOMING || moving_mode) {
            s.pending = false;
            s.dwelling = false;
            s.mode = s.homed ? MCU_EQ_STATUS_MODE_IDLE : MCU_EQ_STATUS_MODE_NO_HOME;
            s.stop_requested = s.stepping;
            begin_stop();
            s.status_dirty = true;
        }
        break;
    case MCU_EQ_CMD_ACTION_PARK:
        if (s.homed && (idle || moving_mode)) {
            float v = fminf(steps_per_rev(), (float)s.cfg.max_rps_centi / 100.0f * steps_per_rev());
            s.mode = MCU_EQ_STATUS_MODE_PARKING;
            s.parked = false;
            s.dwelling = false;
            s.stop_requested = false;
            move_to(s.cfg.park_pos, v);
            s.status_dirty = true;
        }
        break;
    default:
        break;
    }
}

static bool config_busy(void)
{
    if (s.state != MCU_EQ_STATUS_STATE_ENABLED) {
        return false;
    }
    return s.stepping || (s.mode != MCU_EQ_STATUS_MODE_IDLE && s.mode != MCU_EQ_STATUS_MODE_NO_HOME);
}

static void handle_config(const mcu_eq_config_t *m)
{
    int32_t *field;
    int32_t lo, hi;
    const int32_t v = m->value;
    switch (m->param) {
    case MCU_EQ_CONFIG_PARAM_ACC_RATE_CODE: field = &s.cfg.acc_rate_code; lo = 0x0D; hi = 0x0F; break;
    case MCU_EQ_CONFIG_PARAM_ACC_DATA_FORMAT: field = &s.cfg.acc_data_format; lo = 0x0B; hi = 0x0B; break;
    case MCU_EQ_CONFIG_PARAM_ACC_WATERMARK: field = &s.cfg.acc_watermark; lo = 1; hi = 31; break;
    case MCU_EQ_CONFIG_PARAM_RAMP_ACCEL: field = &s.cfg.ramp_accel; lo = 100; hi = 200000; break;
    case MCU_EQ_CONFIG_PARAM_STROKE_MIN: field = &s.cfg.stroke_min; lo = 0; hi = s.cfg.stroke_max - 1; break;
    case MCU_EQ_CONFIG_PARAM_STROKE_MAX: field = &s.cfg.stroke_max; lo = s.cfg.stroke_min + 1; hi = 2000000; break;
    case MCU_EQ_CONFIG_PARAM_PARK_POS: field = &s.cfg.park_pos; lo = 0; hi = s.cfg.stroke_max; break;
    case MCU_EQ_CONFIG_PARAM_HOME_SPEED: field = &s.cfg.home_speed; lo = 50; hi = 20000; break;
    case MCU_EQ_CONFIG_PARAM_HOME_TIMEOUT_MS: field = &s.cfg.home_timeout_ms; lo = 1000; hi = 600000; break;
    case MCU_EQ_CONFIG_PARAM_HOME_BACKOFF: field = &s.cfg.home_backoff; lo = 0; hi = 100000; break;
    case MCU_EQ_CONFIG_PARAM_DWELL_MS: field = &s.cfg.dwell_ms; lo = 0; hi = 60000; break;
    case MCU_EQ_CONFIG_PARAM_MAX_RPS_CENTI: field = &s.cfg.max_rps_centi; lo = 1; hi = 2000; break;
    case MCU_EQ_CONFIG_PARAM_DIR_SIGN: field = &s.cfg.dir_sign; lo = -1; hi = 1; break;
    case MCU_EQ_CONFIG_PARAM_MICROSTEP: field = &s.cfg.microstep; lo = 1; hi = 16; break;
    default:
        send_ack(m->param, MCU_EQ_CONFIG_ACK_RESULT_UNKNOWN_PARAM, 0);
        return;
    }
    if (config_busy()) {
        send_ack(m->param, MCU_EQ_CONFIG_ACK_RESULT_BUSY, *field);
        return;
    }
    bool ok = v >= lo && v <= hi;
    if (m->param == MCU_EQ_CONFIG_PARAM_DIR_SIGN) {
        ok = v == 1 || v == -1;
    } else if (m->param == MCU_EQ_CONFIG_PARAM_MICROSTEP) {
        ok = v == 1 || v == 2 || v == 4 || v == 8 || v == 16;
    }
    if (!ok) {
        send_ack(m->param, MCU_EQ_CONFIG_ACK_RESULT_OUT_OF_RANGE, *field);
        return;
    }
    *field = v;
    if (m->param == MCU_EQ_CONFIG_PARAM_DIR_SIGN || m->param == MCU_EQ_CONFIG_PARAM_MICROSTEP ||
        m->param == MCU_EQ_CONFIG_PARAM_HOME_BACKOFF) {
        s.homed = false; /* 좌표 뜻이 바뀌면 원점을 다시 잡는다 */
        s.parked = false;
        if (s.mode == MCU_EQ_STATUS_MODE_IDLE) {
            s.mode = MCU_EQ_STATUS_MODE_NO_HOME;
        }
        s.status_dirty = true;
    }
    send_ack(m->param, MCU_EQ_CONFIG_ACK_RESULT_OK, v);
}

static void on_frame(uint16_t id, const uint8_t *data, uint8_t len, void *ctx)
{
    (void)ctx;
    s.crc_run = 0;
    switch (id) {
    case MCU_ID_EQ_CMD:
        if (len == MCU_LEN_EQ_CMD) {
            mcu_eq_cmd_t m;
            mcu_unpack_eq_cmd(data, &m);
            handle_cmd(&m);
        }
        break;
    case MCU_ID_EQ_CTRL:
        if (len == MCU_LEN_EQ_CTRL) {
            handle_ctrl(data[0]);
        }
        break;
    case MCU_ID_EQ_CONFIG:
        if (len == MCU_LEN_EQ_CONFIG) {
            mcu_eq_config_t m;
            mcu_unpack_eq_config(data, &m);
            handle_config(&m);
        }
        break;
    default:
        break;
    }
}

static void update_led(void)
{
    bool on;
    if (s.state == MCU_EQ_STATUS_STATE_FAULT) {
        on = (s.tick / 100u) % 2u == 0u; /* 5 Hz */
    } else if (s.state == MCU_EQ_STATUS_STATE_DISABLED) {
        on = (s.tick / 500u) % 2u == 0u; /* 1 Hz */
    } else if (!s.homed) {
        on = (s.tick / 250u) % 2u == 0u; /* 2 Hz: 켜졌지만 원점 없음 */
    } else {
        on = true;
    }
    equip_port_led(on);
}

/* ---------------------------------------------------------------- 밖에서 부르는 것 */
void equip_app_init(bool reset_by_iwdg)
{
    memset(&s, 0, sizeof(s));
    s.cfg = DEFAULTS;
    mcu_parser_init(&s.parser);
    s.state = MCU_EQ_STATUS_STATE_DISABLED;
    s.mode = MCU_EQ_STATUS_MODE_NO_HOME;
    s.home_error = HOME_ERROR_NONE;
    s.iwdg_reset = reset_by_iwdg;
    halt();
    equip_port_driver_enable(false);
    send_info();
    send_status();
}

void equip_app_rx(const uint8_t *bytes, size_t n)
{
    mcu_parser_feed(&s.parser, bytes, n, on_frame, NULL);
    uint32_t errors = s.parser.crc_errors - s.crc_seen;
    s.crc_seen = s.parser.crc_errors;
    s.crc_run += errors;
    /* ⚠️ 사람 검토 필수: 프레임 오류가 이어지면 (선 잡음·속도 불일치) 켜진 상태면 FAULT */
    if (s.state == MCU_EQ_STATUS_STATE_ENABLED && s.crc_run >= FRAME_ERROR_LIMIT) {
        enter_fault(MCU_EQ_STATUS_FAULT_SERIAL_FRAME_ERRORS);
    }
}

void equip_app_tick(void)
{
    s.tick++;
    /* ⚠️ 사람 검토 필수: 인터럽트가 멈춰 세운 고장을 래치한다 */
    if (s.switch_fault) {
        s.switch_fault = false;
        if (s.state == MCU_EQ_STATUS_STATE_ENABLED) {
            enter_fault(MCU_EQ_STATUS_FAULT_HOME_SWITCH_DURING_RUN);
        }
    }
    if (s.travel_fault) {
        s.travel_fault = false;
        if (s.state == MCU_EQ_STATUS_STATE_ENABLED) {
            enter_fault(MCU_EQ_STATUS_FAULT_TRAVEL_LIMIT);
        }
    }
    if (s.state == MCU_EQ_STATUS_STATE_ENABLED) {
        ramp_update();
        mode_update();
    }
    if (s.tick % REPORT_DIV == 0u) {
        send_pos();
        send_status();
    } else if (s.status_dirty) {
        send_status();
    }
    update_led();
}

/* ⚠️ 사람 검토 필수: 펄스 하나가 끝날 때마다 (TIM2 갱신 인터럽트). 위치를 세고, 목표·이동 한계에서 바로 멈춘다 */
void equip_app_step_isr(void)
{
    if (!s.stepping) {
        return;
    }
    s.pos += s.dir;
    if (s.has_target && s.pos == s.target) {
        equip_port_step_rate(0u);
        s.stepping = false;
    }
    if (s.homed && s.mode != MCU_EQ_STATUS_MODE_HOMING &&
        (s.pos > s.cfg.stroke_max + LIMIT_MARGIN || s.pos < -LIMIT_MARGIN)) {
        equip_port_step_rate(0u);
        s.stepping = false;
        s.travel_fault = true;
    }
}

/* ⚠️ 사람 검토 필수: 원점 스위치가 눌림 (EXTI0). 원점 찾기면 그 자리 기록, 운전·주차 중이면 바로 멈추고 고장 */
void equip_app_home_isr(void)
{
    if (s.state != MCU_EQ_STATUS_STATE_ENABLED) {
        return;
    }
    if (s.mode == MCU_EQ_STATUS_MODE_HOMING && s.home_phase == HOME_SEEK) {
        equip_port_step_rate(0u);
        s.stepping = false;
        s.pos_at_switch = s.pos;
        s.home_hit = true;
    } else if (s.mode == MCU_EQ_STATUS_MODE_RUNNING || s.mode == MCU_EQ_STATUS_MODE_PARKING) {
        equip_port_step_rate(0u);
        s.stepping = false;
        s.switch_fault = true;
    }
}

uint8_t equip_app_state(void)
{
    return s.state;
}

uint8_t equip_app_mode(void)
{
    return s.mode;
}

uint8_t equip_app_fault(void)
{
    return s.fault;
}

int32_t equip_app_position(void)
{
    return s.pos;
}

bool equip_app_homed(void)
{
    return s.homed;
}
