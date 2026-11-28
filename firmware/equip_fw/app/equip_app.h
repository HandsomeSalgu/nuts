/* 모형 설비 펌웨어 앱 (NUCLEO #1, software-architecture 4-5).
 *
 * NEMA17 + A4988 + 리드 스크류 이송축: 원점 잡기, 두 끝 사이 왕복(끝마다 DWELL_MS 머묾), 정지, 주차.
 * 게이트웨이(관제 PC)와는 interfaces/mcu/messages.yaml 의 EQ_* 프레임으로 이야기한다.
 * 게이트웨이가 끊겨도 마지막 명령대로 계속 돈다 (설계: 실제 공장 설비처럼). 명령 타임아웃 없음.
 *
 * ⚠️ 사람 검토 필수 (CLAUDE.md 모터 제어·정지·워치독, 11/16 AI 초안 허용): 상태 기계, 운동(가감속·목표 정지),
 *    원점 잡기, 스위치·이동 한계 고장, 드라이버 EN. README.md '사람 검토 목록' 과 '첫 구동 시험' 뒤 머지.
 *
 * 부르는 쪽 (port/equip_port_stm32.c):
 *   equip_app_init()      켜질 때 한 번
 *   equip_app_rx()        UART 로 받은 바이트 (메인 루프)
 *   equip_app_tick()      1 kHz 마다 (메인 루프, TIM3 인터럽트가 세운 표시로)
 *   equip_app_step_isr()  STEP 펄스 하나가 끝날 때마다 (TIM2 갱신 인터럽트)
 *   equip_app_home_isr()  원점 스위치가 눌릴 때 (EXTI0 하강 에지)
 */
#ifndef EQUIP_APP_H
#define EQUIP_APP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define EQUIP_TICK_HZ 1000u

void equip_app_init(bool reset_by_iwdg);
void equip_app_rx(const uint8_t *bytes, size_t n);
void equip_app_tick(void);
void equip_app_step_isr(void);
void equip_app_home_isr(void);

/* 테스트·디버그용 읽기 */
uint8_t equip_app_state(void);
uint8_t equip_app_mode(void);
uint8_t equip_app_fault(void);
int32_t equip_app_position(void);
bool equip_app_homed(void);

#endif /* EQUIP_APP_H */
