/* equip_fw 하드웨어 구현: NUCLEO-F103RB + STM32CubeF1 HAL.
 *
 * ⚠️ 사람 검토 필수 (CLAUDE.md 모터 제어·워치독, 11/16 AI 초안 허용): STEP 펄스 시작·정지, EN, IWDG 갱신 조건.
 * 이 PC 에는 STM32 도구가 없어 컴파일하지 못했다. ST HAL 헤더로 문법 검사만 했다 (README.md).
 *
 * CubeMX 설정 (equipment-wiring.md 1장 + README.md '프로젝트 만들기'):
 *   htim2 CH1 = STEP(PA0): PSC 7 (9 MHz), PWM mode 2, 자동 다시 읽기·비교 미리 읽기 켬, TIM2 인터럽트 켬
 *   htim3 1 MHz·ARR 999 (1 kHz 갱신 인터럽트, µs 시각), huart2 921600 RX DMA 순환·TX DMA, hiwdg 약 250 ms
 *   DIR PA1, EN PA4 (초기 High = 꺼짐, 외부 10 kΩ 풀업), HOME PB0 (EXTI0 하강 에지, 내부 풀업), LD2 PA5
 * PWM mode 2: 한 주기 안에서 CCR 까지 Low, 그 뒤 High, 주기 끝(갱신)에 Low 로 → 갱신 인터럽트 = 펄스 하나가 끝난 순간.
 * 그래서 갱신 인터럽트에서 스텝을 정확히 세고, 목표에서 다음 상승 에지(반 주기 뒤) 전에 멈출 수 있다.
 */
#include <string.h>

#include "equip_app.h"
#include "equip_main.h"
#include "equip_port.h"
#include "main.h"

extern TIM_HandleTypeDef htim2;
extern TIM_HandleTypeDef htim3;
extern UART_HandleTypeDef huart2;
#ifdef HAL_IWDG_MODULE_ENABLED
extern IWDG_HandleTypeDef hiwdg;
#endif

#define STEP_TIMER_HZ 9000000u /* 72 MHz / (PSC 7 + 1) */
#define STEP_HZ_MIN 140u       /* 16비트 ARR 한계 (9 MHz / 65536 ≈ 137 Hz) */
#define STEP_HZ_MAX 20000u     /* A4988 여유 안 (1/16 스텝 6.25 회전/s) */
#define RX_SIZE 256u
#define TX_SIZE 1024u
#define MAX_CATCHUP 5u

static volatile uint32_t ms_count;
static volatile uint32_t pending_ticks;
static volatile uint8_t step_running;
static uint8_t rx_dma[RX_SIZE];
static uint16_t rx_pos;
static volatile uint8_t rx_restart;
static uint8_t tx_ring[TX_SIZE];
static volatile uint16_t tx_head, tx_tail, tx_sending;
static volatile uint32_t tx_dropped;

/* ---------------------------------------------------------------- equip_port.h */
uint32_t equip_port_micros(void)
{
    uint32_t ms1, ms2, cnt;
    do {
        ms1 = ms_count;
        cnt = __HAL_TIM_GET_COUNTER(&htim3);
        ms2 = ms_count;
    } while (ms1 != ms2);
    if (__HAL_TIM_GET_FLAG(&htim3, TIM_FLAG_UPDATE) != RESET && cnt < 500u) {
        ms1++;
    }
    return ms1 * 1000u + cnt;
}

/* ⚠️ 사람 검토 필수: A4988 EN 은 Low 가 켜짐 (외부 풀업이라 리셋 중에는 꺼짐) */
void equip_port_driver_enable(bool on)
{
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_4, on ? GPIO_PIN_RESET : GPIO_PIN_SET);
}

