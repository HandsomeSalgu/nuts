# base_fw — 차체 펌웨어 (NUCLEO #2, STM32F103RB)

바퀴 두 개의 속도 루프, 엔코더 카운트·시각 보고, 명령 끊김 정지, 고장 보호 (software-architecture 4-4).
Pi 쪽은 `robot/src/mm_drivers` 의 `base_bridge`, 메시지는 `interfaces/mcu/messages.yaml`, 배선은
`Docs/hardware_docs/docs/base-wiring.md` (zip 판 11/13: 핀맵 2장, CubeMX 8장, 첫 구동 10장).

> **지금 상태 (11/17): 11/16 CubeIDE 로 빌드해 올렸다 (f9c97070). 11/17 바퀴를 띄우고 첫 구동 1~4단계를 했다 (아래 결과).
> 5~8단계(정지·끊김·멈춤 보호)는 건너뛰고 바닥 주행 시험으로 넘어갔다 (사람 판단).**
> ⚠️ **모터 출력·정지·워치독 코드는 AI 초안이다** (CLAUDE.md 사람 전용 범위, 11/16 사용자 허용). 아래 '사람 검토 목록' 을
> 줄 단위로 보고 '첫 구동 시험' 을 마친 뒤 머지한다. 플래싱과 실물 시험은 사람이 한다.

## 구조

| 파일 | 내용 |
| --- | --- |
| `app/base_app.c` | 상태 기계, 명령 처리, 1 kHz 틱 (200 Hz 속도 루프, 100 Hz ODOM, 10 Hz STATUS), 고장 판정, 설정 |
| `app/wheel_ctrl.c` | 바퀴 하나의 피드포워드 + PI (적분 누적 제한), 가속 제한 |
| `app/base_port.h` | 하드웨어 경계 (앱은 이것만 부른다) |
| `port/base_port_stm32.c` | HAL 구현: 엔코더 TIM1·TIM3, PWM TIM4, µs 시각 TIM2, UART2 DMA, STBY·IN·LED, IWDG, INA226 알림 |
| `port/base_main.h` | `base_main_init()`, `base_main_loop()` (main.c 에서 부른다) |
| `../common/mcu_proto/` | 프레임·CRC (`mcu_frame.c`), 생성 메시지 헤더 (`mcu_messages.h`) |
| `test/test_base_app.c` | 호스트 테스트 (가짜 모터·엔코더·UART), `make check` 의 `scripts/check.d/firmware.sh` |
| `tools/make_version.sh` | git 커밋을 `fw_version.h` 로 (BASE_INFO) |

동작 요약

| 항목 | 값 |
| --- | --- |
| 상태 | DISABLED(STBY Low) → ENABLE → ENABLED(속도 루프) → 보호 동작 → FAULT(STBY Low, 래치) → CLEAR_FAULT → DISABLED. 켜질 때·리셋 뒤는 DISABLED |
| 명령 끊김 | BASE_CMD(또는 BASE_TEST)가 `CMD_TIMEOUT`(0.2 s) 없으면 목표 0 → 가속 제한으로 감속 정지. 상태는 그대로, STATUS 표시·횟수. 명령이 다시 오면 따른다 |
| 속도 | 1 kHz 로 카운터를 읽고, 200 Hz 로 20 ms 창 속도 추정 + PI. 목표는 `ACCEL_LIMIT` 로 따라간다. 목표 0 이면 duty 0 (단락 제동) |
| 고장 | 스톨: duty ≥ `STALL_DUTY` 인데 0.5 rad/s 보다 느림이 `STALL_TIME` 이어짐 · 엔코더(폭주): duty 와 반대로 2 rad/s 넘게 200 ms (부호·배선 이상) · 과전류: INA226 알림(B판, `ALERT_ENABLE`) · 프레임 오류: ENABLED 에서 CRC 오류 20개 연속 |
| 워치독 | IWDG 약 250 ms. 1 kHz 틱을 실제로 처리한 메인 루프에서만 갱신 (TIM2 가 멈춰도 재시작) |
| LED (LD2) | DISABLED 1 Hz 깜빡임 · ENABLED 켜짐 · FAULT 5 Hz 깜빡임 |

설정 (`BASE_CONFIG`, Pi 의 `robot/src/mm_bringup/config/base.yaml` 의 `mcu.*` 가 켜질 때 보낸다, DISABLED 에서만 적용)

