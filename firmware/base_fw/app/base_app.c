/* 차체 펌웨어 앱 (NUCLEO #2). 설명은 base_app.h.
 *
 * ⚠️ 사람 검토 필수 (CLAUDE.md 모터 제어·정지·통신 단절 정지, 11/16 AI 초안 허용).
 *    ⚠️ 표시한 함수는 줄 단위로 검토하고 README.md '첫 구동 시험' 을 마친 뒤 머지한다.
 *
 * 상태 기계 (software-architecture 4-4, CiA 402 를 줄인 것)
 *   DISABLED: STBY Low (출력 없음). 켜질 때·DISABLE.            ENABLE → ENABLED
 *   ENABLED : 속도 PI.                                          DISABLE → DISABLED, 보호 동작 → FAULT
 *   FAULT   : STBY Low, 고장 비트 래치.                          CLEAR_FAULT → DISABLED (과전류 알림이 남아 있으면 거부)
 * 명령 타임아웃은 상태를 바꾸지 않는다: 목표를 0 으로 바꿔 가속 제한으로 감속 정지, 명령이 다시 오면 따른다.
 */
#include "base_app.h"

#include <math.h>
#include <string.h>

#include "base_port.h"
#include "mcu_frame.h"
#include "mcu_messages.h"
#include "wheel_ctrl.h"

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

#define PROTO_VERSION 1u      /* messages.yaml version B1 */
#define CTRL_DIV 5u           /* 200 Hz 속도 루프 */
#define ODOM_DIV 10u          /* 100 Hz BASE_ODOM */
#define STATUS_DIV 100u       /* 10 Hz BASE_STATUS */
#define SPEED_WINDOW 4u       /* 속도 추정 창 4 × 5 ms = 20 ms (1 카운트 ≈ 0.24 rad/s) */
#define CTRL_DT ((float)CTRL_DIV / (float)BASE_TICK_HZ)
#define CTRL_MS (1000u * CTRL_DIV / BASE_TICK_HZ)
#define STALL_SPEED 0.5f      /* [rad/s] 이보다 느리면 '안 돈다' */
#define RUNAWAY_SPEED 2.0f    /* [rad/s] duty 와 반대 방향으로 이보다 빠르면 부호 이상 */
#define RUNAWAY_DUTY 0.1f
#define RUNAWAY_MS 200u
#define FRAME_ERROR_LIMIT 20u /* ENABLED 에서 정상 프레임 없이 CRC 오류가 이만큼 이어지면 FAULT */
#define MAX_GOAL 40.0f        /* [rad/s] 바퀴 목표 상한 (330 RPM 무부하 ≈ 34.6 rad/s) */
#define TWO_PI 6.2831853f

typedef struct {
    float kp, ki, accel_limit, cmd_timeout, max_duty, stall_duty, stall_time;
    float motor_sign[2], enc_sign[2];
    float alert_enable, ff_gain, ff_static, counts_per_rev;
} config_t;

/* 실물 첫 구동 전 출발값. 이전 AMR: 정지 마찰 duty ≈ 0.09, duty 상한 0.45 (base-driving 메모) */
static const config_t DEFAULTS = {
    .kp = 0.02f,
    .ki = 0.2f,
    .accel_limit = 20.0f,
    .cmd_timeout = 0.2f,
    .max_duty = 0.6f,
    .stall_duty = 0.3f,
    .stall_time = 0.5f,
    .motor_sign = {1.0f, 1.0f},
    .enc_sign = {1.0f, 1.0f},
    .alert_enable = 0.0f,
    .ff_gain = 0.03f,
    .ff_static = 0.08f,
    .counts_per_rev = 1320.0f,
};

