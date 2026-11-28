/* 생성 파일 - 고치지 말 것.
 * 원본 interfaces/mcu/messages.yaml, 다시 만들기 python3 interfaces/mcu/generate.py. */
#ifndef MCU_MESSAGES_H
#define MCU_MESSAGES_H

#include <stdint.h>
#include <string.h>

#define MCU_PROTO_VERSION "B1"

#define MCU_ID_BASE_CMD 0x200u
#define MCU_LEN_BASE_CMD 6u
#define MCU_ID_BASE_CTRL 0x201u
#define MCU_LEN_BASE_CTRL 1u
#define MCU_ID_BASE_TEST 0x202u
#define MCU_LEN_BASE_TEST 4u
#define MCU_ID_BASE_CONFIG 0x210u
#define MCU_LEN_BASE_CONFIG 6u
#define MCU_ID_BASE_CONFIG_ACK 0x290u
#define MCU_LEN_BASE_CONFIG_ACK 6u
#define MCU_ID_BASE_ODOM 0x281u
#define MCU_LEN_BASE_ODOM 8u
#define MCU_ID_BASE_STATUS 0x282u
#define MCU_LEN_BASE_STATUS 8u
#define MCU_ID_BASE_INFO 0x2F0u
#define MCU_LEN_BASE_INFO 8u
#define MCU_ID_EQ_CONFIG 0x310u
#define MCU_LEN_EQ_CONFIG 6u
#define MCU_ID_EQ_CONFIG_ACK 0x390u
#define MCU_LEN_EQ_CONFIG_ACK 6u
#define MCU_ID_EQ_BLOCK 0x381u
#define MCU_LEN_EQ_BLOCK 8u
#define MCU_ID_EQ_SAMPLE 0x382u
#define MCU_LEN_EQ_SAMPLE 8u
#define MCU_ID_EQ_CMD 0x300u
#define MCU_LEN_EQ_CMD 4u
#define MCU_ID_EQ_CTRL 0x301u
#define MCU_LEN_EQ_CTRL 1u
#define MCU_ID_EQ_STATUS 0x384u
#define MCU_LEN_EQ_STATUS 8u
#define MCU_ID_EQ_POS 0x385u
#define MCU_LEN_EQ_POS 8u
#define MCU_ID_EQ_INFO 0x3F0u
#define MCU_LEN_EQ_INFO 8u

