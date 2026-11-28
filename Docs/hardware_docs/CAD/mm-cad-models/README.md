# MM 로봇 모듈 3D CAD 모음 (Fusion 360 배치용)

> **공개 저장소 안내:** 외부에서 받은 모델(제조사·GrabCAD·Printables·오픈소스 저장소)은 재배포 조건이 제각각이라 이 저장소에 넣지 않았습니다. 아래 표의 출처에서 직접 받아 같은 폴더 구조에 두세요. 저장소에는 팀이 직접 만든 모델(`직접 만듦`, `우리 설계`)만 있습니다.

2026-10-22 · 개정 E 부품 목록 기준 (10-23 NUCLEO 모델 교체). 차체 설계 때 모듈을 놓아 보기 위한 모음입니다.

## 정확도 표시

| 표시 | 뜻 |
| --- | --- |
| **실물** | 그 제품의 모델 |
| **치수 모델** | 제조사 도면 치수로 만든 모델 |
| **대체** | 크기와 종류가 비슷한 다른 제품. 구멍 위치·외형은 받은 실물로 확인 |
| **박스** | 공개 모델이 없어 치수로 만든 외곽 박스(`_ENVELOPE`). 배치 공간 확보용 |

- 단위는 모두 **mm**입니다.
- 박스·치수 모델은 바닥 z = 0, 가로·세로 중심이 원점입니다.

---

## 01_arm_SO101 (팔)

| 파일 | 부품 | 정확도 | 출처 · 라이선스 |
| --- | --- | --- | --- |
| `SO101_Assembly.step` | SO-101 팔 전체(서보 6개, 그리퍼, 어댑터 보드·장착판 포함) | 실물 | TheRobotStudio/SO-ARM100 · Apache-2.0 |
| `SO101_Base.step` | 팔 베이스(약 111 × 87 × 72) | 실물 | 같음 |
| `SO101_WaveShare_Mounting_Plate.step` | 서보 어댑터 장착판 | 실물 | 같음 |
| `STS3215_servo.step` | STS3215 서보 하나 | 실물 | 같음 |

- **그리퍼는 우리 설계에서 뺐습니다.** 조립 모델의 `Moving_Jaw_SO101`과 그리퍼 쪽 손목 부품은 숨기고, 그 자리에 드라이버 헤드를 그립니다.
- 팔 장착판의 구멍 위치는 `SO101_Base.step` 바닥면에서 뽑습니다.

## 02_compute (연산 보드)