static struct {
    config_t cfg;
    uint8_t state, faults;
    bool timeout_active, iwdg_reset, test_mode, status_dirty, cmd_seen;
    uint16_t timeouts, last_seq;
    uint32_t tick, last_cmd_tick;
    float goal[2];   /* 받은 목표 [rad/s] */
    float target[2]; /* 가속 제한을 둔 목표 */
    float test_duty[2];
    float duty[2];
    float speed[2];
    wheel_ctrl_t ctrl[2];
    uint16_t raw_prev[2];
    int32_t pos[2]; /* 부호를 맞춘 누적 카운트 (앞으로 = +) */
    int32_t hist[2][SPEED_WINDOW + 1];
    uint8_t hist_i, hist_n;
    uint32_t odom_us;
    uint16_t stall_ms[2], runaway_ms[2];
    uint32_t crc_seen, crc_run;
    volatile bool alert_flag;
    mcu_parser_t parser;
} s;

/* ---------------------------------------------------------------- 보내기 */
static void send(uint16_t id, const uint8_t *data, uint8_t len)
{
    uint8_t frame[MCU_MAX_FRAME];
    size_t n = mcu_frame_encode(id, data, len, frame);
    base_port_send(frame, n);
}

static void send_status(void)
{
    uint8_t flags = 0;
    flags |= s.timeout_active ? MCU_BASE_STATUS_CMD_TIMEOUT_ACTIVE : 0u;
    flags |= s.cfg.alert_enable > 0.5f ? MCU_BASE_STATUS_ALERT_ARMED : 0u;
    flags |= s.iwdg_reset ? MCU_BASE_STATUS_IWDG_RESET : 0u;
    flags |= s.test_mode ? MCU_BASE_STATUS_TEST_MODE : 0u;
    mcu_base_status_t m = {s.state, s.faults, flags, 0, s.timeouts, s.last_seq};
    uint8_t b[MCU_LEN_BASE_STATUS];
    mcu_pack_base_status(&m, b);
    send(MCU_ID_BASE_STATUS, b, MCU_LEN_BASE_STATUS);
    s.status_dirty = false;
}

static void send_info(void)
{
    mcu_base_info_t m = {FW_GIT_HASH, MCU_BASE_INFO_BOARD_BASE, PROTO_VERSION, FW_GIT_DIRTY, 0};
    uint8_t b[MCU_LEN_BASE_INFO];
    mcu_pack_base_info(&m, b);
    send(MCU_ID_BASE_INFO, b, MCU_LEN_BASE_INFO);
}

static void send_odom(void)
{
    mcu_base_odom_t m = {(uint16_t)s.pos[BASE_LEFT], (uint16_t)s.pos[BASE_RIGHT], s.odom_us};
    uint8_t b[MCU_LEN_BASE_ODOM];
    mcu_pack_base_odom(&m, b);
    send(MCU_ID_BASE_ODOM, b, MCU_LEN_BASE_ODOM);
}

static void send_ack(uint8_t param, uint8_t result, float applied)
{
    mcu_base_config_ack_t m = {param, result, applied};
    uint8_t b[MCU_LEN_BASE_CONFIG_ACK];
    mcu_pack_base_config_ack(&m, b);
    send(MCU_ID_BASE_CONFIG_ACK, b, MCU_LEN_BASE_CONFIG_ACK);
}

/* ---------------------------------------------------------------- 출력·상태 */
static float clampf(float x, float lo, float hi)
{
    return x < lo ? lo : (x > hi ? hi : x);
}

/* ⚠️ 사람 검토 필수: 출력을 끄는 유일한 길 (켜질 때·DISABLE·FAULT). STBY Low = 두 드라이버 자유 회전 */
static void outputs_off(void)
{
    base_port_set_standby(false);
    for (int w = 0; w < 2; w++) {
        base_port_set_output(w, 0.0f);
        s.duty[w] = s.goal[w] = s.target[w] = s.test_duty[w] = 0.0f;
        s.stall_ms[w] = s.runaway_ms[w] = 0;
        wheel_ctrl_reset(&s.ctrl[w]);
    }
    s.test_mode = false;
}

/* ⚠️ 사람 검토 필수: 보호 동작 → FAULT 래치 */
static void enter_fault(uint8_t bits)
{
    outputs_off();
    s.state = MCU_BASE_STATUS_STATE_FAULT;
    s.faults |= bits;
    s.status_dirty = true;
}

