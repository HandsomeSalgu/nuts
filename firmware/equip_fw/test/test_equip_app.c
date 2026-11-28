/* equip_app 호스트 테스트: 가짜 이송축(스텝 → 블록 위치, 원점 스위치)을 붙여 1 ms 씩 돌린다.
 * scripts/check.d/firmware.sh 가 gcc 로 돌린다. 실물 시험을 대신하지 않는다 (README '첫 구동 시험'). */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "../app/equip_app.h"
#include "../app/equip_port.h"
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

/* ---------------------------------------------------------------- 가짜 이송축 */
static struct {
    uint32_t ms;
    bool driver_on;
    bool dir_high;
    uint32_t rate;
    double acc;
    int32_t x;             /* 실제 블록 위치 [스텝], 스위치는 x <= 0 에서 눌림 */
    bool switch_broken;    /* 스위치 선이 빠짐 (늘 안 눌림) */
    bool pressed;
    uint32_t steps_while_off;
    int32_t x_min, x_max;  /* 지나간 범위 */
    int dir_changes;
    int last_dir;
    uint32_t stopped_ms;   /* 운전 중 멈춰 있던 시간 (머묾) */
    mcu_parser_t rx;
    mcu_eq_status_t status;
    mcu_eq_pos_t pos;
    mcu_eq_config_ack_t ack;
    int info_count;
} hw;

uint32_t equip_port_micros(void) { return hw.ms * 1000u; }
void equip_port_driver_enable(bool on) { hw.driver_on = on; }
void equip_port_dir_pin(bool high) { hw.dir_high = high; }
void equip_port_step_rate(uint32_t hz) { hw.rate = hz; }
bool equip_port_home_pressed(void) { return hw.pressed; }
void equip_port_led(bool on) { (void)on; }

static void on_mcu_frame(uint16_t id, const uint8_t *data, uint8_t len, void *ctx)
{
    (void)ctx;
    (void)len;
    if (id == MCU_ID_EQ_STATUS) {
        mcu_unpack_eq_status(data, &hw.status);
    } else if (id == MCU_ID_EQ_POS) {
        mcu_unpack_eq_pos(data, &hw.pos);
    } else if (id == MCU_ID_EQ_CONFIG_ACK) {
        mcu_unpack_eq_config_ack(data, &hw.ack);
    } else if (id == MCU_ID_EQ_INFO) {
        hw.info_count++;
    }
}
void equip_port_send(const uint8_t *data, size_t n) { mcu_parser_feed(&hw.rx, data, n, on_mcu_frame, NULL); }

static void update_switch(void)
{
    bool now = !hw.switch_broken && hw.x <= 0;
    if (now && !hw.pressed) {
        hw.pressed = true;
        equip_app_home_isr();
    } else {
        hw.pressed = now;
    }
}

static void run_ms(uint32_t ms)
{
    for (uint32_t i = 0; i < ms; i++) {
        hw.ms++;
        hw.acc += hw.rate / 1000.0;
        while (hw.acc >= 1.0 && hw.rate > 0) {
            hw.acc -= 1.0;
            int d = hw.dir_high ? 1 : -1;
            if (!hw.driver_on) {
                hw.steps_while_off++;
            } else {
                hw.x += d;
            }
            if (hw.last_dir != 0 && d != hw.last_dir) {
                hw.dir_changes++;
            }
            hw.last_dir = d;
            if (hw.x < hw.x_min) hw.x_min = hw.x;
            if (hw.x > hw.x_max) hw.x_max = hw.x;
            equip_app_step_isr();
            update_switch();
        }
        if (hw.rate == 0) {
            hw.acc = 0.0;
            hw.stopped_ms++;
        }
        equip_app_tick();
    }
}

