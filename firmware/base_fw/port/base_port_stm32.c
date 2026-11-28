/* base_fw 하드웨어 구현: NUCLEO-F103RB + STM32CubeF1 HAL.
 *
 * ⚠️ 사람 검토 필수 (CLAUDE.md 모터 제어·워치독, 11/16 AI 초안 허용): STBY·IN·PWM 출력, IWDG 갱신 조건.
 * 이 PC 에는 STM32 도구가 없어 컴파일하지 못했다. CubeIDE 첫 빌드에서 확인한다 (README.md).
 *
 * CubeMX 설정은 Docs/hardware_docs/docs/base-wiring.md 8장 (핸들 이름은 CubeMX 기본값):
 *   htim1 오른쪽 엔코더(PA8·PA9), htim3 왼쪽 엔코더(PC6·PC7, 전체 재배치), htim4 PWM CH3 = 오른쪽(PB8)·CH4 = 왼쪽(PB9),
 *   htim2 1 MHz·ARR 999 (1 kHz 갱신 인터럽트, µs 시각), huart2 921600 RX DMA 순환·TX DMA, hiwdg 약 250 ms.
 * 핀 (base-wiring.md 2-1): R_IN1 PC9, R_IN2 PC8, L_IN1 PB12, L_IN2 PB11, STBY PC5, LD2 PA5,
 *   ALERT_A(팩 A = 오른쪽) PB13, ALERT_B(팩 B = 왼쪽) PB14 (B판, 선택).
 */
#include <math.h>
#include <string.h>

#include "base_app.h"
#include "base_main.h"
#include "base_port.h"
#include "main.h"

extern TIM_HandleTypeDef htim1;
extern TIM_HandleTypeDef htim2;
extern TIM_HandleTypeDef htim3;
extern TIM_HandleTypeDef htim4;
extern UART_HandleTypeDef huart2;
#ifdef HAL_IWDG_MODULE_ENABLED
extern IWDG_HandleTypeDef hiwdg;
#endif

#define RX_SIZE 256u   /* DMA 순환 수신 버퍼 */
#define TX_SIZE 1024u  /* 송신 링 (100 Hz ODOM 14 B + 10 Hz STATUS 14 B ≈ 1.5 kB/s) */
#define MAX_CATCHUP 5u /* 메인 루프가 늦었을 때 한 번에 처리할 틱 수 (넘치면 버린다) */

static const struct {
    GPIO_TypeDef *in1_port;
    uint16_t in1_pin;
    GPIO_TypeDef *in2_port;
    uint16_t in2_pin;
    uint32_t pwm_channel;
} OUT[2] = {
    [BASE_LEFT] = {GPIOB, GPIO_PIN_12, GPIOB, GPIO_PIN_11, TIM_CHANNEL_4},
    [BASE_RIGHT] = {GPIOC, GPIO_PIN_9, GPIOC, GPIO_PIN_8, TIM_CHANNEL_3},
};

static volatile uint32_t ms_count;      /* TIM2 갱신마다 +1 */
static volatile uint32_t pending_ticks; /* 메인 루프가 아직 처리하지 않은 1 kHz 틱 */
static uint8_t rx_dma[RX_SIZE];
static uint16_t rx_pos;
static volatile uint8_t rx_restart;
static uint8_t tx_ring[TX_SIZE];
static volatile uint16_t tx_head, tx_tail, tx_sending;
static volatile uint32_t tx_dropped;

/* ---------------------------------------------------------------- base_port.h */
uint32_t base_port_micros(void)
{
    uint32_t ms1, ms2, cnt;
    do {
        ms1 = ms_count;
        cnt = __HAL_TIM_GET_COUNTER(&htim2);
        ms2 = ms_count;
    } while (ms1 != ms2);
    /* 인터럽트가 막힌 채 넘쳤으면 (갱신 표시가 남아 있고 카운터가 작다) 1 ms 더한다 */
    if (__HAL_TIM_GET_FLAG(&htim2, TIM_FLAG_UPDATE) != RESET && cnt < 500u) {
        ms1++;
    }
    return ms1 * 1000u + cnt;
}

void base_port_read_counters(uint16_t raw[2])
{
    raw[BASE_LEFT] = (uint16_t)__HAL_TIM_GET_COUNTER(&htim3);
    raw[BASE_RIGHT] = (uint16_t)__HAL_TIM_GET_COUNTER(&htim1);
}