#define MCU_BASE_CTRL_CMD_ENABLE 0x01u
#define MCU_BASE_CTRL_CMD_DISABLE 0x02u
#define MCU_BASE_CTRL_CMD_CLEAR_FAULT 0x03u
#define MCU_BASE_CTRL_CMD_REQUEST_INFO 0x04u
#define MCU_BASE_CONFIG_PARAM_KP 0x01u
#define MCU_BASE_CONFIG_PARAM_KI 0x02u
#define MCU_BASE_CONFIG_PARAM_ACCEL_LIMIT 0x03u
#define MCU_BASE_CONFIG_PARAM_CMD_TIMEOUT 0x04u
#define MCU_BASE_CONFIG_PARAM_MAX_DUTY 0x05u
#define MCU_BASE_CONFIG_PARAM_STALL_DUTY 0x06u
#define MCU_BASE_CONFIG_PARAM_STALL_TIME 0x07u
#define MCU_BASE_CONFIG_PARAM_MOTOR_SIGN_L 0x08u
#define MCU_BASE_CONFIG_PARAM_MOTOR_SIGN_R 0x09u
#define MCU_BASE_CONFIG_PARAM_ENC_SIGN_L 0x0Au
#define MCU_BASE_CONFIG_PARAM_ENC_SIGN_R 0x0Bu
#define MCU_BASE_CONFIG_PARAM_ALERT_ENABLE 0x0Cu
#define MCU_BASE_CONFIG_PARAM_FF_GAIN 0x0Du
#define MCU_BASE_CONFIG_PARAM_FF_STATIC 0x0Eu
#define MCU_BASE_CONFIG_PARAM_COUNTS_PER_REV 0x0Fu
#define MCU_BASE_CONFIG_ACK_RESULT_OK 0x00u
#define MCU_BASE_CONFIG_ACK_RESULT_UNKNOWN_PARAM 0x01u
#define MCU_BASE_CONFIG_ACK_RESULT_OUT_OF_RANGE 0x02u
#define MCU_BASE_CONFIG_ACK_RESULT_BUSY 0x03u
#define MCU_BASE_STATUS_STATE_DISABLED 0x00u
#define MCU_BASE_STATUS_STATE_ENABLED 0x01u
#define MCU_BASE_STATUS_STATE_FAULT 0x02u
#define MCU_BASE_STATUS_STALL_L 0x01u
#define MCU_BASE_STATUS_STALL_R 0x02u
#define MCU_BASE_STATUS_ENCODER_L 0x04u
#define MCU_BASE_STATUS_ENCODER_R 0x08u
#define MCU_BASE_STATUS_OVERCURRENT_L 0x10u
#define MCU_BASE_STATUS_OVERCURRENT_R 0x20u
#define MCU_BASE_STATUS_FRAME_ERRORS 0x40u
#define MCU_BASE_STATUS_FAULT_RESERVED 0x80u
#define MCU_BASE_STATUS_CMD_TIMEOUT_ACTIVE 0x01u
#define MCU_BASE_STATUS_ALERT_ARMED 0x02u
#define MCU_BASE_STATUS_IWDG_RESET 0x04u
#define MCU_BASE_STATUS_TEST_MODE 0x08u
#define MCU_BASE_INFO_BOARD_EQUIPMENT 0x01u
#define MCU_BASE_INFO_BOARD_BASE 0x02u
#define MCU_EQ_CONFIG_PARAM_ACC_RATE_CODE 0x01u
#define MCU_EQ_CONFIG_PARAM_ACC_DATA_FORMAT 0x02u
#define MCU_EQ_CONFIG_PARAM_ACC_WATERMARK 0x03u
#define MCU_EQ_CONFIG_PARAM_RAMP_ACCEL 0x10u
#define MCU_EQ_CONFIG_PARAM_STROKE_MIN 0x11u
#define MCU_EQ_CONFIG_PARAM_STROKE_MAX 0x12u
#define MCU_EQ_CONFIG_PARAM_PARK_POS 0x13u
#define MCU_EQ_CONFIG_PARAM_HOME_SPEED 0x14u
#define MCU_EQ_CONFIG_PARAM_HOME_TIMEOUT_MS 0x15u
#define MCU_EQ_CONFIG_PARAM_HOME_BACKOFF 0x16u
#define MCU_EQ_CONFIG_PARAM_DWELL_MS 0x17u
#define MCU_EQ_CONFIG_PARAM_MAX_RPS_CENTI 0x18u
#define MCU_EQ_CONFIG_PARAM_DIR_SIGN 0x19u
#define MCU_EQ_CONFIG_PARAM_MICROSTEP 0x1Au
#define MCU_EQ_CONFIG_ACK_RESULT_OK 0x00u
#define MCU_EQ_CONFIG_ACK_RESULT_UNKNOWN_PARAM 0x01u
#define MCU_EQ_CONFIG_ACK_RESULT_OUT_OF_RANGE 0x02u
#define MCU_EQ_CONFIG_ACK_RESULT_BUSY 0x03u
#define MCU_EQ_BLOCK_SENSOR 0x01u
#define MCU_EQ_BLOCK_MOTION 0x06u
#define MCU_EQ_BLOCK_MOTION_SHIFT 0x01u
#define MCU_EQ_BLOCK_DIR_NEG 0x08u
#define MCU_EQ_BLOCK_GAP 0x10u
#define MCU_EQ_BLOCK_TS_LATE 0x20u
#define MCU_EQ_BLOCK_MIXED 0x40u
#define MCU_EQ_BLOCK_BLOCK_RESERVED 0x80u
#define MCU_EQ_SAMPLE_IDX 0x1Fu
#define MCU_EQ_SAMPLE_IDX_SHIFT 0x00u
#define MCU_EQ_SAMPLE_SAMPLE_RESERVED 0x60u
#define MCU_EQ_SAMPLE_SAMPLE_RESERVED_SHIFT 0x05u
#define MCU_EQ_SAMPLE_SAMPLE_SENSOR 0x80u
#define MCU_EQ_CMD_ACTION_HOME 0x01u
#define MCU_EQ_CMD_ACTION_RUN 0x02u
#define MCU_EQ_CMD_ACTION_STOP 0x03u
#define MCU_EQ_CMD_ACTION_PARK 0x04u
#define MCU_EQ_CTRL_CMD_ENABLE 0x01u
#define MCU_EQ_CTRL_CMD_DISABLE 0x02u
#define MCU_EQ_CTRL_CMD_CLEAR_FAULT 0x03u
#define MCU_EQ_CTRL_CMD_REQUEST_INFO 0x04u
#define MCU_EQ_STATUS_STATE_DISABLED 0x00u
#define MCU_EQ_STATUS_STATE_ENABLED 0x01u
#define MCU_EQ_STATUS_STATE_FAULT 0x02u
#define MCU_EQ_STATUS_MODE_NO_HOME 0x00u
#define MCU_EQ_STATUS_MODE_HOMING 0x01u
#define MCU_EQ_STATUS_MODE_IDLE 0x02u
#define MCU_EQ_STATUS_MODE_RUNNING 0x03u
#define MCU_EQ_STATUS_MODE_PARKING 0x04u
#define MCU_EQ_STATUS_FAULT_NONE 0x00u
#define MCU_EQ_STATUS_FAULT_HOMING_TIMEOUT 0x01u
#define MCU_EQ_STATUS_FAULT_HOME_SWITCH_DURING_RUN 0x02u
#define MCU_EQ_STATUS_FAULT_TRAVEL_LIMIT 0x03u
#define MCU_EQ_STATUS_FAULT_SERIAL_FRAME_ERRORS 0x04u
#define MCU_EQ_STATUS_HOMED 0x01u
#define MCU_EQ_STATUS_PARKED 0x02u
#define MCU_EQ_STATUS_SENSOR_A_OK 0x04u
#define MCU_EQ_STATUS_SENSOR_B_OK 0x08u
#define MCU_EQ_STATUS_MEASURING 0x10u
#define MCU_EQ_STATUS_IWDG_RESET 0x20u
#define MCU_EQ_POS_HOME_SWITCH 0x01u
#define MCU_EQ_POS_DIR_NEG 0x02u
#define MCU_EQ_POS_MOTION 0x0Cu
#define MCU_EQ_POS_MOTION_SHIFT 0x02u
#define MCU_EQ_INFO_BOARD_EQUIPMENT 0x01u
#define MCU_EQ_INFO_BOARD_BASE 0x02u