static uint8_t alert_bits(void)
{
    if (s.cfg.alert_enable < 0.5f) {
        return 0;
    }
    uint8_t bits = 0;
    bits |= base_port_alert(BASE_LEFT) ? MCU_BASE_STATUS_OVERCURRENT_L : 0u;
    bits |= base_port_alert(BASE_RIGHT) ? MCU_BASE_STATUS_OVERCURRENT_R : 0u;
    return bits;
}

/* ⚠️ 사람 검토 필수: ENABLE·DISABLE·고장 해제 */
static void handle_ctrl(uint8_t cmd)
{
    switch (cmd) {
    case MCU_BASE_CTRL_CMD_ENABLE:
        if (s.state == MCU_BASE_STATUS_STATE_DISABLED) {
            outputs_off(); /* 적분·목표를 비우고 0 에서 시작 (software-architecture 4-4) */
            s.cmd_seen = true;
            s.last_cmd_tick = s.tick; /* 켠 뒤 CMD_TIMEOUT 안에 BASE_CMD 가 와야 한다 */
            s.state = MCU_BASE_STATUS_STATE_ENABLED;
            base_port_set_standby(true);
            s.status_dirty = true;
        }
        break;
    case MCU_BASE_CTRL_CMD_DISABLE:
        if (s.state == MCU_BASE_STATUS_STATE_ENABLED) {
            outputs_off();
            s.state = MCU_BASE_STATUS_STATE_DISABLED;
            s.status_dirty = true;
        }
        break;
    case MCU_BASE_CTRL_CMD_CLEAR_FAULT:
        if (s.state == MCU_BASE_STATUS_STATE_FAULT) {
            if (alert_bits() == 0) { /* 과전류 알림이 남아 있으면 거부 */
                s.faults = 0;
                s.state = MCU_BASE_STATUS_STATE_DISABLED;
            }
            s.status_dirty = true;
        }
        break;
    case MCU_BASE_CTRL_CMD_REQUEST_INFO:
        send_info();
        break;
    default:
        break;
    }
}

static void handle_config(const mcu_base_config_t *m)
{
    float *field = NULL;
    float lo = 0.0f, hi = 0.0f;
    int kind = 0; /* 0 범위, 1 부호(±1), 2 켜고 끄기(0/1) */
    switch (m->param) {
    case MCU_BASE_CONFIG_PARAM_KP: field = &s.cfg.kp; hi = 1.0f; break;
    case MCU_BASE_CONFIG_PARAM_KI: field = &s.cfg.ki; hi = 10.0f; break;
    case MCU_BASE_CONFIG_PARAM_ACCEL_LIMIT: field = &s.cfg.accel_limit; lo = 0.1f; hi = 200.0f; break;
    case MCU_BASE_CONFIG_PARAM_CMD_TIMEOUT: field = &s.cfg.cmd_timeout; lo = 0.05f; hi = 1.0f; break;
    case MCU_BASE_CONFIG_PARAM_MAX_DUTY: field = &s.cfg.max_duty; lo = 0.05f; hi = 1.0f; break;
    case MCU_BASE_CONFIG_PARAM_STALL_DUTY: field = &s.cfg.stall_duty; hi = 1.0f; break;
    case MCU_BASE_CONFIG_PARAM_STALL_TIME: field = &s.cfg.stall_time; lo = 0.05f; hi = 5.0f; break;
    case MCU_BASE_CONFIG_PARAM_MOTOR_SIGN_L: field = &s.cfg.motor_sign[BASE_LEFT]; kind = 1; break;
    case MCU_BASE_CONFIG_PARAM_MOTOR_SIGN_R: field = &s.cfg.motor_sign[BASE_RIGHT]; kind = 1; break;
    case MCU_BASE_CONFIG_PARAM_ENC_SIGN_L: field = &s.cfg.enc_sign[BASE_LEFT]; kind = 1; break;
    case MCU_BASE_CONFIG_PARAM_ENC_SIGN_R: field = &s.cfg.enc_sign[BASE_RIGHT]; kind = 1; break;
    case MCU_BASE_CONFIG_PARAM_ALERT_ENABLE: field = &s.cfg.alert_enable; kind = 2; break;
    case MCU_BASE_CONFIG_PARAM_FF_GAIN: field = &s.cfg.ff_gain; hi = 1.0f; break;
    case MCU_BASE_CONFIG_PARAM_FF_STATIC: field = &s.cfg.ff_static; hi = 0.5f; break;
    case MCU_BASE_CONFIG_PARAM_COUNTS_PER_REV: field = &s.cfg.counts_per_rev; lo = 10.0f; hi = 100000.0f; break;
    default:
        send_ack(m->param, MCU_BASE_CONFIG_ACK_RESULT_UNKNOWN_PARAM, 0.0f);
        return;
    }
    if (s.state == MCU_BASE_STATUS_STATE_ENABLED) {
        send_ack(m->param, MCU_BASE_CONFIG_ACK_RESULT_BUSY, *field);
        return;
    }
    float v = m->value;
    bool ok = kind == 1 ? (v == 1.0f || v == -1.0f)
            : kind == 2 ? (v == 0.0f || v == 1.0f)
                        : (isfinite(v) && v >= lo && v <= hi);
    if (!ok) {
        send_ack(m->param, MCU_BASE_CONFIG_ACK_RESULT_OUT_OF_RANGE, *field);
        return;
    }
    *field = v;
    send_ack(m->param, MCU_BASE_CONFIG_ACK_RESULT_OK, v);
    s.status_dirty = true;
}

