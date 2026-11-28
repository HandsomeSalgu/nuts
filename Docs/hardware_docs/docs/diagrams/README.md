# 다이어그램 목록 (개정 E · 2026-10-22)

각 그림은 PNG(2배 해상도, 흰 배경)와 SVG(벡터, 확대해도 선명) 두 형식으로 들어 있습니다.

| 파일 | 내용 | 원본 위치 |
| --- | --- | --- |
| `hw-01-power-wiring` | 로직 전원(보조배터리 USB-C PD → Pi 5, USB-A → USB 허브, 조건부 PD 트리거 + 5V 강압), 구동 전원(3S 팩 A·B·C(셀 + BMS) → XT30 → INA226 → 바퀴 A·B·팔), 별 접지, 정지 세 겹(자체 보호 · 소프트웨어 정지 · XT30 분리). 하드웨어 비상정지·퓨즈 없음 | `hardware-wiring.html` 그림 1 · `hardware-architecture.md` 6-1, 6-2 |
| `hw-02-signal-wiring` | Pi 5 포트별 연결(USB·UART·I2C·GPIO), USB 허브(라이다·NUCLEO #2), GPIO(툴 세터 입력 하나), I2C(INA226 ×3), 서보 버스(팔 서보 1~5, 5 = 주축 → 드라이버 헤드) | `hardware-wiring.html` 그림 2 · `hardware-architecture.md` 2 |
| `hw-03-external-comms` | 시연 망: 전용 공유기, 로봇(무선), 관제 PC 로컬 서버, GPU PC, 모형 설비(NEMA17 리드 스크류 이송축 · 원점 스위치 · 가속도계 ×2) ↔ 게이트웨이(진동 블록 · 운전 명령), 시연 경로 밖(EC2·H100) | `hardware-wiring.html` 그림 3 · `hardware-architecture.md` 9 |
| `sw-01-overview` | 소프트웨어 전체 구성(L1 MCU·서보, L2 로봇 Pi 층, 관제 PC, GPU PC). 설비 게이트웨이가 설비 운전 명령을 중계 | `software-architecture.md` 2 |
| `sw-02-firmware-layers` | 펌웨어 두 대(base_fw·equip_fw: 원점·왕복·주차)와 공용 mcu_proto, 메시지 정의 생성 흐름 | `software-architecture.md` 4-2 |
| `sw-03-bit-change-state-machine` | 비트 교환 상태 기계(NO_BIT → ORIENT → RETURN → CHECK_EMPTY → PICK → MEASURE → BIT_READY, 고장 FAULT) | `software-architecture.md` 5-3 · `hardware-architecture.md` 5-4 |
| `sw-04a-ros2-navigation-flow` | ROS 2 주행 흐름(센서 → 위치 추정 → 주행·도킹 → 안전 → 바퀴) | `software-architecture.md` 6-1 |
| `sw-04b-ros2-task-flow` | ROS 2 작업·연결 흐름(임무 → 스킬 → MoveIt·bit_manager → arm_controller·spindle_controller → 버스 드라이버, 정책 브리지, 외부 연결) | `software-architecture.md` 6-1 |
| `sw-05-robot-modes` | 로봇 모드 상태 기계(모든 모드에서 들어가는 `STOP` = 소프트웨어 정지) | `software-architecture.md` 6-4 |
| `sw-06-mission-sequence` | 점검·정비 한 번의 흐름(InspectBolts, 설비 정지 → 정비 지시에 bit_id, 차체 위 랙에서 ChangeBit, 설비 정지 재확인, 재가동 → 판단4, 오경보 분기) | `software-architecture.md` 6-5 |
| `sw-07-tf-tree` | 좌표계(TF) 트리(`bit_rack` → `pocket_{n}`, `tool_setter`, 4번 링크의 손목 카메라, `tool0` → `tool_tcp` 동적, 설비·볼트 마커 좌표) | `software-architecture.md` 6-7 |

- **HW·SW 그림 모두** 같은 방식(직각 선, 장치 박스, 선 색 구분)으로 직접 그린 SVG입니다. HTML 문서(`hardware-architecture.html`, `software-architecture.html`, `hardware-wiring.html`)에 들어 있는 그림과 같습니다.
- **HW 선 색:** 빨강 = 구동 전원(3S 팩), 주황 = 로직 전원(보조배터리 5V), 파랑 = USB, 청록 = 시리얼, 보라 = GPIO·I2C·PWM·엔코더, 회청색 = 네트워크(유선), 점선 = 무선·조건부·시연 경로 밖.
- **SW 선 색:** 보라 = 명령·제어, 파랑 = 상태·데이터(점선은 응답·결과), 회청색 = 외부 통신(점선은 조건부·시연 경로 밖), 청록 = MCU 시리얼 프레임, 빨강 = 안전·정지·고장, 검정 = 상태 전이·구조.
- **md 문서:** GitHub에서 바로 보이도록 같은 내용을 mermaid 코드로도 남겨 두었습니다. 모양은 다르지만 내용은 같습니다.