static inline void mcu_put_u16(uint8_t *p, uint16_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
}
static inline void mcu_put_u32(uint8_t *p, uint32_t v)
{
    p[0] = (uint8_t)v;
    p[1] = (uint8_t)(v >> 8);
    p[2] = (uint8_t)(v >> 16);
    p[3] = (uint8_t)(v >> 24);
}
static inline uint16_t mcu_get_u16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static inline uint32_t mcu_get_u32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static inline void mcu_put_f32(uint8_t *p, float v)
{
    uint32_t u;
    memcpy(&u, &v, 4);
    mcu_put_u32(p, u);
}
static inline float mcu_get_f32(const uint8_t *p)
{
    uint32_t u = mcu_get_u32(p);
    float v;
    memcpy(&v, &u, 4);
    return v;
}

/* BASE_CMD (agreed) */
typedef struct {
    int16_t left;
    int16_t right;
    uint16_t seq;
} mcu_base_cmd_t;

static inline void mcu_pack_base_cmd(const mcu_base_cmd_t *m, uint8_t *p)
{
    mcu_put_u16(p + 0, (uint16_t)m->left);
    mcu_put_u16(p + 2, (uint16_t)m->right);
    mcu_put_u16(p + 4, m->seq);
}
static inline void mcu_unpack_base_cmd(const uint8_t *p, mcu_base_cmd_t *m)
{
    m->left = (int16_t)mcu_get_u16(p + 0);
    m->right = (int16_t)mcu_get_u16(p + 2);
    m->seq = mcu_get_u16(p + 4);
}