/* ⚠️ 사람 검토 필수: 방향(IN1·IN2)과 크기(PWM). duty 0 = IN 은 그대로, PWM 0 = 단락 제동 (base-wiring.md 3-2) */
void base_port_set_output(int wheel, float duty)
{
    if (duty > 1.0f) {
        duty = 1.0f;
    } else if (duty < -1.0f) {
        duty = -1.0f;
    }
    uint32_t period = __HAL_TIM_GET_AUTORELOAD(&htim4) + 1u;
    uint32_t ccr = (uint32_t)(fabsf(duty) * (float)period);
    __HAL_TIM_SET_COMPARE(&htim4, OUT[wheel].pwm_channel, 0u); /* 방향을 바꾸기 전에 끈다 */
    if (duty >= 0.0f) {
        HAL_GPIO_WritePin(OUT[wheel].in2_port, OUT[wheel].in2_pin, GPIO_PIN_RESET);
        HAL_GPIO_WritePin(OUT[wheel].in1_port, OUT[wheel].in1_pin, GPIO_PIN_SET);
    } else {
        HAL_GPIO_WritePin(OUT[wheel].in1_port, OUT[wheel].in1_pin, GPIO_PIN_RESET);
        HAL_GPIO_WritePin(OUT[wheel].in2_port, OUT[wheel].in2_pin, GPIO_PIN_SET);
    }
    __HAL_TIM_SET_COMPARE(&htim4, OUT[wheel].pwm_channel, ccr);
}

/* ⚠️ 사람 검토 필수: STBY (PC5, 외부 10 kΩ 풀다운). Low = 두 드라이버 꺼짐 */
void base_port_set_standby(bool drive_on)
{
    HAL_GPIO_WritePin(GPIOC, GPIO_PIN_5, drive_on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

bool base_port_alert(int wheel)
{
    /* 알림선은 오픈 드레인 + 내부 풀업: Low = 과전류. 선을 안 달았으면 늘 High */
    uint16_t pin = wheel == BASE_LEFT ? GPIO_PIN_14 : GPIO_PIN_13;
    return HAL_GPIO_ReadPin(GPIOB, pin) == GPIO_PIN_RESET;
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

void base_port_send(const uint8_t *data, size_t n)
{
    __disable_irq();
    uint16_t used = (uint16_t)((tx_head + TX_SIZE - tx_tail) % TX_SIZE);
    if (used + n >= TX_SIZE) {
        tx_dropped++; /* 링이 차면 버린다 (Pi 가 안 읽는 경우) */
    } else {
        for (size_t i = 0; i < n; i++) {
            tx_ring[tx_head] = data[i];
            tx_head = (uint16_t)((tx_head + 1u) % TX_SIZE);
        }
        tx_kick();
    }
    __enable_irq();
}

void base_port_led(bool on)
{
    HAL_GPIO_WritePin(GPIOA, GPIO_PIN_5, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

/* ---------------------------------------------------------------- HAL 콜백 (인터럽트) */
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim)
{
    if (htim->Instance == TIM2) {
        ms_count++;
        pending_ticks++;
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
        rx_restart = 1u; /* 넘침·잡음으로 HAL 이 DMA 수신을 멈췄을 수 있다. 메인 루프가 다시 건다 */
        if (tx_sending != 0u && huart->gState == HAL_UART_STATE_READY) {
            tx_sending = 0u; /* 송신도 멈췄으면 남은 것부터 다시 */
            tx_kick();
        }
    }
}

void HAL_GPIO_EXTI_Callback(uint16_t GPIO_Pin)
{
    if (GPIO_Pin == GPIO_PIN_13 || GPIO_Pin == GPIO_PIN_14) {
        base_app_alert_isr(); /* ⚠️ INA226 알림: 바로 STBY Low */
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
        base_app_rx(&rx_dma[rx_pos], (size_t)(pos - rx_pos));
    } else { /* 버퍼 끝을 넘어 돌았다 */
        base_app_rx(&rx_dma[rx_pos], (size_t)(RX_SIZE - rx_pos));
        base_app_rx(&rx_dma[0], pos);
    }
    rx_pos = pos;
}

void base_main_init(void)
{
    bool by_iwdg = __HAL_RCC_GET_FLAG(RCC_FLAG_IWDGRST) != RESET;
    __HAL_RCC_CLEAR_RESET_FLAGS();
    base_port_set_standby(false); /* CubeMX 초기값도 Low 지만 한 번 더 */
    HAL_TIM_Encoder_Start(&htim1, TIM_CHANNEL_ALL);
    HAL_TIM_Encoder_Start(&htim3, TIM_CHANNEL_ALL);
    __HAL_TIM_SET_COMPARE(&htim4, TIM_CHANNEL_3, 0u);
    __HAL_TIM_SET_COMPARE(&htim4, TIM_CHANNEL_4, 0u);
    HAL_TIM_PWM_Start(&htim4, TIM_CHANNEL_3);
    HAL_TIM_PWM_Start(&htim4, TIM_CHANNEL_4);
    rx_start();
    base_app_init(by_iwdg);
    HAL_TIM_Base_Start_IT(&htim2);
}

void base_main_loop(void)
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
        base_app_tick();
    }
#ifdef HAL_IWDG_MODULE_ENABLED
    /* ⚠️ 사람 검토 필수: 1 kHz 틱을 실제로 처리했을 때만 갱신한다. TIM2 인터럽트가 멈추면 제어도 멈추므로
     * 갱신하지 않아 약 250 ms 뒤 재시작 → 출력 꺼진 DISABLED (하드웨어 문서 7-3) */
    if (ticks > 0u) {
        HAL_IWDG_Refresh(&hiwdg);
    }
#endif
}