static void send(uint16_t id, const uint8_t *data, uint8_t len)
{
    uint8_t frame[MCU_MAX_FRAME];
    size_t n = mcu_frame_encode(id, data, len, frame);
    equip_app_rx(frame, n);
}
static void ctrl(uint8_t c) { send(MCU_ID_EQ_CTRL, &c, 1); }
static void cmd(uint8_t action, uint16_t rps_centi)
{
    mcu_eq_cmd_t m = {action, rps_centi, 1};
    uint8_t b[MCU_LEN_EQ_CMD];
    mcu_pack_eq_cmd(&m, b);
    send(MCU_ID_EQ_CMD, b, sizeof(b));
}
static void config(uint8_t param, int32_t value)
{
    mcu_eq_config_t m = {param, 0, value};
    uint8_t b[MCU_LEN_EQ_CONFIG];
    mcu_pack_eq_config(&m, b);
    send(MCU_ID_EQ_CONFIG, b, sizeof(b));
}
static bool run_until_mode(uint8_t mode, uint32_t limit_ms)
{
    for (uint32_t t = 0; t < limit_ms; t++) {
        run_ms(1);
        if (equip_app_mode() == mode && hw.rate == 0) {
            return true;
        }
    }
    return false;
}

static void boot(int32_t x0)
{
    memset(&hw, 0, sizeof(hw));
    hw.x = x0;
    hw.x_min = hw.x_max = x0;
    mcu_parser_init(&hw.rx);
    equip_app_init(false);
    update_switch();
}

static void home_ok(void)
{
    ctrl(MCU_EQ_CTRL_CMD_ENABLE);
    cmd(MCU_EQ_CMD_ACTION_HOME, 0);
    CHECK(run_until_mode(MCU_EQ_STATUS_MODE_IDLE, 15000));
    run_ms(1);
}

/* ---------------------------------------------------------------- 시험 */
static void test_boot_and_enable(void)
{
    boot(3000);
    CHECK(hw.info_count == 1 && hw.status.state == MCU_EQ_STATUS_STATE_DISABLED);
    CHECK(!hw.driver_on);
    cmd(MCU_EQ_CMD_ACTION_HOME, 0); /* DISABLED 에서는 무시 */
    run_ms(200);
    CHECK(hw.rate == 0 && hw.x == 3000);
    ctrl(MCU_EQ_CTRL_CMD_ENABLE);
    run_ms(1);
    CHECK(hw.driver_on && hw.status.state == MCU_EQ_STATUS_STATE_ENABLED);
    CHECK(hw.status.mode == MCU_EQ_STATUS_MODE_NO_HOME);
    cmd(MCU_EQ_CMD_ACTION_RUN, 200); /* 원점 없이 RUN 은 무시 */
    run_ms(200);
    CHECK(hw.rate == 0 && equip_app_mode() == MCU_EQ_STATUS_MODE_NO_HOME);
}

