/* MCU 시리얼 프레임. 설명은 mcu_frame.h. */
#include "mcu_frame.h"

#include <string.h>

uint16_t mcu_crc16(const uint8_t *data, size_t len, uint16_t crc)
{
    /* CRC-16/CCITT-FALSE: poly 0x1021, init 0xFFFF(호출한 쪽), 반사 없음, xorout 0. "123456789" → 0x29B1 */
    for (size_t i = 0; i < len; i++) {
        crc ^= (uint16_t)(data[i] << 8);
        for (int b = 0; b < 8; b++) {
            crc = (crc & 0x8000u) ? (uint16_t)((crc << 1) ^ 0x1021u) : (uint16_t)(crc << 1);
        }
    }
    return crc;
}

size_t mcu_frame_encode(uint16_t id, const uint8_t *data, uint8_t len, uint8_t *out)
{
    if (len > MCU_MAX_DATA) {
        return 0;
    }
    out[0] = MCU_SOF;
    out[1] = (uint8_t)id;
    out[2] = (uint8_t)(id >> 8);
    out[3] = len;
    if (len > 0) {
        memcpy(&out[4], data, len);
    }
    uint16_t crc = mcu_crc16(&out[1], 3u + len, 0xFFFFu);
    out[4 + len] = (uint8_t)crc;
    out[5 + len] = (uint8_t)(crc >> 8);
    return 6u + len;
}

void mcu_parser_init(mcu_parser_t *p)
{
    memset(p, 0, sizeof(*p));
}

static void drop(mcu_parser_t *p, uint8_t count)
{
    memmove(p->buf, &p->buf[count], (size_t)(p->n - count));
    p->n = (uint8_t)(p->n - count);
}

/* 버퍼 앞에서 프레임을 하나 꺼낼 수 있으면 꺼낸다. 더 할 일이 없으면 0. */
static int extract(mcu_parser_t *p, mcu_frame_cb cb, void *ctx)
{
    uint8_t i = 0;
    while (i < p->n && p->buf[i] != MCU_SOF) {
        i++;
    }
    if (i > 0) {
        p->skipped_bytes += i;
        drop(p, i);
    }
    if (p->n < 4) {
        return 0;
    }
    uint8_t len = p->buf[3];
    if (len > MCU_MAX_DATA) {
        p->skipped_bytes++;
        drop(p, 1);
        return 1;
    }
    uint8_t total = (uint8_t)(6u + len);
    if (p->n < total) {
        return 0;
    }
    uint16_t crc = (uint16_t)(p->buf[4 + len] | (p->buf[5 + len] << 8));
    if (crc != mcu_crc16(&p->buf[1], 3u + len, 0xFFFFu)) {
        p->crc_errors++;
        p->skipped_bytes++;
        drop(p, 1);
        return 1;
    }
    p->frames++;
    if (cb != NULL) {
        cb((uint16_t)(p->buf[1] | (p->buf[2] << 8)), &p->buf[4], len, ctx);
    }
    drop(p, total);
    return 1;
}

void mcu_parser_feed(mcu_parser_t *p, const uint8_t *bytes, size_t n, mcu_frame_cb cb, void *ctx)
{
    for (size_t k = 0; k < n; k++) {
        if (p->n == MCU_MAX_FRAME) { /* 일어나지 않지만 (extract 가 비운다) 버퍼를 지킨다 */
            p->skipped_bytes++;
            drop(p, 1);
        }
        p->buf[p->n++] = bytes[k];
        while (extract(p, cb, ctx)) {
        }
    }
}