/* BASE_CTRL (draft) */
typedef struct {
    uint8_t cmd;
} mcu_base_ctrl_t;

static inline void mcu_pack_base_ctrl(const mcu_base_ctrl_t *m, uint8_t *p)
{
    p[0] = m->cmd;
}
static inline void mcu_unpack_base_ctrl(const uint8_t *p, mcu_base_ctrl_t *m)
{
    m->cmd = p[0];
}

/* BASE_TEST (draft) */
typedef struct {
    int16_t left;
    int16_t right;
} mcu_base_test_t;

static inline void mcu_pack_base_test(const mcu_base_test_t *m, uint8_t *p)
{
    mcu_put_u16(p + 0, (uint16_t)m->left);
    mcu_put_u16(p + 2, (uint16_t)m->right);
}
static inline void mcu_unpack_base_test(const uint8_t *p, mcu_base_test_t *m)
{
    m->left = (int16_t)mcu_get_u16(p + 0);
    m->right = (int16_t)mcu_get_u16(p + 2);
}

/* BASE_CONFIG (draft) */
typedef struct {
    uint8_t param;
    uint8_t reserved;
    float value;
} mcu_base_config_t;

static inline void mcu_pack_base_config(const mcu_base_config_t *m, uint8_t *p)
{
    p[0] = m->param;
    p[1] = m->reserved;
    mcu_put_f32(p + 2, m->value);
}
static inline void mcu_unpack_base_config(const uint8_t *p, mcu_base_config_t *m)
{
    m->param = p[0];
    m->reserved = p[1];
    m->value = mcu_get_f32(p + 2);
}

/* BASE_CONFIG_ACK (draft) */
typedef struct {
    uint8_t param;
    uint8_t result;
    float applied;
} mcu_base_config_ack_t;

static inline void mcu_pack_base_config_ack(const mcu_base_config_ack_t *m, uint8_t *p)
{
    p[0] = m->param;
    p[1] = m->result;
    mcu_put_f32(p + 2, m->applied);
}
static inline void mcu_unpack_base_config_ack(const uint8_t *p, mcu_base_config_ack_t *m)
{
    m->param = p[0];
    m->result = p[1];
    m->applied = mcu_get_f32(p + 2);
}

/* BASE_ODOM (agreed) */
typedef struct {
    uint16_t left;
    uint16_t right;
    uint32_t t_us;
} mcu_base_odom_t;

static inline void mcu_pack_base_odom(const mcu_base_odom_t *m, uint8_t *p)
{
    mcu_put_u16(p + 0, m->left);
    mcu_put_u16(p + 2, m->right);
    mcu_put_u32(p + 4, m->t_us);
}
static inline void mcu_unpack_base_odom(const uint8_t *p, mcu_base_odom_t *m)
{
    m->left = mcu_get_u16(p + 0);
    m->right = mcu_get_u16(p + 2);
    m->t_us = mcu_get_u32(p + 4);
}

/* BASE_STATUS (draft) */
typedef struct {
    uint8_t state;
    uint8_t faults;
    uint8_t flags;
    uint8_t reserved;
    uint16_t cmd_timeouts;
    uint16_t last_seq;
} mcu_base_status_t;