static void test_homing_then_reciprocate_with_dwell(void)
{
    boot(3000);
    home_ok();
    CHECK(equip_app_homed() && equip_app_position() == 0);
    CHECK(hw.x == 400); /* 스위치(x = 0)에서 HOME_BACKOFF 400 물러남 */
    CHECK(hw.status.home_error == INT16_MIN); /* 켜진 뒤 처음 */
    CHECK(hw.status.flags & MCU_EQ_STATUS_HOMED);

    hw.dir_changes = 0;
    hw.x_min = hw.x_max = hw.x;
    hw.stopped_ms = 0;
    cmd(MCU_EQ_CMD_ACTION_RUN, 200); /* 2.0 회전/s = 6400 스텝/s */
    bool saw_const = false;
    for (int i = 0; i < 120; i++) { /* 12 s */
        run_ms(100);
        if (((hw.pos.pos_flags & MCU_EQ_POS_MOTION) >> MCU_EQ_POS_MOTION_SHIFT) == 2 &&
            abs((int)hw.pos.step_hz - 6400) <= 2) {
            saw_const = true;
        }
    }
    CHECK(equip_app_mode() == MCU_EQ_STATUS_MODE_RUNNING);
    CHECK(saw_const);
    CHECK(hw.dir_changes >= 4);                       /* 여러 번 오갔다 */
    CHECK(hw.x_max == 400 + 9600);                    /* STROKE_MAX 에서 정확히 돌아선다 */
    CHECK(hw.x_min == 400 + 800 || hw.x_min == 400);  /* 첫 다리는 원점에서 출발 */
    CHECK(hw.stopped_ms >= 4 * 500);                  /* 끝마다 DWELL_MS 500 */
    CHECK(hw.steps_while_off == 0);

    /* 속도 변경 → 1.0 회전/s */
    cmd(MCU_EQ_CMD_ACTION_RUN, 100);
    bool saw_slow = false;
    for (int i = 0; i < 80; i++) {
        run_ms(100);
        if (abs((int)hw.pos.step_hz - 3200) <= 2) {
            saw_slow = true;
        }
    }
    CHECK(saw_slow);

    /* STOP: 감속해 서고 IDLE */
    cmd(MCU_EQ_CMD_ACTION_STOP, 0);
    CHECK(run_until_mode(MCU_EQ_STATUS_MODE_IDLE, 3000));
    int32_t x_stop = hw.x;
    run_ms(1000);
    CHECK(hw.x == x_stop && hw.rate == 0);

    /* PARK: 가운데로 가서 IDLE + parked */
    cmd(MCU_EQ_CMD_ACTION_PARK, 0);
    CHECK(run_until_mode(MCU_EQ_STATUS_MODE_IDLE, 10000));
    run_ms(1);
    CHECK(equip_app_position() == 5200 && (hw.status.flags & MCU_EQ_STATUS_PARKED));
}

static void test_home_error_reports_lost_steps(void)
{
    boot(3000);
    home_ok();
    cmd(MCU_EQ_CMD_ACTION_HOME, 0); /* 이어진 원점 → 오차 0 */
    CHECK(run_until_mode(MCU_EQ_STATUS_MODE_IDLE, 15000));
    run_ms(1);
    CHECK(hw.status.home_error == 0);
    hw.x += 7; /* 블록이 7 스텝 밀림 (탈조 흉내) */
    cmd(MCU_EQ_CMD_ACTION_HOME, 0);
    CHECK(run_until_mode(MCU_EQ_STATUS_MODE_IDLE, 15000));
    run_ms(1);
    CHECK(hw.status.home_error == -7);
}

static void test_switch_during_run_faults(void)
{
    boot(3000);
    home_ok();
    cmd(MCU_EQ_CMD_ACTION_RUN, 200);
    run_ms(1500);
    equip_app_home_isr(); /* 운전 중 스위치 (셈이 틀어졌거나 무엇이 눌렀다) */
    CHECK(hw.rate == 0);
    run_ms(2);
    CHECK(hw.status.state == MCU_EQ_STATUS_STATE_FAULT);
    CHECK(hw.status.fault == MCU_EQ_STATUS_FAULT_HOME_SWITCH_DURING_RUN);
    CHECK(!hw.driver_on && !equip_app_homed());
    ctrl(MCU_EQ_CTRL_CMD_ENABLE); /* FAULT 에서 ENABLE 무시 */
    run_ms(1);
    CHECK(!hw.driver_on);
    ctrl(MCU_EQ_CTRL_CMD_CLEAR_FAULT);
    run_ms(1);
    CHECK(hw.status.state == MCU_EQ_STATUS_STATE_DISABLED && hw.status.fault == 0);
}

static void test_homing_timeout(void)
{
    boot(3000);
    hw.switch_broken = true;
    config(MCU_EQ_CONFIG_PARAM_HOME_TIMEOUT_MS, 2000);
    CHECK(hw.ack.result == MCU_EQ_CONFIG_ACK_RESULT_OK);
    ctrl(MCU_EQ_CTRL_CMD_ENABLE);
    cmd(MCU_EQ_CMD_ACTION_HOME, 0);
    run_ms(2100);
    CHECK(hw.status.state == MCU_EQ_STATUS_STATE_FAULT);
    CHECK(hw.status.fault == MCU_EQ_STATUS_FAULT_HOMING_TIMEOUT);
    CHECK(hw.rate == 0 && !hw.driver_on);
}