/* ⚠️ 사람 검토 필수: 명령 받기 (목표 바퀴 각속도, 시험 duty) */
static void on_frame(uint16_t id, const uint8_t *data, uint8_t len, void *ctx)
{
    (void)ctx;
    s.crc_run = 0;
    switch (id) {
    case MCU_ID_BASE_CMD: {
        if (len != MCU_LEN_BASE_CMD) {
            return;
        }
        mcu_base_cmd_t m;
        mcu_unpack_base_cmd(data, &m);
        s.last_seq = m.seq;
        s.last_cmd_tick = s.tick;
        s.cmd_seen = true;
        if (s.timeout_active) {
            s.timeout_active = false;
            s.status_dirty = true;
        }
        if (s.test_mode) {
            s.test_mode = false;
            s.status_dirty = true;
        }
        if (s.state == MCU_BASE_STATUS_STATE_ENABLED) {
            s.goal[BASE_LEFT] = clampf(m.left / 1000.0f, -MAX_GOAL, MAX_GOAL);
            s.goal[BASE_RIGHT] = clampf(m.right / 1000.0f, -MAX_GOAL, MAX_GOAL);
        }
        break;
    }
    case MCU_ID_BASE_TEST: {
        if (len != MCU_LEN_BASE_TEST || s.state != MCU_BASE_STATUS_STATE_ENABLED) {
            return;
        }
        mcu_base_test_t m;
        mcu_unpack_base_test(data, &m);
        s.test_duty[BASE_LEFT] = clampf(m.left / 1000.0f, -s.cfg.max_duty, s.cfg.max_duty);
        s.test_duty[BASE_RIGHT] = clampf(m.right / 1000.0f, -s.cfg.max_duty, s.cfg.max_duty);
        s.last_cmd_tick = s.tick; /* 시험 명령도 하트비트 */
        s.cmd_seen = true;
        s.timeout_active = false;
        if (!s.test_mode) {
            s.test_mode = true;
            s.status_dirty = true;
        }
        break;
    }
    case MCU_ID_BASE_CTRL:
        if (len == MCU_LEN_BASE_CTRL) {
            handle_ctrl(data[0]);
        }
        break;
    case MCU_ID_BASE_CONFIG:
        if (len == MCU_LEN_BASE_CONFIG) {
            mcu_base_config_t m;
            mcu_unpack_base_config(data, &m);
            handle_config(&m);
        }
        break;
    default:
        break;
    }
}