| 이름 | 기본 | 범위 | 뜻 |
| --- | --- | --- | --- |
| KP · KI | 0.02 · 0.2 | 0~1 · 0~10 | PI [duty/(rad/s)] · [duty/rad] |
| FF_GAIN · FF_STATIC | 0.03 · 0.08 | 0~1 · 0~0.5 | 피드포워드 [duty/(rad/s)] · 정지 마찰 duty (이전 AMR 0.09) |
| ACCEL_LIMIT | 20 | 0.1~200 | 바퀴 각가속도 [rad/s²] (≈ 0.68 m/s²) |
| CMD_TIMEOUT | 0.2 | 0.05~1 | 명령 끊김 판단 [s] |
| MAX_DUTY | 0.6 | 0.05~1 | duty 상한 |
| STALL_DUTY · STALL_TIME | 0.3 · 0.5 | 0~1 (0 = 끔) · 0.05~5 | 스톨 판정 |
| MOTOR_SIGN_L·R · ENC_SIGN_L·R | +1 | ±1 | 모터 출력·엔코더 부호 (첫 구동 4단계) |
| ALERT_ENABLE | 0 | 0/1 | INA226 알림선 사용 (B판) |
| COUNTS_PER_REV | 1320 | 10~100000 | 바퀴 한 바퀴 카운트 (Pi 와 같게) |

## 프로젝트 만들기 (STM32CubeIDE, 사람)

1. 새 STM32 프로젝트: 보드 NUCLEO-F103RB, 기본값으로 주변장치 초기화하지 않음(빈 상태에서 시작).
2. CubeMX 설정은 base-wiring.md 8장 표 그대로. 더해서:
   - **TIM2**: 내부 클록, PSC 71, ARR 999, **NVIC 의 TIM2 global interrupt 켬**.
   - **USART2**: 921600 8N1, DMA 에 **USART2_RX (Circular)**·**USART2_TX (Normal)** 추가, **USART2 global interrupt 켬**.
   - **IWDG**: Prescaler 32, Reload 312 (LSI 약 40 kHz 기준 약 250 ms). **디버거로 멈추면 IWDG 가 리셋시킨다**(디버깅 중엔 꺼 둔다).
   - **GPIO**: PC9·PC8·PB12·PB11(IN), **PC5(STBY)** 출력 푸시풀 **초기 Low**, PA5(LD2). (B판) PB13·PB14 EXTI 하강 에지 + 풀업, NVIC EXTI15_10 켬.
   - SYS: Timebase Source 는 **SysTick 그대로** (TIM 으로 바꾸면 HAL_TIM_PeriodElapsedCallback 이 겹친다).
3. 소스 넣기: 프로젝트에 링크 폴더로 `firmware/base_fw/app`, `firmware/base_fw/port`, `firmware/common/mcu_proto` 를 추가
   (`test/` 는 넣지 않는다). Include 경로에 세 폴더를 더한다.
4. `Core/Src/main.c`:
   ```c
   /* USER CODE BEGIN Includes */
   #include "base_main.h"
   /* USER CODE BEGIN 2 */
   base_main_init();
   /* USER CODE BEGIN 3 */   /* while (1) 안 */
   base_main_loop();
   ```
5. 버전: 프로젝트 속성 → C/C++ Build → Settings → Build Steps → Pre-build 에
   `sh <저장소>/firmware/base_fw/tools/make_version.sh ../Core/Inc/fw_version.h`. `fw_version.h` 는 커밋하지 않는다.
6. 첫 빌드에서 경고·오류를 본다 (이 PC 에는 STM32 도구가 없어 링크까지는 못 해 봤다).

## 첫 구동 시험 (사람, base-wiring.md 10장 순서)

준비: **바퀴를 띄운다.** A판(전류 제한되는 직류 전원, 처음엔 낮게). Pi 에 이 브랜치 배포.

```bash
# Pi 터미널 1
ros2 launch mm_bringup base.launch.py
# Pi 터미널 2 (상태)
ros2 topic echo /base/status
```

