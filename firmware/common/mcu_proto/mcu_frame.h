/* MCU 시리얼 프레임. 차체(base_fw)·설비(equip_fw) 펌웨어가 같이 쓴다.
 *
 *   SOF 0xAA | ID (u16 LE) | LEN (0~8) | DATA | CRC-16/CCITT-FALSE (u16 LE, ID·LEN·DATA 에 대해)
 *
 * 규격은 interfaces/mcu/messages.yaml 의 frame. Pi·게이트웨이의 mcu_frame.py 와 같은 동작이고
 * 같은 테스트 벡터를 통과한다 (test/test_mcu_frame.c). 동적 할당 없음 (NUCLEO RAM 20KB).
 */
#ifndef MCU_FRAME_H
#define MCU_FRAME_H

#include <stddef.h>
#include <stdint.h>

#define MCU_SOF 0xAAu
#define MCU_MAX_DATA 8u
#define MCU_MAX_FRAME (1u + 2u + 1u + MCU_MAX_DATA + 2u) /* 14 */

uint16_t mcu_crc16(const uint8_t *data, size_t len, uint16_t crc);

/* 프레임을 out 에 쓰고 길이를 돌려준다 (out 은 MCU_MAX_FRAME 바이트 이상). len > 8 이면 0. */
size_t mcu_frame_encode(uint16_t id, const uint8_t *data, uint8_t len, uint8_t *out);

typedef void (*mcu_frame_cb)(uint16_t id, const uint8_t *data, uint8_t len, void *ctx);

/* 바이트 흐름 → 프레임. SOF 를 찾고 LEN ≤ 8, CRC 가 맞을 때만 cb 를 부른다.
 * 틀리면 1바이트 밀어 다시 찾는다 (데이터 안의 0xAA 도 괜찮다). */
typedef struct {
    uint8_t buf[MCU_MAX_FRAME];
    uint8_t n;
    uint32_t frames;
    uint32_t crc_errors;
    uint32_t skipped_bytes;
} mcu_parser_t;

void mcu_parser_init(mcu_parser_t *p);
void mcu_parser_feed(mcu_parser_t *p, const uint8_t *bytes, size_t n, mcu_frame_cb cb, void *ctx);

#endif /* MCU_FRAME_H */
