/* base_app 호스트 테스트: 가짜 모터·엔코더·UART 를 붙여 1 ms 씩 돌린다.
 * scripts/check.d/firmware.sh 가 gcc 로 돌린다. 실물 시험을 대신하지 않는다 (README '첫 구동 시험'). */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "../app/base_app.h"
#include "../app/base_port.h"
#include "mcu_frame.h"
#include "mcu_messages.h"

static int failures = 0;
#define CHECK(cond)                                                                \
    do {                                                                           \
        if (!(cond)) {                                                             \
            printf("실패 %s:%d: %s\n", __FILE__, __LINE__, #cond);                 \
            failures++;                                                            \
        }                                                                          \
    } while (0)

/* ---------------------------------------------------------------- 가짜 하드웨어 */
#define CPR 1320.0f
static struct {
    uint32_t ms;
    bool standby;
    float out[2];       /* base_port_set_output 값 */
    float omega[2];     /* 실제 바퀴 각속도 [rad/s], 앞으로 + */
    double counts[2];   /* 엔코더 누적 (선 부호 적용) */
    float enc_wire[2];  /* 엔코더 선 부호 (-1 = 반대로 꽂음) */
    bool locked[2];     /* 바퀴를 손으로 잡음 */
    bool alert[2];
    bool led;
    mcu_parser_t rx;    /* MCU 가 보낸 프레임 */
    int count[0x400];   /* ID 별 받은 수 */
    mcu_base_status_t status;
    mcu_base_config_ack_t ack;
} hw;

uint32_t base_port_micros(void) { return hw.ms * 1000u; }
void base_port_read_counters(uint16_t raw[2])
{
    for (int w = 0; w < 2; w++) {
        raw[w] = (uint16_t)(int32_t)llround(hw.counts[w]);
    }
}
void base_port_set_output(int wheel, float duty) { hw.out[wheel] = duty; }
void base_port_set_standby(bool on) { hw.standby = on; }
bool base_port_alert(int wheel) { return hw.alert[wheel]; }
void base_port_led(bool on) { hw.led = on; }

static void on_mcu_frame(uint16_t id, const uint8_t *data, uint8_t len, void *ctx)
{
    (void)ctx;
    (void)len;
    hw.count[id & 0x3FFu]++;
    if (id == MCU_ID_BASE_STATUS) {
        mcu_unpack_base_status(data, &hw.status);
    } else if (id == MCU_ID_BASE_CONFIG_ACK) {
        mcu_unpack_base_config_ack(data, &hw.ack);
    }
}
void base_port_send(const uint8_t *data, size_t n) { mcu_parser_feed(&hw.rx, data, n, on_mcu_frame, NULL); }

/* 1 ms 진행: 모터 1차 응답 (duty 1 → 30 rad/s, 시정수 50 ms), 꺼지면 자유 회전으로 천천히 선다 */
static void physics(void)
{
    const float dt = 0.001f;
    for (int w = 0; w < 2; w++) {
        if (hw.locked[w]) {
            hw.omega[w] = 0.0f;
        } else if (hw.standby) {
            hw.omega[w] += (30.0f * hw.out[w] - hw.omega[w]) * dt / 0.05f;
        } else {
            hw.omega[w] += -hw.omega[w] * dt / 0.3f;
        }
        hw.counts[w] += hw.omega[w] * dt * CPR / 6.2831853 * hw.enc_wire[w];
    }
}

static void run_ms(uint32_t ms)
{
    for (uint32_t i = 0; i < ms; i++) {
        hw.ms++;
        physics();
        base_app_tick();
    }
}

static void send(uint16_t id, const uint8_t *data, uint8_t len)
{
    uint8_t frame[MCU_MAX_FRAME];
    size_t n = mcu_frame_encode(id, data, len, frame);
    base_app_rx(frame, n);
}
static void ctrl(uint8_t cmd) { send(MCU_ID_BASE_CTRL, &cmd, 1); }
static void config(uint8_t param, float value)
{
    mcu_base_config_t m = {param, 0, value};
    uint8_t b[MCU_LEN_BASE_CONFIG];
    mcu_pack_base_config(&m, b);
    send(MCU_ID_BASE_CONFIG, b, sizeof(b));
}
static uint16_t seq;
static void cmd(float left, float right)
{
    mcu_base_cmd_t m = {(int16_t)lroundf(left * 1000), (int16_t)lroundf(right * 1000), ++seq};
    uint8_t b[MCU_LEN_BASE_CMD];
    mcu_pack_base_cmd(&m, b);
    send(MCU_ID_BASE_CMD, b, sizeof(b));
}
/* 50 Hz 로 명령을 보내며 ms 만큼 진행 */
static void drive(float left, float right, uint32_t ms)
{
    for (uint32_t t = 0; t < ms; t += 20) {
        cmd(left, right);
        run_ms(20);
    }
}

static void boot(void)
{
    memset(&hw, 0, sizeof(hw));
    hw.enc_wire[0] = hw.enc_wire[1] = 1.0f;
    mcu_parser_init(&hw.rx);
    seq = 0;
    base_app_init(false);
}

/* ---------------------------------------------------------------- 시험 */
static void test_boot_reports_and_stays_off(void)
{
    boot();
    CHECK(hw.count[MCU_ID_BASE_INFO & 0x3FFu] == 1);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_DISABLED);
    run_ms(1000);
    CHECK(!hw.standby);
    CHECK(hw.count[MCU_ID_BASE_ODOM & 0x3FFu] == 100);
    CHECK(hw.count[MCU_ID_BASE_STATUS & 0x3FFu] >= 10);
}

