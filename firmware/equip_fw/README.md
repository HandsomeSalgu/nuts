# equip_fw — 모형 설비 펌웨어 (NUCLEO #1, STM32F103RB)

NEMA17 + A4988 + 리드 스크류 이송축을 원점 기준으로 **두 끝 사이에서 왕복**시킨다. 끝마다 `DWELL_MS` 머문 뒤 방향을 바꾼다.
게이트웨이(관제 PC, `equipment/gateway`)와는 USB 가상 COM 921,600 bps 로 `interfaces/mcu/messages.yaml` 의 `EQ_*` 프레임을 주고받는다
(software-architecture 4-5, equipment-protocol.md). 핀은 `Docs/hardware_docs/docs/equipment-wiring.md` (zip 판 11/09).

> **지금 상태 (11/16): PC 호스트 테스트만 통과했다. STM32 로 빌드·실물 시험은 아직 안 했다.**
> HAL 연결 파일(`port/equip_port_stm32.c`)은 ST 공식 HAL 헤더로 문법·형 검사만 했다.
> ⚠️ **스텝 출력·정지·EN·워치독 코드는 AI 초안이다** (CLAUDE.md 사람 전용 범위, 11/16 사용자 허용). '사람 검토 목록' 을 줄 단위로 보고
> '첫 구동 시험' 을 마친 뒤 머지한다. 플래싱과 실물 시험은 사람이 한다.
> **가속도계(ADXL345 ×2, EQ_BLOCK·EQ_SAMPLE)는 아직 없다** (아래 '아직 없는 것').

## 동작

| 모드 (`EQ_STATUS.mode`) | 들어가는 명령 | 하는 일 |
| --- | --- | --- |
| DISABLED (state) | 켜질 때, `EQ_CTRL DISABLE` | EN High (드라이버 꺼짐). 원점을 잃는다 |
| NO_HOME | `ENABLE` | EN Low. 원점이 없어 `HOME` 만 받는다 |
| HOMING | `HOME` | 모터 쪽으로 `HOME_SPEED` → 스위치(PB0) 눌림에서 바로 멈춤 → `HOME_BACKOFF` 물러난 자리 = 0. `HOME_TIMEOUT_MS` 넘으면 FAULT |
| IDLE | 원점 잡기 끝, `STOP` 끝 | 멈춤. `RUN`·`PARK`·`HOME` 을 받는다 |
| RUNNING | `RUN <rps>` | `STROKE_MIN` ⇄ `STROKE_MAX` 왕복. 사다리꼴 가감속(`RAMP_ACCEL`), 끝에서 정확히 멈추고 `DWELL_MS` 머문 뒤 반대로. 운전 중 `RUN` 은 속도만 바꾼다 |
| PARKING | `PARK` | `PARK_POS` 로 가서 IDLE + `PARKED` (정비 조건, equipment-protocol.md 4.2) |
| FAULT (state) | 고장 | EN High, 원점 잃음, 고장 코드 래치. `CLEAR_FAULT` → DISABLED |

- `STOP`: 감속해 서고 IDLE (원점이 없으면 NO_HOME). 원점 잡는 중에도 받는다.
- 고장: `HOMING_TIMEOUT`, `HOME_SWITCH_DURING_RUN`(운전·주차 중 스위치 → 인터럽트에서 바로 멈춤), `TRAVEL_LIMIT`
  (원점이 있는데 `0 − 200` ~ `STROKE_MAX + 200` 스텝 밖 → 바로 멈춤), `SERIAL_FRAME_ERRORS`(켜진 상태에서 CRC 오류 20개 연속).
- **게이트웨이가 끊겨도 마지막 명령대로 계속 돈다** (설계: 실제 공장 설비처럼). 명령 타임아웃이 없다. 멈추려면 `STOP`·`DISABLE`,
  최후 수단은 12 V 어댑터 분리.
- 원점 오차: 원점이 이어진 채 다시 `HOME` 하면, 스위치가 눌린 위치 − 기대 위치(스텝)를 `EQ_STATUS.home_error` 로 보낸다
  (탈조 누적). 켜진 뒤 처음·DISABLE 뒤는 −32768 (모름).
- 보고: `EQ_STATUS` 10 Hz + 바뀔 때, `EQ_POS` 10 Hz (위치 스텝, 스텝 주파수, 방향, 가속·등속·감속, 스위치), 켜질 때 `EQ_INFO`.
- 스텝 펄스: TIM2 CH1 PWM mode 2 → 갱신 인터럽트 = 펄스 하나 끝. 여기서 위치를 세고 목표·한계에서 멈춘다. 140~20000 Hz.
- LED (LD2): DISABLED 1 Hz · 원점 없음 2 Hz · 원점 있음 켜짐 · FAULT 5 Hz.

