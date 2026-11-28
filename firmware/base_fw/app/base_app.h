/* 차체 펌웨어 앱 (NUCLEO #2, software-architecture 4-4).
 *
 * ⚠️ 사람 검토 필수 (CLAUDE.md 모터 제어·정지·통신 단절 정지, 11/16 AI 초안 허용):
 *    상태 기계, 명령 타임아웃 감속 정지, 스톨·폭주·과전류·프레임 오류 고장, 출력 켜고 끄기.
 *    README.md '사람 검토 목록' 과 '첫 구동 시험' 을 마친 뒤 머지한다.
 *
 * 부르는 쪽 (port/base_port_stm32.c):
 *   base_app_init()          켜질 때 한 번 (출력 꺼진 상태에서)
 *   base_app_rx()            UART 로 받은 바이트 (메인 루프에서)
 *   base_app_tick()          1 kHz 마다 한 번 (메인 루프에서, TIM2 인터럽트가 세운 표시로)
 *   base_app_alert_isr()     INA226 알림선 하강 에지 인터럽트에서 (바로 STBY 를 내린다)
 * IWDG 갱신은 메인 루프가 한다 (멈추면 재시작 → 출력 꺼진 채 DISABLED 로 시작).
 */
#ifndef BASE_APP_H
#define BASE_APP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define BASE_TICK_HZ 1000u

void base_app_init(bool reset_by_iwdg);
void base_app_rx(const uint8_t *bytes, size_t n);
void base_app_tick(void);
void base_app_alert_isr(void);

/* 테스트·디버그용 읽기 */
uint8_t base_app_state(void);
uint8_t base_app_faults(void);
float base_app_speed(int wheel); /* [rad/s] */

#endif /* BASE_APP_H */