/* ---------------------------------------------------------------- 주기 작업 */
static void read_counters(void)
{
    uint16_t raw[2];
    s.odom_us = base_port_micros(); /* 카운터를 읽은 순간의 시각 (BASE_ODOM) */
    base_port_read_counters(raw);
    for (int w = 0; w < 2; w++) {
        int16_t d = (int16_t)(uint16_t)(raw[w] - s.raw_prev[w]);
        s.raw_prev[w] = raw[w];
        s.pos[w] += s.cfg.enc_sign[w] < 0.0f ? -d : d;
    }
}

/* ⚠️ 사람 검토 필수: 통신 단절 시 정지 (하드웨어 문서 6-2 ①). 상태는 그대로, 목표 0 → 감속 정지 */
static void check_cmd_timeout(void)
{
    if (!s.cmd_seen) {
        return;
    }
    uint32_t limit_ms = (uint32_t)(s.cfg.cmd_timeout * 1000.0f);
    if (s.tick - s.last_cmd_tick <= limit_ms) {
        return;
    }
    if (!s.timeout_active) {
        s.timeout_active = true;
        s.timeouts++;
        s.status_dirty = true;
    }
    s.goal[BASE_LEFT] = s.goal[BASE_RIGHT] = 0.0f;
    if (s.test_mode) {
        s.test_mode = false;
        s.test_duty[BASE_LEFT] = s.test_duty[BASE_RIGHT] = 0.0f;
        s.status_dirty = true;
    }
}

static void update_speed(void)
{
    const uint8_t size = SPEED_WINDOW + 1u;
    for (int w = 0; w < 2; w++) {
        s.hist[w][s.hist_i] = s.pos[w];
    }
    if (s.hist_n < size) {
        s.hist_n++;
    }
    uint8_t span = (uint8_t)(s.hist_n - 1u);
    uint8_t oldest = (uint8_t)((s.hist_i + size - span) % size);
    for (int w = 0; w < 2; w++) {
        s.speed[w] = span == 0 ? 0.0f
                               : (float)(s.pos[w] - s.hist[w][oldest]) * TWO_PI / s.cfg.counts_per_rev /
                                     ((float)span * CTRL_DT);
    }
    s.hist_i = (uint8_t)((s.hist_i + 1u) % size);
}

/* ⚠️ 사람 검토 필수: 스톨(출력하는데 안 돈다)·폭주(출력과 반대로 빨리 돈다 = 부호·엔코더 이상) */
static void check_motion_faults(void)
{
    uint8_t bits = 0;
    for (int w = 0; w < 2; w++) {
        float d = s.duty[w];
        float v = s.speed[w];
        bool stalled = s.cfg.stall_duty > 0.0f && fabsf(d) >= s.cfg.stall_duty && fabsf(v) < STALL_SPEED;
        s.stall_ms[w] = stalled ? (uint16_t)(s.stall_ms[w] + CTRL_MS) : 0u;
        if (s.stall_ms[w] >= (uint16_t)(s.cfg.stall_time * 1000.0f)) {
            bits |= w == BASE_LEFT ? MCU_BASE_STATUS_STALL_L : MCU_BASE_STATUS_STALL_R;
        }
        bool runaway = fabsf(d) > RUNAWAY_DUTY && d * v < 0.0f && fabsf(v) > RUNAWAY_SPEED;
        s.runaway_ms[w] = runaway ? (uint16_t)(s.runaway_ms[w] + CTRL_MS) : 0u;
        if (s.runaway_ms[w] >= RUNAWAY_MS) {
            bits |= w == BASE_LEFT ? MCU_BASE_STATUS_ENCODER_L : MCU_BASE_STATUS_ENCODER_R;
        }
    }
    if (bits) {
        enter_fault(bits);
    }
}