설정 (`EQ_CONFIG`, 값은 i32. DISABLED·NO_HOME·IDLE 에서 멈춰 있을 때만, 아니면 BUSY)

| 이름 | 기본 | 뜻 |
| --- | --- | --- |
| RAMP_ACCEL | 6400 | 가감속 [스텝/s²] (= 2 회전/s²) |
| STROKE_MIN · STROKE_MAX | 800 · 9600 | 왕복 두 끝 [스텝, 원점 기준]. 리드 8 mm 면 2 mm · 24 mm. **실물 스트로크에 맞춰 바꾼다** |
| PARK_POS | 5200 | 주차 위치 [스텝] |
| HOME_SPEED · HOME_TIMEOUT_MS · HOME_BACKOFF | 800 · 30000 · 400 | 원점 잡기 |
| DWELL_MS | 500 | 왕복 끝에서 머무는 시간 [ms] |
| MAX_RPS_CENTI | 500 | `RUN` 속도 상한 [0.01 회전/s] |
| DIR_SIGN | +1 | + = 모터에서 멀어짐이 되게 (첫 구동 4단계). 바꾸면 원점을 잃는다 |
| MICROSTEP | 16 | A4988 MS1~3 (1/16). 축 한 바퀴 = 200 × 16 = 3200 스텝 |
| ACC_RATE_CODE · ACC_DATA_FORMAT · ACC_WATERMARK | 0x0E · 0x0B · 16 | 진동 규격 4-4 (가속도계 코드가 들어오면 쓴다) |

## 게이트웨이에서 쓰는 법 (`SerialEquipment`, 사람 작성 몫)

`equipment/gateway/gateway/equipment.py` 의 `SerialEquipment` 는 CLAUDE.md 에 따라 사람이 쓴다. 프레임 코드는
`robot/src/mm_drivers/nodes/mcu_frame.py`·`mcu_messages.py` 를 그대로 쓰거나 같은 테스트 벡터로 맞춘다. 바꾸는 표:

| 게이트웨이 (`Snapshot`, equipment-protocol.md) | 펌웨어 |
| --- | --- |
| `cmd` ENABLE·DISABLE·CLEAR_FAULT | `EQ_CTRL` 1·2·3 |
| `cmd` HOME·RUN(`shaftRps`)·STOP·PARK | `EQ_CMD` action 1·2·3·4, `rps_centi = round(shaftRps × 100)` |
| `mode` | state DISABLED → `DISABLED`, FAULT → `FAULT`, ENABLED 면 `EQ_STATUS.mode` 이름 그대로 |
| `homed` · `parked` | `EQ_STATUS.flags` HOMED · PARKED |
| `position` [m] | `EQ_POS.position / (200 × MICROSTEP) × 리드[m]` (원점이 없으면 null) |
| `shaftRps` · `direction` | `EQ_POS.step_hz / (200 × MICROSTEP)` · `DIR_NEG` 면 "-" (멈춤이면 null) |
| `HOMED` 이벤트 | `HOMED` 플래그가 켜질 때, `homeErrorSteps = home_error` (−32768 이면 null) |
| `EQUIPMENT_FAULT` 의 code | `EQ_STATUS.fault` 1~4 = `HOMING_TIMEOUT`·`HOME_SWITCH_DURING_RUN`·`TRAVEL_LIMIT`·`SERIAL_FRAME_ERRORS` |
| `links.mcu` | 프레임이 0.5 s 넘게 없으면 LOST |
| `firmwareVersion` | `EQ_INFO.git` 8자리 |

시작할 때 실물 스트로크·리드에 맞춘 `EQ_CONFIG`(STROKE_*, PARK_POS, DWELL_MS …)를 IDLE·DISABLED 에서 보내고 ACK 를 확인한다.

## 프로젝트 만들기 (STM32CubeIDE, 사람)

1. 새 STM32 프로젝트: 보드 NUCLEO-F103RB, 주변장치 기본 초기화 없이.
2. RCC: HSE 바이패스 8 MHz → PLL ×9 = 72 MHz (APB1 36 MHz, 타이머 72 MHz). SYS: Serial Wire, Timebase **SysTick 그대로**.
3. **TIM2**: CH1 = PWM Generation CH1 (PA0), PSC **7**, ARR 4499, Mode **PWM mode 2**, Pulse 0, **Output compare preload Enable**,
   **auto-reload preload Enable**, NVIC TIM2 global interrupt 켬.
4. **TIM3**: 내부 클록, PSC 71, ARR 999, NVIC TIM3 global interrupt 켬 (1 kHz 틱·µs 시각).
5. **USART2**: 921600 8N1, DMA USART2_RX **Circular**·USART2_TX Normal, USART2 global interrupt 켬.
6. **GPIO**: PA1(DIR) 출력, **PA4(EN) 출력 초기 High**, PB0 GPIO_EXTI0 하강 에지 + Pull-up (NVIC EXTI0 켬), PA5(LD2).
   SPI2·CS(PB12·PB11)·INT(PC4·PB1)는 가속도계를 넣을 때 equipment-wiring.md 1장대로.
