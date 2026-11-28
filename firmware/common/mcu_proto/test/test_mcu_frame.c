/* mcu_frame·mcu_messages 호스트 테스트. scripts/check.d/firmware.sh 가 gcc 로 돌린다.
 * 벡터는 interfaces/mcu/messages.yaml 의 test_vectors (Python 테스트와 같은 것). */
#include <stdio.h>
#include <string.h>

#include "../mcu_frame.h"
#include "../mcu_messages.h"
#include "mcu_test_vectors.h"

static int failures = 0;
#define CHECK(cond)                                                       \
    do {                                                                  \
        if (!(cond)) {                                                    \
            printf("실패 %s:%d: %s\n", __FILE__, __LINE__, #cond);        \
            failures++;                                                   \
        }                                                                 \
    } while (0)

typedef struct {
    int count;
    uint16_t id;
    uint8_t len;
    uint8_t data[8];
} capture_t;

static void on_frame(uint16_t id, const uint8_t *data, uint8_t len, void *ctx)
{
    capture_t *c = (capture_t *)ctx;
    c->count++;
    c->id = id;
    c->len = len;
    memcpy(c->data, data, len);
}

static void test_crc_check_value(void)
{
    CHECK(mcu_crc16((const uint8_t *)"123456789", 9, 0xFFFFu) == 0x29B1u);
}

static void test_vectors(void)
{
    for (size_t i = 0; i < MCU_TEST_VECTOR_COUNT; i++) {
        const mcu_test_vector_t *v = &MCU_TEST_VECTORS[i];
        uint8_t frame[MCU_MAX_FRAME];
        size_t n = mcu_frame_encode(v->id, v->data, v->len, frame);
        CHECK(n == v->frame_len && memcmp(frame, v->frame, n) == 0);

        mcu_parser_t p;
        capture_t c = {0};
        mcu_parser_init(&p);
        mcu_parser_feed(&p, v->frame, v->frame_len, on_frame, &c);
        CHECK(c.count == 1 && c.id == v->id && c.len == v->len);
        CHECK(memcmp(c.data, v->data, v->len) == 0);
        if (failures) {
            printf("  벡터 %s\n", v->name);
        }
    }
}

static void test_pack_unpack(void)
{
    uint8_t buf[8];
    mcu_base_cmd_t cmd = {5000, -1200, 0x1234};
    mcu_pack_base_cmd(&cmd, buf);
    CHECK(memcmp(buf, MCU_TEST_VECTORS[0].data, MCU_LEN_BASE_CMD) == 0);

    mcu_base_config_t cfg;
    mcu_unpack_base_config(MCU_TEST_VECTORS[3].data, &cfg);
    CHECK(cfg.param == MCU_BASE_CONFIG_PARAM_CMD_TIMEOUT && cfg.value > 0.199f && cfg.value < 0.201f);

    mcu_base_odom_t odom;
    mcu_unpack_base_odom(MCU_TEST_VECTORS[5].data, &odom);
    CHECK(odom.left == 0xFFF0u && odom.right == 0x0010u && odom.t_us == 123456789u);

    mcu_eq_sample_t s;
    mcu_unpack_eq_sample(MCU_TEST_VECTORS[9].data, &s);
    CHECK(s.x == -5 && s.y == 12 && s.z == 256 && (s.sensor_idx & MCU_EQ_SAMPLE_IDX) == 3);
}

static void test_resync_byte_by_byte(void)
{
    const mcu_test_vector_t *odom = &MCU_TEST_VECTORS[5];
    uint8_t stream[64];
    size_t n = 0;
    const uint8_t garbage[] = {0x00, 0xAA, 0x13};
    memcpy(&stream[n], garbage, sizeof(garbage));
    n += sizeof(garbage);
    memcpy(&stream[n], odom->frame, odom->frame_len); /* CRC 틀린 프레임 */
    stream[n + 6] ^= 0xFFu;
    n += odom->frame_len;
    memcpy(&stream[n], odom->frame, odom->frame_len); /* 정상 프레임 */
    n += odom->frame_len;

    mcu_parser_t p;
    capture_t c = {0};
    mcu_parser_init(&p);
    for (size_t i = 0; i < n; i++) {
        mcu_parser_feed(&p, &stream[i], 1, on_frame, &c);
    }
    CHECK(c.count == 1 && c.id == MCU_ID_BASE_ODOM);
    CHECK(p.crc_errors >= 1);
}

static void test_impossible_length_and_encode_limit(void)
{
    const mcu_test_vector_t *ctrl = &MCU_TEST_VECTORS[1];
    uint8_t stream[32] = {0xAA, 0x00, 0x02, 0x09};
    memcpy(&stream[4], ctrl->frame, ctrl->frame_len);
    mcu_parser_t p;
    capture_t c = {0};
    mcu_parser_init(&p);
    mcu_parser_feed(&p, stream, 4u + ctrl->frame_len, on_frame, &c);
    CHECK(c.count == 1 && c.id == MCU_ID_BASE_CTRL);

    uint8_t out[MCU_MAX_FRAME + 4];
    uint8_t nine[9] = {0};
    CHECK(mcu_frame_encode(0x200u, nine, 9, out) == 0);
}

int main(void)
{
    test_crc_check_value();
    test_vectors();
    test_pack_unpack();
    test_resync_byte_by_byte();
    test_impossible_length_and_encode_limit();
    if (failures) {
        printf("mcu_proto: %d 실패\n", failures);
        return 1;
    }
    printf("mcu_proto: 통과 (벡터 %zu개)\n", (size_t)MCU_TEST_VECTOR_COUNT);
    return 0;
}