/* ⚠️ 사람 검토 필수: 모터 출력 (200 Hz 속도 루프 또는 시험 duty) */
static void control_step(void)
{
    update_speed();
    if (s.state != MCU_BASE_STATUS_STATE_ENABLED) {
        return; /* 출력은 outputs_off() 가 이미 껐다 */
    }
    const wheel_gains_t g = {s.cfg.kp, s.cfg.ki, s.cfg.ff_gain, s.cfg.ff_static, s.cfg.max_duty};
    for (int w = 0; w < 2; w++) {
        float duty;
        if (s.test_mode) {
            duty = s.test_duty[w];
        } else {
            s.target[w] = wheel_ramp(s.target[w], s.goal[w], s.cfg.accel_limit, CTRL_DT);
            duty = wheel_ctrl_step(&s.ctrl[w], &g, s.target[w], s.speed[w], CTRL_DT);
        }
        s.duty[w] = duty;
        base_port_set_output(w, duty * s.cfg.motor_sign[w]);
    }
    check_motion_faults();
}

static void update_led(void)
{
    bool on;
    if (s.state == MCU_BASE_STATUS_STATE_ENABLED) {
        on = true; /* 켜짐 */
    } else if (s.state == MCU_BASE_STATUS_STATE_FAULT) {
        on = (s.tick / 100u) % 2u == 0u; /* 5 Hz 깜빡임 */
    } else {
        on = (s.tick / 500u) % 2u == 0u; /* 1 Hz 깜빡임 */
    }
    base_port_led(on);
}

/* ---------------------------------------------------------------- 밖에서 부르는 것 */
void base_app_init(bool reset_by_iwdg)
{
    memset(&s, 0, sizeof(s));
    s.cfg = DEFAULTS;
    mcu_parser_init(&s.parser);
    s.state = MCU_BASE_STATUS_STATE_DISABLED;
    s.iwdg_reset = reset_by_iwdg;
    outputs_off();
    base_port_read_counters(s.raw_prev);
    send_info();
    send_status();
}

void base_app_rx(const uint8_t *bytes, size_t n)
{
    mcu_parser_feed(&s.parser, bytes, n, on_frame, NULL);
    uint32_t errors = s.parser.crc_errors - s.crc_seen;
    s.crc_seen = s.parser.crc_errors;
    s.crc_run += errors;
    /* ⚠️ 사람 검토 필수: 프레임 오류가 이어지면 (선 잡음·속도 불일치) 움직이는 중이면 FAULT */
    if (s.state == MCU_BASE_STATUS_STATE_ENABLED && s.crc_run >= FRAME_ERROR_LIMIT) {
        enter_fault(MCU_BASE_STATUS_FRAME_ERRORS);
    }
}

void base_app_tick(void)
{
    s.tick++;
    /* ⚠️ 사람 검토 필수: 과전류 알림 (인터럽트가 STBY 를 이미 내렸으면 여기서 FAULT 로 래치) */
    if (s.state != MCU_BASE_STATUS_STATE_FAULT) {
        uint8_t bits = alert_bits();
        if (s.alert_flag && bits == 0) {
            bits = MCU_BASE_STATUS_OVERCURRENT_L | MCU_BASE_STATUS_OVERCURRENT_R; /* 어느 쪽인지 놓침 */
        }
        if (bits) {
            enter_fault(bits);
        }
    }
    s.alert_flag = false;
    read_counters();
    check_cmd_timeout();
    if (s.tick % CTRL_DIV == 0u) {
        control_step();
    }
    if (s.tick % ODOM_DIV == 0u) {
        send_odom();
    }
    if (s.tick % STATUS_DIV == 0u || s.status_dirty) {
        send_status();
    }
    update_led();
}

/* ⚠️ 사람 검토 필수: INA226 알림 인터럽트 — 바로 두 드라이버를 끈다 (base-wiring.md 7-4) */
void base_app_alert_isr(void)
{
    if (s.cfg.alert_enable > 0.5f) {
        base_port_set_standby(false);
        s.alert_flag = true;
    }
}

uint8_t base_app_state(void)
{
    return s.state;
}

uint8_t base_app_faults(void)
{
    return s.faults;
}

float base_app_speed(int wheel)
{
    return s.speed[wheel];
}