void equip_port_dir_pin(bool high)
{
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_1, high ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

/* ⚠️ 사람 검토 필수: STEP 주파수. 0 = 멈춤 (갱신 인터럽트에서도 부른다) */
void equip_port_step_rate(uint32_t hz)
{
    if (hz == 0u) {
        __HAL_TIM_DISABLE(&htim2);
        __HAL_TIM_SET_COUNTER(&htim2, 0u);
        step_running = 0u;
        return;
    }
    if (hz < STEP_HZ_MIN) {
        hz = STEP_HZ_MIN;
    } else if (hz > STEP_HZ_MAX) {
        hz = STEP_HZ_MAX;
    }
    uint32_t arr = STEP_TIMER_HZ / hz - 1u;
    __HAL_TIM_SET_AUTORELOAD(&htim2, arr); /* 미리 읽기: 다음 갱신부터 적용 */
    __HAL_TIM_SET_COMPARE(&htim2, TIM_CHANNEL_1, (arr + 1u) / 2u);
    if (step_running == 0u) {
        /* 처음 시작: UG 로 ARR·CCR 을 바로 싣고 CNT = 0. URS 로 UG 가 갱신 인터럽트(= 스텝)를 내지 않게 한다 */
        htim2.Instance->CR1 |= TIM_CR1_URS;
        htim2.Instance->EGR = TIM_EGR_UG;
        __HAL_TIM_CLEAR_FLAG(&htim2, TIM_FLAG_UPDATE);
        step_running = 1u;
        __HAL_TIM_ENABLE(&htim2);
    }
}

bool equip_port_home_pressed(void)
{
    return HAL_GPIO_ReadPin(GPIOB, GPIO_PIN_0) == GPIO_PIN_RESET; /* 내부 풀업, 눌리면 Low */
}

static void tx_kick(void) /* 인터럽트를 막은 채로 부른다 */
{
    if (tx_sending != 0u || tx_head == tx_tail) {
        return;
    }
    uint16_t len = tx_head > tx_tail ? (uint16_t)(tx_head - tx_tail) : (uint16_t)(TX_SIZE - tx_tail);
    if (HAL_UART_Transmit_DMA(&huart2, &tx_ring[tx_tail], len) == HAL_OK) {
        tx_sending = len;
    }
}

void equip_port_send(const uint8_t *data, size_t n)
{
    __disable_irq();
    uint16_t used = (uint16_t)((tx_head + TX_SIZE - tx_tail) % TX_SIZE);
    if (used + n >= TX_SIZE) {
        tx_dropped++; /* 게이트웨이가 안 읽으면 버린다 (설비는 계속 돈다) */
    } else {
        for (size_t i = 0; i < n; i++) {
            tx_ring[tx_head] = data[i];
            tx_head = (uint16_t)((tx_head + 1u) % TX_SIZE);
        }
        tx_kick();
    }
    __enable_irq();
}

void equip_port_led(bool on)
{
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_5, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

/* ---------------------------------------------------------------- HAL 콜백 (인터럽트) */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
    if (htim->Instance == TIM2) {
        equip_app_step_isr(); /* ⚠️ 펄스 하나 끝: 위치 세기, 목표·한계에서 멈춤 */
    } else if (htim->Instance == TIM3) {
        ms_count++;
        pending_ticks++;
    }
}

void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin)
{
    /* ⚠️ 원점 스위치. 핀이 정말 Low 일 때만 (선 잡음 하나로 운전 중 고장이 나지 않게) */
    if (GPIO_Pin == GPIO_PIN_0 && equip_port_home_pressed()) {
        equip_app_home_isr();
    }
}

void HAL_UART_TxCpltCallback(UART_HandleTypeDef *huart)
{
    if (huart->Instance == USART2) {
        tx_tail = (uint16_t)((tx_tail + tx_sending) % TX_SIZE);
        tx_sending = 0u;
        tx_kick();
    }
}

void HAL_UART_ErrorCallback(UART_HandleTypeDef *huart)
{
    if (huart->Instance == USART2) {
        rx_restart = 1u;
        if (tx_sending != 0u && huart->gState == HAL_UART_STATE_READY) {
            tx_sending = 0u;
            tx_kick();
        }
    }
}

/* ---------------------------------------------------------------- 진입점 */
static void rx_start(void)
{
    HAL_UART_AbortReceive(&huart2);
    rx_pos = 0u;
    HAL_UART_Receive_DMA(&huart2, rx_dma, RX_SIZE); /* CubeMX 에서 USART2_RX DMA 를 Circular 로 */
}

static void rx_drain(void)
{
    if (rx_restart != 0u) {
        rx_restart = 0u;
        rx_start();
        return;
    }
    uint16_t pos = (uint16_t)(RX_SIZE - __HAL_DMA_GET_COUNTER(huart2.hdmarx));
    if (pos == RX_SIZE) {
        pos = 0u;
    }
    if (pos == rx_pos) {
        return;
    }
    if (pos > rx_pos) {
        equip_app_rx(&rx_dma[rx_pos], (size_t)(pos - rx_pos));
    } else {
        equip_app_rx(&rx_dma[rx_pos], (size_t)(RX_SIZE - rx_pos));
        equip_app_rx(&rx_dma[0], pos);
    }
    rx_pos = pos;
}

void equip_main_init(void)
{
    bool by_iwdg = __HAL_RCC_GET_FLAG(RCC_FLAG_IWDGRST) != RESET;
    __HAL_RCC_CLEAR_RESET_FLAGS();
    equip_port_driver_enable(false);
    /* STEP 출력 채널만 켜 두고 카운터는 멈춘다 (HAL_TIM_PWM_Start 가 카운터도 켜므로 바로 끈다) */
    __HAL_TIM_SET_COMPARE(&htim2, TIM_CHANNEL_1, 0u);
    HAL_TIM_PWM_Start(&htim2, TIM_CHANNEL_1);
    equip_port_step_rate(0u);
    __HAL_TIM_CLEAR_FLAG(&htim2, TIM_FLAG_UPDATE);
    __HAL_TIM_ENABLE_IT(&htim2, TIM_IT_UPDATE);
    rx_start();
    equip_app_init(by_iwdg);
    HAL_TIM_Base_Start_IT(&htim3);
}

void equip_main_loop(void)
{
    rx_drain();
    __disable_irq();
    uint32_t ticks = pending_ticks;
    pending_ticks = 0u;
    __enable_irq();
    if (ticks > MAX_CATCHUP) {
        ticks = MAX_CATCHUP;
    }
    for (uint32_t i = 0; i < ticks; i++) {
        equip_app_tick();
    }
#ifdef HAL_IWDG_MODULE_ENABLED
    /* ⚠️ 사람 검토 필수: 1 kHz 틱을 처리했을 때만 갱신. 멈추면 약 250 ms 뒤 재시작 → EN 풀업으로 드라이버 꺼짐 */
    if (ticks > 0u) {
        HAL_IWDG_Refresh(&hiwdg);
    }
#endif
}