static void test_config_rules(void)
{
    boot(3000);
    home_ok();
    config(MCU_EQ_CONFIG_PARAM_DWELL_MS, 200);
    CHECK(hw.ack.result == MCU_EQ_CONFIG_ACK_RESULT_OK && hw.ack.applied == 200);
    cmd(MCU_EQ_CMD_ACTION_RUN, 200);
    run_ms(100);
    config(MCU_EQ_CONFIG_PARAM_DWELL_MS, 100);
    CHECK(hw.ack.result == MCU_EQ_CONFIG_ACK_RESULT_BUSY && hw.ack.applied == 200);
    cmd(MCU_EQ_CMD_ACTION_STOP, 0);
    CHECK(run_until_mode(MCU_EQ_STATUS_MODE_IDLE, 3000));
    config(MCU_EQ_CONFIG_PARAM_STROKE_MIN, 9600); /* STROKE_MAX 보다 작아야 한다 */
    CHECK(hw.ack.result == MCU_EQ_CONFIG_ACK_RESULT_OUT_OF_RANGE);
    config(MCU_EQ_CONFIG_PARAM_DIR_SIGN, 0);
    CHECK(hw.ack.result == MCU_EQ_CONFIG_ACK_RESULT_OUT_OF_RANGE);
    config(0x7E, 1);
    CHECK(hw.ack.result == MCU_EQ_CONFIG_ACK_RESULT_UNKNOWN_PARAM);
    config(MCU_EQ_CONFIG_PARAM_DIR_SIGN, -1); /* 좌표 뜻이 바뀌면 원점을 잃는다 */
    CHECK(hw.ack.result == MCU_EQ_CONFIG_ACK_RESULT_OK && !equip_app_homed());
    cmd(MCU_EQ_CMD_ACTION_RUN, 200 + 400); /* MAX_RPS 5.0 넘음 → 무시 (원점도 없다) */
    run_ms(100);
    CHECK(hw.rate == 0);
}

static void test_disable_while_running_loses_home(void)
{
    boot(3000);
    home_ok();
    cmd(MCU_EQ_CMD_ACTION_RUN, 200);
    run_ms(1000);
    ctrl(MCU_EQ_CTRL_CMD_DISABLE);
    CHECK(hw.rate == 0 && !hw.driver_on);
    run_ms(2);
    CHECK(hw.status.state == MCU_EQ_STATUS_STATE_DISABLED && !(hw.status.flags & MCU_EQ_STATUS_HOMED));
    ctrl(MCU_EQ_CTRL_CMD_ENABLE);
    run_ms(2);
    CHECK(hw.status.mode == MCU_EQ_STATUS_MODE_NO_HOME);
    CHECK(hw.steps_while_off == 0);
}

static void test_frame_errors_fault_when_enabled(void)
{
    boot(3000);
    ctrl(MCU_EQ_CTRL_CMD_ENABLE);
    uint8_t bad[MCU_MAX_FRAME];
    uint8_t one = MCU_EQ_CTRL_CMD_REQUEST_INFO;
    size_t n = mcu_frame_encode(MCU_ID_EQ_CTRL, &one, 1, bad);
    bad[n - 1] ^= 0xFFu;
    for (int i = 0; i < 25; i++) {
        equip_app_rx(bad, n);
    }
    run_ms(1);
    CHECK(hw.status.state == MCU_EQ_STATUS_STATE_FAULT);
    CHECK(hw.status.fault == MCU_EQ_STATUS_FAULT_SERIAL_FRAME_ERRORS);
}

int main(void)
{
    test_boot_and_enable();
    test_homing_then_reciprocate_with_dwell();
    test_home_error_reports_lost_steps();
    test_switch_during_run_faults();
    test_homing_timeout();
    test_config_rules();
    test_disable_while_running_loses_home();
    test_frame_errors_fault_when_enabled();
    if (failures) {
        printf("equip_fw: %d 실패\n", failures);
        return 1;
    }
    printf("equip_fw: 통과\n");
    return 0;
}