static void test_drive_follows_target_then_times_out(void)
{
    boot();
    ctrl(MCU_BASE_CTRL_CMD_ENABLE);
    run_ms(1);
    CHECK(hw.standby && hw.status.state == MCU_BASE_STATUS_STATE_ENABLED);
    drive(5.0f, 5.0f, 1500);
    CHECK(fabsf(base_app_speed(BASE_LEFT) - 5.0f) < 0.5f);
    CHECK(fabsf(hw.omega[BASE_RIGHT] - 5.0f) < 0.5f);
    CHECK(hw.status.last_seq == seq);
    /* 명령이 끊기면: 0.2 s 뒤 표시·횟수, 감속 정지, 상태는 그대로 */
    run_ms(250);
    CHECK(hw.status.flags & MCU_BASE_STATUS_CMD_TIMEOUT_ACTIVE);
    CHECK(hw.status.cmd_timeouts == 1);
    run_ms(1000);
    CHECK(fabsf(hw.omega[BASE_LEFT]) < 0.3f && fabsf(hw.omega[BASE_RIGHT]) < 0.3f);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_ENABLED && hw.standby);
    /* 명령이 다시 오면 따른다 */
    drive(-3.0f, 3.0f, 1000);
    CHECK(!(hw.status.flags & MCU_BASE_STATUS_CMD_TIMEOUT_ACTIVE));
    CHECK(hw.omega[BASE_LEFT] < -2.5f && hw.omega[BASE_RIGHT] > 2.5f);
}

static void test_config_rules(void)
{
    boot();
    ctrl(MCU_BASE_CTRL_CMD_ENABLE);
    config(MCU_BASE_CONFIG_PARAM_KP, 0.03f);
    CHECK(hw.ack.result == MCU_BASE_CONFIG_ACK_RESULT_BUSY);
    ctrl(MCU_BASE_CTRL_CMD_DISABLE);
    CHECK(!hw.standby);
    config(MCU_BASE_CONFIG_PARAM_KP, 0.03f);
    CHECK(hw.ack.result == MCU_BASE_CONFIG_ACK_RESULT_OK && hw.ack.applied > 0.0299f);
    config(MCU_BASE_CONFIG_PARAM_MOTOR_SIGN_L, 0.5f);
    CHECK(hw.ack.result == MCU_BASE_CONFIG_ACK_RESULT_OUT_OF_RANGE && hw.ack.applied == 1.0f);
    config(0x7F, 1.0f);
    CHECK(hw.ack.result == MCU_BASE_CONFIG_ACK_RESULT_UNKNOWN_PARAM);
    config(MCU_BASE_CONFIG_PARAM_CMD_TIMEOUT, NAN);
    CHECK(hw.ack.result == MCU_BASE_CONFIG_ACK_RESULT_OUT_OF_RANGE);
}

static void test_stall_latches_fault_and_clears(void)
{
    boot();
    ctrl(MCU_BASE_CTRL_CMD_ENABLE);
    hw.locked[BASE_LEFT] = true;
    drive(5.0f, 5.0f, 2500);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_FAULT);
    CHECK(hw.status.faults & MCU_BASE_STATUS_STALL_L);
    CHECK(!hw.standby && hw.out[BASE_LEFT] == 0.0f && hw.out[BASE_RIGHT] == 0.0f);
    ctrl(MCU_BASE_CTRL_CMD_ENABLE); /* FAULT 에서 ENABLE 은 무시 */
    run_ms(1);
    CHECK(!hw.standby);
    ctrl(MCU_BASE_CTRL_CMD_CLEAR_FAULT);
    run_ms(1);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_DISABLED && hw.status.faults == 0);
}

