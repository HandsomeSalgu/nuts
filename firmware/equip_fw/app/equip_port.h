/* equip_fw 하드웨어 경계. 앱(equip_app.c)은 이 함수로만 하드웨어를 만진다.
 * 실물 구현은 port/equip_port_stm32.c (HAL), 호스트 테스트는 test/test_equip_app.c 의 가짜 구현.
 * 핀은 Docs/hardware_docs/docs/equipment-wiring.md 1장: STEP PA0(TIM2_CH1), DIR PA1, EN PA4(10 kΩ 풀업),
 * 원점 스위치 PB0(EXTI0, 눌리면 Low). */
#ifndef EQUIP_PORT_H
#define EQUIP_PORT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

uint32_t equip_port_micros(void);                    /* 32비트 µs 자유 카운터 */
void equip_port_driver_enable(bool on);              /* A4988 EN: true = Low = 켜짐 */
void equip_port_dir_pin(bool high);                  /* DIR 핀 (멈춰 있을 때만 바꾼다) */
void equip_port_step_rate(uint32_t hz);              /* STEP 펄스 주파수. 0 = 멈춤 (인터럽트에서도 부른다) */
bool equip_port_home_pressed(void);                  /* 원점 스위치 눌림 */
void equip_port_send(const uint8_t *data, size_t n); /* UART 송신 큐 (막히지 않음) */
void equip_port_led(bool on);                        /* LD2 */

#endif /* EQUIP_PORT_H */