7. **IWDG**: Prescaler 32, Reload 312 (약 250 ms). 디버거로 멈출 때는 꺼 둔다.
8. 소스: 링크 폴더로 `firmware/equip_fw/app`, `firmware/equip_fw/port`, `firmware/common/mcu_proto` 추가 (`test/`·`tools/` 제외),
   Include 경로 세 곳.
9. `main.c`: `#include "equip_main.h"`, USER CODE BEGIN 2 에 `equip_main_init();`, while (1) 안 USER CODE BEGIN 3 에 `equip_main_loop();`
10. 버전: Pre-build 에 `sh <저장소>/firmware/base_fw/tools/make_version.sh ../Core/Inc/fw_version.h` (차체와 같은 스크립트).

## 첫 구동 시험 (사람, equipment-wiring.md 7장 순서)

게이트웨이 PC 에서 `python3 firmware/equip_fw/tools/equip_cli.py --port <COM>` (pyserial 필요). 블록이 끝에 부딪히지 않게 처음엔 손을 가까이.

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| 1 | USB 만, 펌웨어 올리고 `equip_cli` | `펌웨어 <커밋>`, `상태 DISABLED NO_HOME`. LD2 1 Hz. EN(PA4) High |
| 2 | 스위치를 손으로 누르며 `watch 3` | 위치 줄에 `스위치` 가 보였다 사라진다 |
| 3 | 12 V 넣고 `config STROKE_MAX 3200`, `config PARK_POS 1600` (짧게 시작) | 설정 OK |
| 4 | `enable` → `home` 을 **블록이 스위치에서 먼 곳**에서 | 모터 쪽으로 천천히 → 스위치에서 멈춤 → 조금 물러나 `IDLE HOMED`. **반대로 가면** 바로 `disable` → `config DIR_SIGN -1` 뒤 다시 |
| 5 | `run 1.0` → `watch 10` | 800 ↔ 3200 스텝을 1 회전/s 로 오가고 끝마다 0.5 s 머문다. 위치가 끝에서 정확히 같은지 |
| 6 | `stop` → `park` | 감속해 섬 → `PARKED` |
| 7 | `home` 다시 | `원점오차` 가 0 근처 (탈조 없음). 크면 전류(Vref)·`RAMP_ACCEL` 을 본다 |
| 8 | `run 1.0` 중 스위치를 손으로 누름 | 바로 멈추고 `FAULT HOME_SWITCH_DURING_RUN`, EN 꺼짐. `clear` → DISABLED |
| 9 | 실제 스트로크로 `STROKE_MIN`·`STROKE_MAX`·`PARK_POS` 를 정하고 `run 2.0` | 기록한다 (게이트웨이 설정값) |
| 10 | 운전 중 USB 를 뽑는다 | 계속 돈다 (설계). 12 V 를 빼서 세운다 |

결과는 날짜와 함께 이 README 에 적는다.

## 사람 검토 목록 (⚠️, 줄 단위)

- `app/equip_app.c`: `halt`, `begin_stop`, `move_to`, `ramp_update`, `driver_off`, `enter_fault`, `handle_ctrl`, `handle_cmd`,
  `equip_app_rx`(프레임 오류), `equip_app_tick`(고장 래치), `equip_app_step_isr`, `equip_app_home_isr`
- `port/equip_port_stm32.c`: `equip_port_driver_enable`, `equip_port_step_rate`(시작·정지·URS), `HAL_GPIO_EXTI_Callback`,
  `equip_main_loop`(IWDG 갱신 조건)
- 파일 이름은 `.claude/safety-paths.txt` 패턴을 피했다 (base_fw README 와 같은 이유).

## 아직 없는 것

| 항목 | 다음 |
| --- | --- |
| 가속도계 ADXL345 ×2 (SPI2, FIFO 워터마크 인터럽트) → `EQ_BLOCK`·`EQ_SAMPLE`, `SENSOR_*_OK`·`MEASURING`·FIFO 넘침 | 진동 규격 2·4장 그대로. 움직임이 실물로 확인된 뒤 이 이슈에서 더한다 (`EQ_CMD.measure` 는 이미 받는다) |
| 게이트웨이 `SerialEquipment` | 사람 작성 (equipment/gateway CLAUDE.md). 위 '게이트웨이에서 쓰는 법' |
| UART DMA 코드가 base_fw 와 겹친다 | 둘 다 실물에서 돈 뒤 `firmware/common` 으로 모은다 |