static void test_reversed_encoder_trips_runaway(void)
{
    boot();
    hw.enc_wire[BASE_RIGHT] = -1.0f; /* 엔코더 부호가 틀림 → 루프가 거꾸로 키운다 */
    ctrl(MCU_BASE_CTRL_CMD_ENABLE);
    drive(5.0f, 5.0f, 1500);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_FAULT);
    CHECK(hw.status.faults & MCU_BASE_STATUS_ENCODER_R);
    CHECK(!hw.standby);
}

static void test_overcurrent_alert(void)
{
    boot();
    config(MCU_BASE_CONFIG_PARAM_ALERT_ENABLE, 1.0f);
    ctrl(MCU_BASE_CTRL_CMD_ENABLE);
    drive(3.0f, 3.0f, 300);
    hw.alert[BASE_LEFT] = true;
    base_app_alert_isr();
    CHECK(!hw.standby); /* 인터럽트에서 바로 끈다 */
    run_ms(2);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_FAULT);
    CHECK(hw.status.faults & MCU_BASE_STATUS_OVERCURRENT_L);
    ctrl(MCU_BASE_CTRL_CMD_CLEAR_FAULT); /* 알림이 남아 있으면 거부 */
    run_ms(1);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_FAULT);
    hw.alert[BASE_LEFT] = false;
    ctrl(MCU_BASE_CTRL_CMD_CLEAR_FAULT);
    run_ms(1);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_DISABLED);
}

static void test_open_loop_test_duty(void)
{
    boot();
    ctrl(MCU_BASE_CTRL_CMD_ENABLE);
    config(MCU_BASE_CONFIG_PARAM_MOTOR_SIGN_R, -1.0f); /* ENABLED 라 BUSY */
    CHECK(hw.ack.result == MCU_BASE_CONFIG_ACK_RESULT_BUSY);
    mcu_base_test_t t = {200, -150};
    uint8_t b[MCU_LEN_BASE_TEST];
    mcu_pack_base_test(&t, b);
    for (int i = 0; i < 10; i++) {
        send(MCU_ID_BASE_TEST, b, sizeof(b));
        run_ms(20);
    }
    CHECK(fabsf(hw.out[BASE_LEFT] - 0.2f) < 1e-4f && fabsf(hw.out[BASE_RIGHT] + 0.15f) < 1e-4f);
    CHECK(hw.status.flags & MCU_BASE_STATUS_TEST_MODE);
    run_ms(300); /* 시험 명령이 끊기면 duty 0 */
    CHECK(!(hw.status.flags & MCU_BASE_STATUS_TEST_MODE));
    CHECK(hw.out[BASE_LEFT] == 0.0f);
}

static void test_frame_errors_fault_only_when_enabled(void)
{
    boot();
    uint8_t bad[MCU_MAX_FRAME];
    uint8_t one = MCU_BASE_CTRL_CMD_REQUEST_INFO;
    size_t n = mcu_frame_encode(MCU_ID_BASE_CTRL, &one, 1, bad);
    bad[n - 1] ^= 0xFFu;
    for (int i = 0; i < 30; i++) {
        base_app_rx(bad, n);
    }
    run_ms(1);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_DISABLED);
    ctrl(MCU_BASE_CTRL_CMD_ENABLE);
    for (int i = 0; i < 30; i++) {
        base_app_rx(bad, n);
    }
    run_ms(1);
    CHECK(hw.status.state == MCU_BASE_STATUS_STATE_FAULT);
    CHECK(hw.status.faults & MCU_BASE_STATUS_FRAME_ERRORS);
}

static void test_encoder_sign_config_flips_odom(void)
{
    boot();
    config(MCU_BASE_CONFIG_PARAM_ENC_SIGN_L, -1.0f);
    hw.omega[BASE_LEFT] = 0.0f;
    hw.counts[BASE_LEFT] = 0;
    for (int i = 0; i < 100; i++) { /* 손으로 뒤로 돌림 (출력 없음) */
        hw.counts[BASE_LEFT] -= 5;
        run_ms(1);
    }
    CHECK(base_app_speed(BASE_LEFT) > 0.0f); /* 부호를 뒤집어 앞으로 = + */
}

int main(void)
{
    test_boot_reports_and_stays_off();
    test_drive_follows_target_then_times_out();
    test_config_rules();
    test_stall_latches_fault_and_clears();
    test_reversed_encoder_trips_runaway();
    test_overcurrent_alert();
    test_open_loop_test_duty();
    test_frame_errors_fault_only_when_enabled();
    test_encoder_sign_config_flips_odom();
    if (failures) {
        printf("base_fw: %d 실패\n", failures);
        return 1;
    }
    printf("base_fw: 통과\n");
    return 0;
}