| 단계 | 할 일 | 기대 결과 |
| --- | --- | --- |
| 1 | USB 만, 펌웨어 올리고 터미널 1 | `MCU 펌웨어 <커밋>`, `MCU 상태 DISABLED`, 설정 ACK. LD2 1 Hz 깜빡임. STBY(CN10-6) Low |
| 2 | 모터 전원 없이 바퀴를 손으로 앞으로 | `ros2 topic echo /odom/wheel` x 증가. 줄면 그 바퀴 `mcu.enc_sign_l`·`_r: -1.0` (base.yaml) 후 다시 |
| 3 | 모터 전원 넣고 `ros2 service call /base/enable std_srvs/srv/Trigger` | LD2 켜짐, 바퀴는 안 돈다 (명령 0) |
| 4 | `ros2 topic pub -r 10 /base/test_duty geometry_msgs/msg/Vector3 "{x: 0.15, y: 0.0}"` | **왼쪽만** 앞으로 천천히. 뒤로 돌면 Ctrl-C → disable → `mcu.motor_sign_l: -1.0` 후 다시. 오른쪽은 `{x: 0.0, y: 0.15}` |
| 5 | 4 를 돌리는 중 `ros2 service call /base/disable std_srvs/srv/Trigger` | 바로 풀린다 (자유 회전) |
| 6 | 다시 enable 후 4 를 돌리다 터미널 1 의 브리지를 강제로 죽인다 (`pkill -9 -f base_bridge.py`) | 0.2 s 뒤 멈춘다 (명령 끊김). USB 를 뽑아도 멈춘다 |
| 7 | 4 를 `0.4` 로 돌리며 바퀴를 손으로 잡는다 | 0.5 s 뒤 `faults: STALL_L` (LD2 5 Hz). `/base/clear_fault` → DISABLED |
| 8 | 루프: enable 후 `ros2 run mm_drivers base_teleop_key.py` 로 `w` 한 번 (0.05 m/s) | 두 바퀴가 같은 속도로 돈다. `/odom/wheel` twist ≈ 0.05. 떨리면 KP·KI 를 줄인다 |
| 9 | 바퀴를 내려 2 m 직진·360° 회전 | `mm_drivers` README '오도메트리 보정' |

결과는 날짜와 함께 이 README 에 적는다.

### 첫 구동 결과 (11/17, 바퀴 띄움, 펌웨어 f9c97070)

| 단계 | 결과 |
| --- | --- |
| 1 | 통과: 펌웨어 응답, `DISABLED`, 설정 ACK |
| 2 | 오른쪽 엔코더가 거꾸로 셌다 (오른쪽만 앞으로 굴리면 `linear.x < 0`, `angular.z < 0`) → `mcu.enc_sign_r: -1.0` |
| 3 | 통과 (`ENABLED`) |
| 4 | 왼쪽 0.15 에서 모터와 엔코더 방향이 어긋나 `ENCODER_L` 보호가 출력을 끄고 `FAULT` (2번, 보호는 맞게 동작). 모터 쪽을 뒤집어 해결 → `mcu.motor_sign_l: -1.0`. 그 뒤 양쪽 정상 |
| 5~8 | 하지 않음 |

시험하며 알게 된 것

- 고장은 MCU 에 남는다. 브리지를 다시 켜거나 DISABLE·ENABLE 을 보내도 풀리지 않고 `/base/clear_fault` (키보드 조종 `c`) 로만 풀린다.
- 브리지를 다시 켜면 MCU 는 `DISABLED` 로 보고된다. 시험 duty·`/cmd_vel` 전에 enable (키보드 `e`).
- Pi 에서 `base.yaml` 을 바로 고칠 때는 launch 가 읽는 `~/mm/current/robot/install/mm_bringup/share/mm_bringup/config/base.yaml` 을 고친다
  (`src/` 쪽은 빌드할 때만 복사된다). 정한 값은 저장소 `robot/src/mm_bringup/config/base.yaml` 에 넣어야 다음 배포에 남는다.

## 사람 검토 목록 (⚠️, 줄 단위)

- `app/base_app.c`: `outputs_off`, `enter_fault`, `handle_ctrl`, `on_frame`(목표·시험 duty), `check_cmd_timeout`,
  `check_motion_faults`, `control_step`, `base_app_rx`(프레임 오류 FAULT), `base_app_tick`(과전류), `base_app_alert_isr`
- `app/wheel_ctrl.c`: 전체 (PI, 적분 제한, 목표 0 처리)
- `port/base_port_stm32.c`: `base_port_set_output`(방향·PWM), `base_port_set_standby`, `base_main_loop`(IWDG 갱신 조건),
  `HAL_GPIO_EXTI_Callback`
- 파일 이름은 `.claude/safety-paths.txt` 패턴(`*motor_control*`, `*watchdog*` 등)을 피했다. AI 가 고치지 못하게 막는 훅이라,
  이 예외를 쓰려면 그 이름을 쓸 수 없었다 (11/16 사용자 선택). 머지 뒤 안전 코드 담당이 이름·위치를 정한다.