static inline void mcu_pack_base_status(const mcu_base_status_t *m, uint8_t *p)
{
    p[0] = m->state;
    p[1] = m->faults;
    p[2] = m->flags;
    p[3] = m->reserved;
    mcu_put_u16(p + 4, m->cmd_timeouts);
    mcu_put_u16(p + 6, m->last_seq);
}
static inline void mcu_unpack_base_status(const uint8_t *p, mcu_base_status_t *m)
{
    m->state = p[0];
    m->faults = p[1];
    m->flags = p[2];
    m->reserved = p[3];
    m->cmd_timeouts = mcu_get_u16(p + 4);
    m->last_seq = mcu_get_u16(p + 6);
}

/* BASE_INFO (draft) */
typedef struct {
    uint32_t git;
    uint8_t board;
    uint8_t proto;
    uint8_t dirty;
    uint8_t reserved;
} mcu_base_info_t;

static inline void mcu_pack_base_info(const mcu_base_info_t *m, uint8_t *p)
{
    mcu_put_u32(p + 0, m->git);
    p[4] = m->board;
    p[5] = m->proto;
    p[6] = m->dirty;
    p[7] = m->reserved;
}
static inline void mcu_unpack_base_info(const uint8_t *p, mcu_base_info_t *m)
{
    m->git = mcu_get_u32(p + 0);
    m->board = p[4];
    m->proto = p[5];
    m->dirty = p[6];
    m->reserved = p[7];
}

/* EQ_CONFIG (agreed) */
typedef struct {
    uint8_t param;
    uint8_t reserved;
    int32_t value;
} mcu_eq_config_t;

static inline void mcu_pack_eq_config(const mcu_eq_config_t *m, uint8_t *p)
{
    p[0] = m->param;
    p[1] = m->reserved;
    mcu_put_u32(p + 2, (uint32_t)m->value);
}
static inline void mcu_unpack_eq_config(const uint8_t *p, mcu_eq_config_t *m)
{
    m->param = p[0];
    m->reserved = p[1];
    m->value = (int32_t)mcu_get_u32(p + 2);
}

/* EQ_CONFIG_ACK (agreed) */
typedef struct {
    uint8_t param;
    uint8_t result;
    int32_t applied;
} mcu_eq_config_ack_t;

static inline void mcu_pack_eq_config_ack(const mcu_eq_config_ack_t *m, uint8_t *p)
{
    p[0] = m->param;
    p[1] = m->result;
    mcu_put_u32(p + 2, (uint32_t)m->applied);
}
static inline void mcu_unpack_eq_config_ack(const uint8_t *p, mcu_eq_config_ack_t *m)
{
    m->param = p[0];
    m->result = p[1];
    m->applied = (int32_t)mcu_get_u32(p + 2);
}

/* EQ_BLOCK (agreed) */
typedef struct {
    uint8_t seq;
    uint8_t flags;
    uint32_t t_last_us;
    uint16_t steps;
} mcu_eq_block_t;

static inline void mcu_pack_eq_block(const mcu_eq_block_t *m, uint8_t *p)
{
    p[0] = m->seq;
    p[1] = m->flags;
    mcu_put_u32(p + 2, m->t_last_us);
    mcu_put_u16(p + 6, m->steps);
}
static inline void mcu_unpack_eq_block(const uint8_t *p, mcu_eq_block_t *m)
{
    m->seq = p[0];
    m->flags = p[1];
    m->t_last_us = mcu_get_u32(p + 2);
    m->steps = mcu_get_u16(p + 6);
}

/* EQ_SAMPLE (agreed) */
typedef struct {
    uint8_t seq;
    uint8_t sensor_idx;
    int16_t x;
    int16_t y;
    int16_t z;
} mcu_eq_sample_t;

static inline void mcu_pack_eq_sample(const mcu_eq_sample_t *m, uint8_t *p)
{
    p[0] = m->seq;
    p[1] = m->sensor_idx;
    mcu_put_u16(p + 2, (uint16_t)m->x);
    mcu_put_u16(p + 4, (uint16_t)m->y);
    mcu_put_u16(p + 6, (uint16_t)m->z);
}
static inline void mcu_unpack_eq_sample(const uint8_t *p, mcu_eq_sample_t *m)
{
    m->seq = p[0];
    m->sensor_idx = p[1];
    m->x = (int16_t)mcu_get_u16(p + 2);
    m->y = (int16_t)mcu_get_u16(p + 4);
    m->z = (int16_t)mcu_get_u16(p + 6);
}