| 파일 | 부품 | 정확도 | 출처 · 라이선스 |
| --- | --- | --- | --- |
| `RaspberryPi5.step` | Raspberry Pi 5 | 실물(Raspberry Pi 공식 기계 참조 모델) | earthtojake/step.parts 경유 · 저장소 MIT |
| `Waveshare_Bus_Servo_Adapter_A.step` | Waveshare 버스 서보 어댑터 (A) | 실물 | SO-101 조립 모델에서 이 보드만 뽑음 · Apache-2.0 |
| `NUCLEO-64_MB1136_light.step` | NUCLEO-F103RB (#1·#2) | **차체 배치용.** 아래 전체 모델에서 기판과 높은 부품 23개만 남김. 원점 = 기판 밑면의 MCU 쪽 왼쪽 모서리 | 직접 가공 |
| `NUCLEO-64_MB1136_full.step` | NUCLEO-F103RB와 같은 보드 | 실물(부품 전체, 974 솔리드, 92MB). 원래 F411RE 모델이지만 같은 MB1136 기판이라 MCU 각인만 다름 | GrabCAD "STM32 Nucleo-64"(shai rogel) · 라이선스 표시 없음 |
| `reference/NUCLEO-64_MB1136_PCB_only.step`, `reference/..._with_keepouts.step` | 이전 모델 (PCB + 높이 박스) | 실물 PCB. 구멍 위치가 위 모델과 같음 | ST 커뮤니티 첨부 + 직접 만든 박스 |
| `RaspberryPi5_with_Active_Cooler_Printables.step` | Pi 5 + 액티브 쿨러 | 실물에 가까운 모델(전체 약 89 × 57 × 22) | Printables 727155(Pyro_Industries) · 라이선스 표시 없음 |
| `USB-UART_CP2102_board.step` | 라이다용 USB-UART (CP2102) | 실물에 가까운 모델(16 × 21.6 × 4.3, 핀 헤더 없음) | GrabCAD "Silab CP2102 board USB-TTL" |

- **Pi 5 모델은 Y축이 위입니다.** Fusion에서 눕혀서 쓰세요.
- **쿨러를 단 높이는 `RaspberryPi5_with_Active_Cooler_Printables.step`으로 봅니다.** 이 파일은 단위가 m로 저장돼 있지만 Fusion은 그대로 mm로 맞춰 읽습니다.
- **NUCLEO 치수 (`_light` 원점 기준, 위에서 볼 때 ST-LINK가 +Y, USER 버튼이 왼쪽):**

  | 항목 | 값 (mm) |
  | --- | --- |
  | 기판 | 70 × 82.5 × 1.5. MCU 쪽 아래 가장자리는 가운데만 2mm 더 나와 있음 |
  | 고정 구멍 | **Ø3.2 3개** (X, Y) = (10.87, 54.57), (43.89, 2.50), (59.13, 53.30) |
  | 밑면 돌출 | 양옆 핀 헤더 8.0 → 서포트 10mm 이상 |
  | 윗면 높이 | 버튼 10.7(모델 기준, 실물 확인), 아두이노 헤더 8.6, 양옆 핀 헤더 8.4 |
  | 미니 USB | ST-LINK 쪽 끝에서 기판 밖으로 1.5 나옴. 케이블은 +Y 방향으로 꽂힘 |

- **두 모델(ST 커뮤니티 PCB, GrabCAD 전체)의 구멍 위치가 0.01mm까지 같습니다.** Ø3.2는 M3용 구멍이지만 M2.5 서포트도 들어갑니다(유격 약 0.7mm, 와셔 사용).

## 03_sensors (센서)

| 파일 | 부품 | 정확도 | 출처 · 라이선스 |
| --- | --- | --- | --- |
| `RealSense_D405_official.SLDPRT` | 손목 카메라 D405 | 실물(제조사 공식 CAD, SolidWorks 파트) | RealSense 공식 CAD(D400 카메라 묶음) |
| `RealSense_D405.stl` | 손목 카메라 D405 (42 × 42 × 23) | 실물(메시) | IntelRealSense/realsense-ros · Apache-2.0 |
| `Logitech_C920.step` | 머리 카메라 C920 (클립 포함) | 실물 | sci-bots/logitech-c920 · MIT |
| `CygLiDAR_D1_ENVELOPE_37.4x37.4x24.5.step` | 라이다 D1 | 박스 | 직접 만듦. 앞쪽 120° 시야는 따로 스케치 |
| `reference/LDROBOT_LD19_lidar_SUBSTITUTE.step` | 라이다 생김새 참고 | 대체(LD19, D1보다 약 9mm 높음) | Myzhar/ldrobot-lidar-ros2 · Apache-2.0 |
| `BNO055_GY-BNO055.stp` | IMU BNO055 (GY-BNO055) | 실물에 가까운 모델(21 × 12 × 3.2, 아직 안 산 부품이라 받으면 비교) | GrabCAD "GY-BNO055" |
| `reference/BNO055_Adafruit2472.step`, `reference/BNO055_Adafruit4646_STEMMA.step` | IMU BNO055 (Adafruit판) | 대체 | adafruit/Adafruit_CAD_Parts · MIT |

- **D405는 공식 SolidWorks 파트(`.SLDPRT`)를 쓰세요.** Fusion은 SolidWorks 파일을 바로 열 수 있습니다. STL은 예비입니다.
- **CygLiDAR D1은 공개 모델이 어디에도 없습니다.** 제조사(CygBot)도 뷰어와 매뉴얼만 제공합니다.

## 04_power (전원)

| 파일 | 부품 | 정확도 | 출처 · 라이선스 |
| --- | --- | --- | --- |
| `Holder_18650_x3_61x76x20.step` | 18650 3구 직렬 홀더 (팩 A·B·C 각 1) | 실물에 가까운 모델(61 × 76 × 20, 보유 홀더 사양 75~78 × 59~61 × 20~21과 거의 같음) | GrabCAD "18650 3-cell Holder" |
| `Cell_18650_65x18.4.step` | 18650 셀 | 실물 치수 | earthtojake/step.parts · MIT |
| `Pack_3S_18650_holder_ENVELOPE_78x61x21_with_cells.step` | 3구 홀더 + 셀 3개 | 박스 + 셀 | 직접 만듦. 빠른 자리 잡기용 |
| `BMS_3S_20A_HW-375.step` | 3S 20A BMS (HW-375) | 실물에 가까운 모델(58.7 × 20 × 3.6) | GrabCAD "18650 Lithium Battery BMS 3S 20A (HW-375 Rev 2.0)" |
| `INA226_screw_terminal.step` | INA226 모듈(나사 단자형) | 실물에 가까운 모델(27 × 20.5 × 14) | GrabCAD "INA 226"(Hallo) |
| `XT30U-M_male_cable.step` | XT30U 수 (전선용) | 실물 | zhbi98/kicad-libs · MIT |
| `XT30U-F_female_cable.step` | XT30U 암 (전선용) | 실물 | nasa-jpl/open-source-rover · Apache-2.0 |
| `ROMOSS_PEA40Pro_powerbank_ENVELOPE_169.5x81.5x44.step` | 보조배터리 | 박스 | 직접 만듦 |
| `ORICO_MH4PU-P_USB3_hub_ENVELOPE_89x46x23.step` | USB 허브 | 박스 | 직접 만듦. 클램프는 빠져 있음 |
| `conditional/PD_trigger_ZY12PDN.step` | PD 트리거(조건부) | 같은 종류 보드(ZY12PDN, 15 × 30.6 × 4.2) | GrabCAD "USB-C PD board ZY12PDN" |
| `conditional/Buck_XL4016_module.step` | 5V 강압(조건부) | 대체(XL4016 8A급 모듈, 65 × 47 × 23.5) | GrabCAD "Modulo XL4016" |
| `reference/Holder_18650_x3_alt_60x78x26.step`, `.f3d` | 다른 3구 홀더 | 대체(높이 26.5) | GrabCAD "Battery Holder 18650 x3 Cells". `.f3d`는 Fusion 원본 |
| `reference/Holder_18650_x3_SUBSTITUTE_SMD_61x86x19.stp` | PCB용 3구 홀더 | 대체 | KiCad 데모 프로젝트 · GPL-3.0 |
| `reference/Holder_18650_x1_*.step` | 1구 홀더 2종 | 대체 | KiCad 3D 라이브러리 · CC-BY-SA 4.0(예외 조항) |
| `reference/USB3_hub_4port_Atolla_SIMILAR_123x43x24.step` | 4포트 USB 3.0 허브 | 비슷한 제품(ORICO보다 길이가 김) | GrabCAD "Atolla USB 3.0 Hub 4 Port" |

- **ORICO 허브는 박스가 기준입니다.** Atolla는 생김새 참고용이고, 길이가 34mm 더 깁니다.
- GrabCAD 모델은 올린 사람의 이용 조건을 따릅니다. 팀 내부 설계용으로 쓰고 다시 배포하지 않습니다.

## 05_tool_head (손끝·툴 세터)

| 파일 | 부품 | 정확도 | 출처 · 라이선스 |
| --- | --- | --- | --- |
| `KW11-3Z_microswitch_DIMENSIONED_lever16.8.step` | 툴 세터·설비 원점 스위치 KW11-3Z | 치수 모델(몸통 20 × 6.4 × 9.8, 구멍 Ø2.5 간격 9.5, 레버 16.8) | 제조사 도면 치수(RobertCoop/openscad-mcp, MIT)로 직접 만듦. 단자는 빠져 있음 |
| `Bit_holder_1-4in_60mm_SIMPLE_OD13.step` | 1/4인치 자석 비트 홀더 60mm | 단순 모델(육각 6.35 + 지름 13 몸통, 바깥지름 실측) | 직접 만듦 |
| `ToolChanger_v1/Coupling_with_Spacer5.6.stl` | 툴체인저 v1 결합부 + 스페이서 5.6 mm (출력용) | 우리 설계(44.0 × 46.0 × 37.6) | 직접 만듦 |
| `ToolChanger_v1/ToolHead.stl` | 툴체인저 v1 도구 머리 (출력용) | 우리 설계(41.6 × 36.0 × 63.0) | 직접 만듦 |

- KW11-3Z는 흔히 "28 × 16 × 10"으로 적혀 있지만, 그건 더 큰 V-15 계열입니다. 이 스위치는 20 × 6.4 × 9.8입니다.
- 툴체인저 v1의 설명과 소켓 길이는 [`ToolChanger_v1/README.md`](05_tool_head/ToolChanger_v1/README.md)에 있습니다.

## 90_equipment_reference (모형 설비, 참고)

차체 설계에는 필요 없고, 설비 시험대를 그릴 때 씁니다. 원점 스위치는 `05_tool_head`의 KW11-3Z와 같습니다.

| 파일 | 부품 | 정확도 | 출처 · 라이선스 |
| --- | --- | --- | --- |
| `NEMA17_with_connector.step` | NEMA17 | 대체(일반형) | FreeCAD-library · CC-BY 3.0 |
| `KP08_pillow_block.step` | 필로우 블록 KP08 | 실물 규격 | 같음 |
| `T8_leadscrew_150mm.step`, `T8_flange_nut.step` | T8 리드 스크류 150mm, 플랜지 너트 | 대체(길이·리드는 받은 부품 기준) | 같음 |
| `ADXL345_GY-291.step` | 설비 가속도계 GY-291 | 실물 | usini/usini_kicad_sensors · CC0(README 표기) |

---

## GitHub 밖에서 받은 것 (브라우저)

| 부품 | 받은 곳 | 상태 |
| --- | --- | --- |
| RealSense D405 | RealSense 공식 CAD(D400 카메라 묶음) | 넣음 (`.SLDPRT`) |
| Pi 5 + 액티브 쿨러 | Printables 727155 | 넣음 |
| NUCLEO-64 (MB1136) | GrabCAD "STM32 Nucleo-64" (부품 전체) + ST 커뮤니티 첨부 STEP (PCB) | 넣음 |
| INA226 (나사 단자형) | GrabCAD "INA 226" | 넣음 |
| GY-BNO055, CP2102 보드 | GrabCAD | 넣음 |
| 3구 홀더 2종, 3S 20A BMS(HW-375), ZY12PDN, 4포트 USB 3.0 허브(비슷한 제품), XL4016 | GrabCAD | 넣음 |

**어디에도 공개 모델이 없는 것:** CygLiDAR D1, ROMOSS 보조배터리, ORICO 허브. 지금 박스로 두고, 받으면 실측해서 고칩니다.

## 찾아본 곳

- **GitHub 부품 카탈로그(파일 목록 전체 검색):** FreeCAD-library, step.parts, Adafruit_CAD_Parts, KiCad 3D 라이브러리 미러, SparkFun 3D_Models, Seeed OPL, usini 센서 라이브러리, NopSCADlib, PartCAD 색인
- **GitHub 프로젝트:** SO-ARM100, realsense-ros, mjbots, NASA JPL 오픈소스 로버, LDROBOT ROS2 드라이버, KiCad 모듈 라이브러리 등
- **GitHub 밖:** 제조사 공식(Raspberry Pi, ST, RealSense, Waveshare, Amass, CygBot), GrabCAD, Printables, Thingiverse, 3D ContentCentral, SnapEDA, McMaster, MISUMI

## 없는 것

| 부품 | 대신 |
| --- | --- |
| 바퀴·모터·엔코더·모터 드라이버·캐스터 | 기존 AMR CAD |
| 비트 3종 | 팀원 담당 |
| 드라이버 헤드, 비트 랙, 툴 세터 받침 | 우리가 설계할 부품 |
| M2.5 서포트, 볼트 | Fusion의 McMaster-Carr 부품 넣기로 |

## Fusion에서 쓰는 법

1. **STEP:** 데이터 패널에 올린 뒤 디자인에 `삽입(Insert into Current Design)`합니다. 조립 STEP은 부품 구조가 그대로 들어옵니다.
2. **STL:** `삽입 → 메시 삽입`에서 단위를 **mm**로 고릅니다. 간섭 확인만 하면 메시 그대로 써도 됩니다.
3. **박스(`_ENVELOPE`)는 자리 잡기용입니다.** 실물을 받으면 실측으로 치수를 고치거나 실물 모델로 바꿉니다.
4. **대체 모델은 외형이 다릅니다.** 고정 구멍은 실물로 다시 잽니다.

## 라이선스 메모

- 각 파일은 원래 저장소의 라이선스를 따릅니다(위 표).
- CC-BY 3.0(FreeCAD-library), CC-BY-SA 4.0(KiCad·SparkFun), GPL-3.0(KiCad 데모 3구 홀더)은 다시 배포할 때 출처 표시와 같은 라이선스 유지가 필요합니다. 팀 내부 설계용이면 이 README가 출처 표시입니다.
