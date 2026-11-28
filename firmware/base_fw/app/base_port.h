/* base_fw 하드웨어 경계. 앱(base_app.c)은 이 함수로만 하드웨어를 만진다.
 * 실물 구현은 port/base_port_stm32.c (HAL), 호스트 테스트는 test/test_base_app.c 의 가짜 구현.
 * 핀은 Docs/hardware_docs/docs/base-wiring.md 2장 (오른쪽 = TIM1·PB8·PC9/PC8, 왼쪽 = TIM3·PB9·PB12/PB11). */
#ifndef BASE_PORT_H
#define BASE_PORT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

enum { BASE_LEFT = 0, BASE_RIGHT = 1 };

uint32_t base_port_micros(void);                    /* 32비트 µs 자유 카운터 (약 71.6분마다 넘침) */
void base_port_read_counters(uint16_t raw[2]);      /* 엔코더 타이머 CNT 원값 [왼쪽, 오른쪽] */
void base_port_set_output(int wheel, float duty);   /* -1..1. 부호 = IN1/IN2 방향, 0 = 단락 제동 */
void base_port_set_standby(bool drive_on);          /* TB6612 STBY: false = 두 드라이버 꺼짐(자유 회전) */
bool base_port_alert(int wheel);                    /* INA226 알림선이 Low (과전류). 선이 없으면 false */
void base_port_send(const uint8_t *data, size_t n); /* UART 송신 큐에 넣는다 (막히지 않음) */
void base_port_led(bool on);                        /* LD2 */

#endif /* BASE_PORT_H */