/* EQ_CMD (draft) */
typedef struct {
    uint8_t action;
    uint16_t rps_centi;
    uint8_t measure;
} mcu_eq_cmd_t;

static inline void mcu_pack_eq_cmd(const mcu_eq_cmd_t *m, uint8_t *p)
{
    p[0] = m->action;
    mcu_put_u16(p + 1, m->rps_centi);
    p[3] = m->measure;
}
static inline void mcu_unpack_eq_cmd(const uint8_t *p, mcu_eq_cmd_t *m)
{
    m->action = p[0];
    m->rps_centi = mcu_get_u16(p + 1);
    m->measure = p[3];
}

/* EQ_CTRL (draft) */
typedef struct {
    uint8_t cmd;
} mcu_eq_ctrl_t;

static inline void mcu_pack_eq_ctrl(const mcu_eq_ctrl_t *m, uint8_t *p)
{
    p[0] = m->cmd;
}
static inline void mcu_unpack_eq_ctrl(const uint8_t *p, mcu_eq_ctrl_t *m)
{
    m->cmd = p[0];
}

/* EQ_STATUS (draft) */
typedef struct {
    uint8_t state;
    uint8_t mode;
    uint8_t fault;
    uint8_t flags;
    int16_t home_error;
    uint8_t overruns_a;
    uint8_t overruns_b;
} mcu_eq_status_t;

static inline void mcu_pack_eq_status(const mcu_eq_status_t *m, uint8_t *p)
{
    p[0] = m->state;
    p[1] = m->mode;
    p[2] = m->fault;
    p[3] = m->flags;
    mcu_put_u16(p + 4, (uint16_t)m->home_error);
    p[6] = m->overruns_a;
    p[7] = m->overruns_b;
}
static inline void mcu_unpack_eq_status(const uint8_t *p, mcu_eq_status_t *m)
{
    m->state = p[0];
    m->mode = p[1];
    m->fault = p[2];
    m->flags = p[3];
    m->home_error = (int16_t)mcu_get_u16(p + 4);
    m->overruns_a = p[6];
    m->overruns_b = p[7];
}

/* EQ_POS (draft) */
typedef struct {
    int32_t position;
    uint16_t step_hz;
    uint8_t pos_flags;
    uint8_t reserved;
} mcu_eq_pos_t;

static inline void mcu_pack_eq_pos(const mcu_eq_pos_t *m, uint8_t *p)
{
    mcu_put_u32(p + 0, (uint32_t)m->position);
    mcu_put_u16(p + 4, m->step_hz);
    p[6] = m->pos_flags;
    p[7] = m->reserved;
}
static inline void mcu_unpack_eq_pos(const uint8_t *p, mcu_eq_pos_t *m)
{
    m->position = (int32_t)mcu_get_u32(p + 0);
    m->step_hz = mcu_get_u16(p + 4);
    m->pos_flags = p[6];
    m->reserved = p[7];
}

/* EQ_INFO (draft) */
typedef struct {
    uint32_t git;
    uint8_t board;
    uint8_t proto;
    uint8_t dirty;
    uint8_t reserved;
} mcu_eq_info_t;

static inline void mcu_pack_eq_info(const mcu_eq_info_t *m, uint8_t *p)
{
    mcu_put_u32(p + 0, m->git);
    p[4] = m->board;
    p[5] = m->proto;
    p[6] = m->dirty;
    p[7] = m->reserved;
}
static inline void mcu_unpack_eq_info(const uint8_t *p, mcu_eq_info_t *m)
{
    m->git = mcu_get_u32(p + 0);
    m->board = p[4];
    m->proto = p[5];
    m->dirty = p[6];
    m->reserved = p[7];
}

#endif /* MCU_MESSAGES_H */
