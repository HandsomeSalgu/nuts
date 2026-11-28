# 소프트웨어 아키텍처 (로봇 측 + 설비 감시)

프로젝트: 공장 설비 자율 보전 이동형 매니퓰레이터
개정 E · 2026-10-22 (개정 D 2026-10-20, 개정 C 2026-10-19, 개정 B 2026-10-15, 개정 A 2026-10-13) · 기준 문서: `hardware-architecture.md`, `hardware-wiring.html`, 팀 요구사항 문서(FR·NFR·C·D 번호)

---

## 0. 범위

- **다루는 것:** 로봇과 모형 설비 위에서 도는 소프트웨어 전부입니다.
    - **L1 MCU·서보:** NUCLEO 두 개의 펌웨어(차체 `base_fw`, 모형 설비 `equip_fw`). 서보(STS3215) 안의 MCU는 직접 프로그램하지 않고 레지스터 설정(운전 모드, 토크 제한)만 씁니다.
    - **L2 로봇 컴퓨터:** Raspberry Pi 5 위의 ROS 2
    - **설비 게이트웨이:** 관제 PC에서 도는 진동 분석 프로그램(7장)
- **경계만 다루는 것:** 백엔드·DB·관제 웹·사전 검증 서비스·학습·시뮬레이션. 이들과 주고받는 형식과 **누가 무엇을 판단하는지**만 정합니다(3장, 11장, 12장).
- **읽는 법:** 각 장은 하드웨어 문서의 같은 장치를 따라갑니다. 장치 하나마다 그 장치를 담당하는 소프트웨어가 하나씩 있습니다.
- **수치:** 이 문서는 새 성능 목표값을 정하지 않습니다. 측정해서 채울 값은 **실측**으로 적었고, 성공 판정 수치는 팀 결정 D1을 따릅니다. 표에 남은 주기 값은 개정 A의 초기값입니다.
- **개정 E에서 바뀐 것:**
    - **모형 설비가 리드 스크류 이송축입니다.** `equip_fw`가 원점 잡기·왕복·주차를 하고, 위치를 스텝 수로 셉니다. 원점 스위치가 하나 늘었습니다(4-5).
    - 설비 메시지: `EQ_CTRL`·`EQ_POS` 추가, `EQ_CMD`에 원점·왕복·주차, `EQ_BLOCK`에 운동 상태·방향(4-3).
    - 게이트웨이는 **등속 블록만, 방향·속도별 기준선**으로 분석하고, 센서별 특징값과 S_A/S_B 변화 비를 냅니다(7장, `docs/vibration-measurement.md`).
    - **설비 운전 명령 경로:** 서버 → MQTT `.../equipment/{equipmentId}/cmd` → 게이트웨이 → NUCLEO #1. 서버 작업 상태에 **설비 정지·재가동**이 들어갑니다(3-3, 6-5, 11-2).
    - **로봇 쪽 확인:** `AlignToBolt`·`FastenBolt`는 설비가 `DISABLED`일 때만 시작합니다(6-2).
    - 연산 기기별로 맡는 일은 `docs/compute-roles.md`에 한 장으로 모았습니다.
- **개정 D에서 바뀐 것:**
    - 하드웨어 비상정지 회로, 팩 퓨즈, PC817 상태 읽기를 뺐습니다. 팩 보호는 BMS가 맡습니다(하드웨어 문서 6장).
    - 로봇 모드 `ESTOP` → **`STOP`**(소프트웨어 정지)입니다. 관제 웹의 정지 버튼(즉시 명령 `stop`)으로 들어가고, `clearStop`으로 풉니다(6-4).
    - `safety_io` 노드와 `/safety/estop` 토픽을 없앴습니다. 정지 상태는 `/robot/state`의 mode = `STOP`입니다.
    - 주축(5번 관절)은 **다회전 스텝 모드**를 우선합니다(5-1).
    - 맨 아래 보호는 MCU·서보 자체 보호입니다. 최후 수단은 사람이 **XT30을 뽑는 것**입니다(3-1).
- **개정 C에서 바뀐 것:**
    - 도구 교환기와 도구 모듈을 없앴습니다. 손끝은 드라이버 헤드 하나로 고정하고, **비트만** 차체 위 비트 랙에서 바꿉니다(비트 교환식 ATC, 5장).
    - 그리퍼를 떼어 냈습니다. 서보는 5개(ID 1~5)이고, **5번 관절(손목 회전)이 주축**입니다.
    - 비트 식별은 포켓 표, 장착 확인은 툴 세터 길이 측정입니다. `tool_manager` → `bit_manager`, `ChangeTool` → `ChangeBit`(5장, 6-3).
    - 체결 볼트가 3종(모두 M4)이 됐습니다. 볼트마다 쓸 비트는 서버의 체결 볼트 표가 정합니다(3-2, 6-5).
    - 설비 구동을 NEMA17 스텝 모터로, 설비 가속도계를 2개로 바꿨습니다(4-5, 7장). (센서 자리는 개정 E에서 바뀜)
    - 구동 전원(팩 A·B·C)과 로직 전원(보조배터리)을 따로 둡니다(하드웨어 문서 6장). 이때 넣은 비상정지 회로는 개정 D에서 뺐습니다.
    - 개정 B에서 공구 MCU(`tool_fw`)를 없앤 것은 그대로입니다. 손목에는 전기 부품이 없습니다.

---

## 1. 설계 원칙

| # | 원칙 | 적용 |
| --- | --- | --- |
| 1 | **장치 하나 = 담당 소프트웨어 하나** | 서보 버스는 버스 드라이버 하나만 엽니다. 팔(관절 1~4)과 주축(관절 5)이 같은 드라이버를 거치고, LeRobot도 버스를 직접 열지 않습니다. MCU·카메라·GPIO도 각각 한 노드만 엽니다 |
| 2 | **의존은 아래로만** | 임무 → 스킬 → 드라이버 → 하드웨어. 드라이버는 임무를 모르고, 스킬은 어느 설비인지 몰라도 동작합니다 |
| 3 | **계약 먼저** | MCU 프레임, ROS 2 메시지, MQTT JSON, 비트 표 형식을 먼저 정하고, 가짜 구현으로 각 파트가 동시에 개발합니다 |
| 4 | **실물·시뮬레이션·가짜를 갈아 끼운다** | 드라이버 층만 바꾸면 위쪽 코드는 그대로 동작합니다(8장) |
| 5 | **모르면 멈춘다** | 모든 명령에 제한 시간이 있고, 시간을 넘기면 정지가 기본값입니다 |
| 6 | **판단마다 주인 하나** | 필요한 정보를 다 가진 가장 낮은 계층이 정합니다(3장) |
| 7 | **빠른 루프는 Pi에 두지 않는다** | 속도·위치 루프와 즉시 보호는 MCU·서보 안에 있습니다. Pi는 늦어도 사고가 나지 않는 일만 합니다 |
| 8 | **설정과 버전은 한 곳에** | 보정값·비트 표는 git의 설정 파일에 둡니다. 펌웨어·소프트웨어·비트 표·기준선·모델 버전을 모든 결과 기록에 함께 남깁니다 |

---

## 2. 전체 구성

```mermaid
flowchart TB
  subgraph CPC["관제 PC · 로컬 서버 · 유선"]
    GW["설비 게이트웨이 · FFT · 특징값 · 이상 점수"]
    SRV["MQTT 브로커 · 백엔드(Spring Boot) · DB · 업무 판단"]
    WEB["관제 웹 · 3D 트윈 · 승인·중단 · 사전 검증(MoveIt)"]
  end
  GPU["GPU PC · RTX 5080 · 유선<br/>정책 서버(조건부) · Gazebo · Isaac Sim/LeIsaac"]
  OFF["시연 경로 밖<br/>EC2 개발·스테이징 · H100 학습 · Cosmos 증강(Could)"]
  subgraph L2["L2 로봇 컴퓨터 · Pi 5 · ROS 2 Jazzy"]
    CON["외부 연결 층"]
    MIS["임무 층"]
    SKL["스킬 층"]
    EST["추정·인식 층"]
    DRV["드라이버 층"]
    SAFE["안전 감시"]
  end
  subgraph L1["L1 MCU·서보"]
    EFW["equip_fw · NUCLEO #1 · 모형 설비"]
    BFW["base_fw · NUCLEO #2 · 차체"]
    SRVO["서보 MCU · STS3215 · 팔 5개(5번 = 주축)"]
  end
  EHW["설비 스텝 모터 · 원점 스위치 · 설비 가속도계 ×2"]
  RHW["바퀴 모터 · 엔코더 · 서보 · 라이다 · 카메라 · IMU · 툴 세터"]

  GPU -.->|sim-01 · 같은 MQTT 계약| SRV
  SRV <-->|MQTT · 지시·상태·이벤트| CON
  WEB <-->|HTTP · 영상 · 근거 이미지| CON
  GPU <-.->|관측 ↔ 동작 묶음 · 조건부| CON
  GW <-->|USB 시리얼 · 블록 프레임| EFW
  SRV -->|MQTT · 설비 운전 명령| GW
  CON -->|명령| MIS
  MIS -->|명령| SKL
  SKL -->|명령| DRV
  DRV -->|센서| EST
  EST -->|위치·좌표| SKL
  SKL -->|결과| MIS
  MIS -->|상태·이벤트| CON
  SAFE -.->|정지·속도 제한| DRV
  DRV <-->|USB 시리얼 · CAN 프레임 모양| BFW
  DRV <-->|TTL 반이중 버스| SRVO
  DRV <-->|USB · GPIO| RHW
  EFW <--> EHW
  BFW <--> RHW
  SRVO <--> RHW
```

그림 파일: `diagrams/sw-01-overview.png`

| 층 | 어디서 | 하는 일 | 언어 |
| --- | --- | --- | --- |
| L1 MCU·서보 | NUCLEO #2, NUCLEO #1, 서보 MCU | 바퀴 속도 루프, 설비 스텝 펄스·원점·왕복, 엔코더 세기와 측정 시각, 가속도 샘플링, 명령 타임아웃, 즉시 보호. 서보는 위치·속도 루프와 토크 제한 | C(STM32 HAL·LL), 서보는 레지스터 설정만 |
| 드라이버 층 | Pi 5 | 장치와 ROS 2 사이 변환 | C++(ros2_control), Python |
| 추정·인식 층 | Pi 5 | 로봇 위치, 설비 좌표, 비트 상태 | 기존 패키지 + Python |
| 스킬 층 | Pi 5 | 주행·도킹, 비트 교체, 볼트 확인, 체결, 수납 같은 단위 동작 | C++·Python 액션 서버 |
| 임무 층 | Pi 5 | 지시를 행동 트리로 실행, 모드 관리, 로컬 실행 모드 | BehaviorTree.CPP, Python |
| 외부 연결 층 | Pi 5 | 서버·관제 웹·정책 서버와 통신, 기록 | Python |
| 안전 감시 | Pi 5 | 정지(STOP 모드) 적용, 응답 감시, 주행 중 팔 수납 확인, 속도 상한 | C++ |
| 설비 게이트웨이 | 관제 PC | 진동 블록 수신 → 등속 블록 골라 스펙트럼 → 특징값·이상 점수 → MQTT. 서버의 설비 운전 명령을 NUCLEO #1로 중계 | Python |
| 서버 쪽 | 관제 PC, GPU PC | 백엔드·DB·관제 웹·사전 검증, 정책 서버·시뮬레이션 (이 문서는 경계만) | Java(Spring Boot) 등 |

- **로봇 밖으로 나가는 길은 외부 연결 층 하나입니다.** ROS 2 통신(DDS)은 로봇 안에서만 씁니다(`ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`). 밖과는 MQTT, HTTP, 정책 서버 연결, (디버그) foxglove_bridge만 씁니다.
- **설비 MCU는 로봇에 붙지 않습니다.** NUCLEO #1은 관제 PC의 설비 게이트웨이에 USB로 붙습니다. 로봇이 움직이거나 꺼져도 설비 감시는 계속됩니다.
- **시뮬레이션 로봇(sim-01)** 은 GPU PC의 Gazebo에서 돌고, 실물 로봇과 같은 MQTT 계약으로 서버에 붙습니다(8장).

---

## 3. 판단 계층

### 3-1. 누가 무엇을 정하나

| 계층 | 위치 | 정하는 것 | 결정권 |
| --- | --- | --- | --- |
| 업무 판단 | 서버(백엔드) | 판단1 출동 여부, 판단2 실제 문제인지(+ 운영자 승인), 판단4 작업 마감(진동이 기준선으로 돌아왔는지), 필요한 비트(체결 볼트 표), **설비 정지·재가동 시점** | 있음 |
| 근거 분석 | 설비 게이트웨이, (선택) AI 분석 | 진동 특징값·이상 점수, 영상 분석 | **없음**(근거만 냄) |
| 실행 판단 | 로봇 Pi 5 | 경로·도킹·비트 교체 순서·스킬 실행, 판단3 단계 안 재시도(정해진 횟수 후 서버에 보고), 통신 단절 시 동작, 현장 근거 수집과 1차 판정 | 지시 범위 안에서 |
| 반사 | NUCLEO·서보 MCU | 속도·위치 루프, 명령 타임아웃 정지, 과부하 보호, 토크 제한 | 즉시 |

하드웨어 비상정지는 없습니다(개정 D). 최후 수단은 사람이 XT30을 뽑는 것입니다.

**원칙**

- 필요한 정보를 다 가진 **가장 낮은 계층**에서 정합니다. 마감 시간이 짧은 판단일수록 아래로 내립니다.
- 네트워크가 끊겨도 로봇은 안전해야 하고, 지금 단계를 마치거나 멈춥니다.
- 서버가 로봇을 실시간으로 조종하지 않습니다. 서버는 지시를 보내고 결과를 받습니다.
- 판단마다 주인은 하나입니다. 예를 들어 "볼트가 풀렸다"는 게이트웨이(진동)와 로봇(토크 마킹 영상)이 근거를 내고, 결론은 서버가 냅니다.

### 3-2. 지시 방식 (VDA 5050 방식)

- **지시(order) 안에는 조건 분기가 없습니다.** 로봇은 받은 단계 목록을 순서대로 실행하고 결과를 보고합니다. 다음에 할 일은 서버가 결과를 보고 **새 지시**로 보냅니다. 예: 점검 지시 → 근거 보고 → 정비 지시 또는 복귀 지시.
- **즉시 명령(instantActions):** 일시정지·재개·취소·정지·정지 해제(`pause`·`resume`·`cancel`·`stop`·`clearStop`). 관제 화면의 작업 중단(FR-23)과 정지 버튼이 여기에 해당합니다. `stop`은 로봇 모드를 `STOP`으로 바꿉니다(6-4).
- **비트 지정:** 정비 지시에 필요한 비트(`bit_id`)를 담습니다. 서버는 자기 **체결 볼트 표**에서 그 볼트의 `bit_id`를 찾고, `ChangeBit` 단계를 넣습니다(FR-06).
    - 로봇에 이미 그 비트가 달려 있으면 `ChangeBit`은 바로 성공입니다. 그래서 서버는 늘 교체 단계를 넣어도 되고, 지시 안에 분기가 필요 없습니다.
- **단계 기록:** 로봇은 단계마다 시작·종료 시각, 결과 코드, 사용 비트를 이벤트로 보냅니다(FR-07, FR-20).

### 3-3. 작업 상태: 서버와 로봇의 분담 (D10 입력)

서버의 작업 상태와 로봇의 지시 실행 상태를 따로 둡니다. 아래 표는 D10(작업 상태 모델) 결정을 위한 제안이며, 상태 이름은 백엔드 담당이 정한 것을 따릅니다.

**서버 작업 상태**

| 서버 작업 상태 | 들어가는 조건 | 판단 주인 | 그동안 로봇 |
| --- | --- | --- | --- |
| 이상 감지 | 게이트웨이 이상 점수가 임계값을 넘고 지속 | 게이트웨이(근거) → 서버 | 다른 일 또는 대기 |
| 점검 지시 | 판단1: 출동 결정 | 서버 | 지시 수신·수락 |
| 현장 확인 | 로봇이 지시 수락 | 로봇(실행) | 이동 → 도킹 → 볼트 확인(`InspectBolts`) |
| 근거 보고 | 로봇 결과 이벤트와 근거 이미지 도착 | 로봇(1차 판정) | 도킹한 채 대기 |
| 판정 | 서버가 진동 근거와 현장 근거를 함께 봄 | 서버(판단2) | 대기 |
| └ 오경보 종료 | 현장 확인 결과 이상 없음 → "이상 없음"으로 종료, 오경보로 기록 | 서버 | 복귀 지시 실행 |
| 승인 | 실제 문제로 판정 | 운영자(관제 화면) | 대기 |
| 사전 검증 | 승인됨 → 정차 자세 도달성·충돌 확인(FR-24) | 사전 검증 서비스(트윈) | 대기 |
| **설비 정지** | 사전 검증 통과 → 설비 명령 `PARK` → `DISABLE`. 설비 `state`가 `DISABLED`가 될 때까지 | 서버(명령), 게이트웨이(중계) | 대기 |
| 정비 지시 | 설비 `DISABLED` 확인 | 서버 | 지시 수신·수락 |
| 작업 | 로봇이 지시 수락 | 로봇(실행) | 설비 정지를 한 번 더 확인 → 비트 교체 → 정렬 → 체결 |
| **설비 재가동** | 로봇이 결과 OK 보고 → `ENABLE` → `HOME` → `RUN`(기준선 속도) | 서버(명령), 게이트웨이(중계) | 대기(도킹한 채) |
| 결과 확인 | 재가동 뒤 등속 구간 측정이 몇 번 쌓임 | 서버(판단4) | 대기 |
| 마감 | 진동이 기준선으로 돌아옴 | 서버 | 복귀 지시 실행 |
| 실패 → 사람 개입 | 로봇 실패 보고(재시도 초과), 사전 검증 실패, 설비 고장, 기준선 미복귀 | 서버 → 운영자 | 안전 자세로 정지·대기. 설비는 `DISABLED` 유지 |

**로봇 지시 실행 상태** (지시 하나마다)

| 로봇 상태 | 의미 |
| --- | --- |
| 수신 | 지시 JSON 형식 검사 |
| 수락 · 거절 | 모드·인터록·비트 표(지시한 `bit_id`가 있는지)를 보고 결정, `state`로 보고. 설비 정지 여부는 수락 때가 아니라 `AlignToBolt`·`FastenBolt` 시작 때 확인 |
| 실행 중(단계 n) | 단계마다 시작·종료 이벤트 |
| 단계 재시도 | 판단3: 정해진 횟수 안에서 같은 단계를 다시 함 |
| 일시정지 | 즉시 명령, 또는 통신 단절(지금 단계를 마친 뒤) |
| 완료 | 모든 단계 성공 |
| 실패 | 재시도 초과 → 실패 단계·코드 보고, 안전 자세 |
| 취소 | 즉시 명령 cancel |

---

## 4. 펌웨어 (L1)

### 4-1. MCU를 두는 이유와 하는 일

- **이유 세 가지**
    - **제때(결정성):** 정해진 주기를 지킵니다.
    - **직접(전용 주변장치):** 타이머 엔코더 모드, 타이머 출력 비교(스텝 펄스), PWM, FIFO 인터럽트처럼 하드웨어가 직접 세고 냅니다.
    - **혼자서도(고장 격리):** Pi가 멈춰도 모터를 멈출 수 있습니다.
    - RTOS는 이 중 "제때"만 해결하므로 쓰지 않습니다.
- **MCU가 하는 일:** 빠른 루프, 신호 입출력과 측정 시각, 즉시 보호(래치), 명령이 끊기면 정지(통신 감시·IWDG·기본값 정지), 작은 상태 기계(CiA 402를 줄인 DISABLED·ENABLED·FAULT).
- **하지 않는 일:** 판단·계획·인식.
- 하드웨어 차단이 없으므로(개정 D), Pi가 멈췄을 때 바퀴를 세우는 **MCU 명령 타임아웃 정지**가 더 중요해졌습니다.
- **손목에는 MCU도 전기 부품도 없습니다.** 주축(5번 관절)도 팔과 같은 버스 서보이고, 자기 MCU로 위치·속도 루프와 토크 제한을 처리합니다.

| 보드 | 펌웨어 | 붙는 곳 | 역할 |
| --- | --- | --- | --- |
| NUCLEO #2 (F103RB) | `base_fw` | Pi 5 USB | 차체 바퀴 |
| NUCLEO #1 (F103RB) | `equip_fw` | 관제 PC USB | 모형 설비 스텝 모터(원점·왕복), 원점 스위치, 설비 가속도계 2개 |
| WB55RG, WL55JC1 (개인 보유) | 없음 | | 예비. WB55RG는 BLE 대안 후보 |

### 4-2. 공통 구조

두 보드 모두 RTOS 없이 **타이머 틱 + 주기별 작업** 구조로 만들고, STM32CubeIDE + HAL로 직접 작성합니다. `mcu_proto`와 HAL 구조는 같고, app과 drivers만 다릅니다.

```mermaid
flowchart TB
  YAML["interfaces/mcu/messages.yaml · 메시지 정의 원본 하나"]
  subgraph B["base_fw · NUCLEO #2 · 차체"]
    BAPP["app · 상태 기계(DISABLED·ENABLED·FAULT) · 바퀴 속도 PI · 타임아웃"]
    BDRV["drivers · encoder(타이머 엔코더 모드) · pwm · 전류 감지"]
  end
  subgraph E["equip_fw · NUCLEO #1 · 모형 설비"]
    EAPP["app · 상태 기계 · 원점·왕복·주차 · 가감속 · FIFO 비우기(가속도계 2개) · 블록 조립·시각·운동 상태"]
    EDRV["drivers · step(타이머 출력 비교) · dir·en(GPIO) · home(외부 인터럽트) · adxl345 ×2(SPI 공유 · CS 2개 · 워터마크 인터럽트)"]
  end
  PROTO["protocol · mcu_proto(공통) · 프레임 · CRC-16 · ID 분배 · UART DMA"]
  HAL["HAL·LL · CubeMX 생성 코드(보드마다 따로 빌드) · 타이머 · UART DMA · ADC · SPI · IWDG"]
  PY["Python 모듈 · Pi 5 base_bridge · 관제 PC 게이트웨이"]
  BAPP -->|호출| BDRV
  BAPP --> PROTO
  EAPP --> EDRV
  EAPP --> PROTO
  BDRV --> HAL
  PROTO --> HAL
  EDRV --> HAL
  YAML -->|C 헤더 생성| PROTO
  YAML -->|Python 모듈 생성| PY
```

그림 파일: `diagrams/sw-02-firmware-layers.png`

- **스케줄:** 1kHz 타이머 인터럽트가 플래그만 세우고, 메인 루프가 주기별 작업을 순서대로 실행합니다.
- **통신:** UART 수신은 DMA 순환 버퍼 + 유휴(IDLE) 인터럽트로 받고, 송신은 DMA 큐로 보냅니다. CPU가 바이트마다 끼어들지 않습니다.
- **감시:** 독립 워치독(IWDG, 약 250ms)을 메인 루프에서만 갱신합니다. 펌웨어가 멈추면 MCU가 재시작하고, 재시작 직후 모든 출력은 꺼진 상태로 시작합니다.
- **측정 시각:** 32비트 µs 자유 카운터(타이머)로 바퀴 엔코더 값과 가속도 블록에 시각을 붙입니다. MCU 시각을 PC·Pi 시각으로 바꾸는 일은 받는 쪽이 합니다(13장).
- **버전:** 빌드할 때 git 커밋을 펌웨어에 새겨 넣고, 시작할 때와 요청 시 `BASE_INFO`·`EQ_INFO`로 보고합니다.

### 4-3. 프로토콜 라이브러리 `mcu_proto`

- **프레임:** `SOF(0xAA) | ID(2B) | LEN(1B, 0~8) | DATA(0~8B) | CRC-16/CCITT(2B)`. CAN 데이터 프레임 모양이라 나중에 CAN으로 옮기기 쉽습니다(하드웨어 문서 7장).
- **블록 데이터:** 설비 진동처럼 8바이트를 넘는 묶음은 **머리 프레임 + 샘플 프레임 여러 개**로 보냅니다. 머리 프레임에 블록 순번, 센서 번호, 첫 샘플 시각을 넣고, 샘플 프레임마다 블록 안 순번을 넣어 빠진 프레임을 찾습니다.
- **정의 위치:** 메시지 정의는 `interfaces/mcu/messages.yaml` **한 곳**에만 둡니다. 여기서 C 헤더(펌웨어용)와 Python 모듈(Pi의 `base_bridge`, 관제 PC의 게이트웨이용)을 자동 생성합니다. 한쪽만 고쳐서 생기는 불일치를 원천적으로 막습니다.
- **시험:** 같은 테스트 벡터(바이트열 ↔ 값)를 C와 Python 단위 시험이 함께 씁니다.

**메시지 (이름과 내용, ID 번호는 하드웨어 문서 7-2)**

| 이름 | 방향 | 보낼 때 | 내용 |
| --- | --- | --- | --- |
| `BASE_CMD` | Pi → 차체 | 주기 | 좌·우 바퀴 목표 각속도, 순번 |
| `BASE_CTRL` | Pi → 차체 | 요청 시 | ENABLE · DISABLE · 고장 해제 |
| `BASE_CONFIG` | Pi → 차체 | 시작 시 | 파라미터 번호와 값: PI 이득, 가속 제한, 명령 타임아웃, 전류 한계 |
| `BASE_ODOM` | 차체 → Pi | 주기 | 좌·우 엔코더 카운터 원값(16비트 ×2) + 측정 시각(µs, 32비트) |
| `BASE_STATUS` | 차체 → Pi | 주기 + 변화 시 | 상태(DISABLED·ENABLED·FAULT), 고장 코드(래치), 명령 끊김 횟수 |
| `EQ_CMD` | 게이트웨이 → 설비 | 요청 시 | 동작(원점 잡기·왕복 운전·정지·주차), 축 회전 속도(스텝 주파수로 변환), 측정 켜기·끄기 |
| `EQ_CTRL` | 게이트웨이 → 설비 | 요청 시 | ENABLE · DISABLE(드라이버 EN 끔) · 고장 해제 |
| `EQ_CONFIG` | 게이트웨이 → 설비 | 시작 시 | 파라미터 번호와 값: 가속도계 출력 속도·범위·워터마크, 가감속 램프, 마이크로스텝 설정값, 리드, 스트로크 두 끝, 주차 위치, 원점 속도·제한 시간·물러남 거리 |
| `EQ_STATUS` | 설비 → 게이트웨이 | 주기 + 변화 시 | 상태(DISABLED·ENABLED·FAULT), 동작 모드, 고장 코드(래치), 센서별 연결 여부, 센서별 FIFO 넘침 수, 마지막 원점 오차 |
| `EQ_POS` | 설비 → 게이트웨이 | 10Hz | 현재 위치(원점 기준 스텝), 현재 스텝 주파수, 원점 스위치 상태 |
| `EQ_BLOCK` | 설비 → 게이트웨이 | 블록마다 | 머리 프레임: 블록 순번(uint8), 플래그(센서 S_A·S_B, 운동 상태 정지·가속·등속·감속, 방향 +·−), 첫 샘플 시각(µs), 블록 동안 출력한 스텝 수. 샘플 수는 워터마크로 고정(바이트 배치는 하드웨어 문서 7-2) |
| `EQ_SAMPLE` | 설비 → 게이트웨이 | 블록마다 여러 개 | 블록 안 순번 + 가속도 x·y·z(int16 ×3). 어느 센서인지는 앞 `EQ_BLOCK`이 정함 |
| `BASE_INFO`, `EQ_INFO` | MCU → 받는 쪽 | 시작 시, 요청 시 | 펌웨어 버전(git 커밋), 보드 종류 |

**카운터 원값을 보내는 이유:** 위치 계산 공식과 보정값(바퀴 지름, 간격)을 Pi 한 곳에 두면 보정할 때 펌웨어를 다시 굽지 않아도 됩니다. 16비트 카운터를 그대로 보내고 넘침(wrap) 풀기는 Pi가 하므로, 프레임 몇 개를 잃어도 다음 프레임에서 누적값이 맞습니다.

### 4-4. `base_fw` (NUCLEO #2, 차체)

| 작업 | 주기 | 주변장치 | 비고 |
| --- | --- | --- | --- |
| 엔코더 세기 | 하드웨어 | 타이머 엔코더 모드 ×2 + 입력 필터 | CPU가 펄스마다 끼어들지 않아 부하와 상관없이 셉니다 |
| 측정 시각 | 1kHz 틱마다 | µs 자유 카운터 | 카운터를 읽은 순간의 시각을 함께 저장 |
| 바퀴 속도 PI | 200Hz | TIM PWM | 바퀴별 PI, 가속 제한(램프), 적분 누적 제한 |
| 명령 수신 | 명령 시(Pi는 50Hz로 보냄) | UART DMA | `BASE_CMD` 좌·우 목표 속도 |
| 오도메트리 보고 | 100Hz | UART DMA | `BASE_ODOM`. 위치 계산은 Pi가 함 |
| 명령 타임아웃 | 1kHz 검사 | | 정해진 시간(초기값 200ms, `BASE_CONFIG`로 설정) 동안 명령이 없으면 감속 정지 |
| 스톨·과전류 보호 | 1kHz 검사 | ADC(전류) 또는 드라이버 고장 핀 | 걸리면 출력을 끄고 FAULT로 래치. 기준값은 실측 |
| 상태 보고 | 10Hz + 변화 시 | UART DMA | `BASE_STATUS` |

**상태 기계 (CiA 402를 줄인 것)**

| 상태 | 모터 출력 | 들어가는 조건 | 나가는 조건 |
| --- | --- | --- | --- |
| DISABLED | 꺼짐(PWM 0) | 부팅 직후, Pi의 DISABLE(정지 모드 포함) | Pi의 ENABLE + 고장 없음 → ENABLED |
| ENABLED | 속도 PI 동작 | ENABLE 수락 | DISABLE → DISABLED, 보호 동작 → FAULT |
| FAULT | 꺼짐, 고장 코드 유지 | 스톨, 과전류, 엔코더 이상(출력 중 카운트 변화 없음. 구동 전원이 빠진 경우 포함), 프레임 오류 연속 | Pi의 고장 해제 → DISABLED (원인이 남아 있으면 해제 거부) |

- **구동 전원이 빠졌다 돌아와도 바로 움직이지 않습니다.**
    - 출력 중 카운트 변화가 없으면 엔코더 이상으로 FAULT를 래치합니다.
    - Pi가 팩 전압(INA226)으로 원인을 구분합니다.
    - 고장 해제 → ENABLE 순서로 다시 켭니다. 그때 PI 적분값을 비우고 목표 속도 0에서 시작합니다(6-4의 복귀 절차).
- **명령 타임아웃은 상태를 바꾸지 않습니다.** 목표를 0으로 바꿔 감속 정지하고, 명령이 다시 오면 따릅니다. 끊긴 횟수는 `BASE_STATUS`로 보고합니다.
- **A/B 실험:** 같은 엔코더 신호를 Pi GPIO와 이 펌웨어에 동시에 넣어 비교합니다(14장).

### 4-5. `equip_fw` (NUCLEO #1, 모형 설비)

모형 설비는 **NEMA17 + 리드 스크류 이송축**입니다(하드웨어 문서 4-3). 펌웨어는 이송 블록을 원점 기준으로 왕복시키면서 가속도계 2개를 샘플링합니다.

| 작업 | 주기 | 주변장치 | 비고 |
| --- | --- | --- | --- |
| 스텝 펄스 생성 | 하드웨어 | 타이머 출력 비교(STEP) + GPIO(DIR·EN) → 스텝 드라이버 | 축 회전 주파수 = 스텝 주파수 ÷ (200 × 마이크로스텝). 회전 센서 없이 차수 분석(7장)을 하는 전제입니다 |
| 위치 세기 | 스텝마다 | 타이머 인터럽트 또는 카운터 | 원점에서부터 낸 스텝 수(방향 반영) = 이송 블록 위치 |
| 가감속 램프 | 1kHz 틱 | 타이머 주기 갱신 | 목표 속도까지 정해진 램프로 올리고 내림. 탈조를 막는 방법 |
| 왕복 | 1kHz 틱 | | 정한 두 끝 사이를 오감. 끝에서 감속 → 방향 전환 → 가속 → 등속. 소프트웨어 이동 한계 밖으로는 안 감 |
| 원점 잡기 | 명령 시 | 원점 스위치(GPIO 외부 인터럽트, 풀업) | 저속으로 모터 쪽 → 눌림 → 정지 → 정한 거리 물러남 → 위치 0. 제한 시간 넘으면 고장 |
| 주차 | 명령 시 | | 스트로크 가운데(주차 위치)로 가서 정지. EN은 유지 |
| 가속도 샘플링 ×2 | 센서 자체 클록(ODR 설정값) | ADXL345 ×2: SPI2 공유 + CS 2개, FIFO 워터마크 인터럽트 2개 | 샘플 간격은 센서 클록이 정합니다. MCU는 FIFO가 차면 워터마크만큼 비우기만 합니다 |
| 블록 시각 | 블록마다 | µs 자유 카운터 | 워터마크 인터럽트 시각을 블록 기준 시각으로 기록 |
| 블록 조립 | 블록마다 | | 센서 번호(S_A·S_B), 그동안 출력한 스텝 수, **운동 상태(정지·가속·등속·감속)와 방향**을 넣음 |
| 블록 전송 | 블록마다 | UART DMA | `EQ_BLOCK` + `EQ_SAMPLE` 여러 개 |
| 명령 수신·상태 보고 | 요청 시 · 주기 | UART DMA | `EQ_CTRL`·`EQ_CMD` · `EQ_STATUS`·`EQ_POS`(10Hz) |

**상태와 동작 모드**

| 상태 | 동작 모드 | 드라이버 EN | 받는 명령 |
| --- | --- | --- | --- |
| DISABLED | | 꺼짐 | `ENABLE` |
| ENABLED | 원점 없음 | 켜짐 | 원점 잡기, `DISABLE` |
| ENABLED | 원점 잡는 중 | 켜짐 | 정지, `DISABLE` |
| ENABLED | 대기 | 켜짐 | 왕복 운전, 주차, 원점 잡기, `DISABLE` |
| ENABLED | 왕복 운전 · 주차 이동 | 켜짐 | 정지, 주차, 속도 변경, `DISABLE` |
| FAULT | | 꺼짐, 고장 코드 유지 | 고장 해제(→ DISABLED) |

- **원점이 없어지는 때:** 켜질 때, IWDG 재시작, 고장 해제 뒤, `DISABLE` 뒤. EN을 끄면 블록이 손으로 밀리거나 다시 켤 때 스텝이 튈 수 있기 때문입니다. 그래서 재가동 순서는 늘 `ENABLE` → 원점 잡기 → 왕복 운전입니다.
- **고장(래치):** 원점 제한 시간 초과, 운전 중 원점 스위치 눌림(셈이 틀어짐), 이동 한계 밖 명령, 프레임 오류 연속.
- **탈조 확인:** 원점을 다시 잡을 때 센 위치와 스위치가 눌린 위치의 차이(원점 오차)를 `EQ_STATUS`로 보고합니다. 개정 D까지는 탈조를 알 방법이 없었는데, 이제 원점 잡기마다 누적량을 알 수 있습니다. 운전 중에 생긴 탈조를 그 순간 알지는 못합니다(엔코더 없음).
- **센서 두 개:** S_A는 모터 브래킷 세로판 위쪽, S_B는 필로우 블록 B 하우징 윗면입니다. 센서마다 따로 블록을 만들고, 게이트웨이가 센서별로 분석합니다(7장).
- **출발값:** ODR 1600Hz, ±16g 풀 해상도, 워터마크 16입니다. 근거는 `docs/vibration-measurement.md` 2장이고, 첫 실험에서 고칩니다. 시리얼 대역이 모자라면 ODR을 낮춥니다(16장).
- **게이트웨이가 끊겨도** 설비는 마지막 명령대로 계속 돕니다(실제 공장 설비처럼). 샘플링도 계속하고, 보내지 못한 블록은 넘침 수로 셉니다. `DISABLED`였다면 그대로 꺼진 채로 있습니다.

---

## 5. 비트 교환과 체결 소프트웨어

- **비트 교환식 ATC:** 손끝은 드라이버 헤드 하나로 고정하고, **비트만** 차체 위 비트 랙에서 바꿉니다. CNC 라우터의 랙형 ATC와 같은 구조입니다(하드웨어 문서 5장).
- **Plug & Play(다시 정의):** 새 비트를 쓰려면 **비트 표 파일 하나 + 포켓 지정**이면 됩니다. 코드와 URDF는 바꾸지 않습니다.
- **식별 = 포켓 표:** 어느 포켓에서 집었는지로 비트를 압니다. CNC 공구 테이블과 같습니다.
- **확인 = 툴 세터 길이:** 비트 끝으로 툴 세터를 눌러 길이를 잽니다. 비트 표 값과 맞으면 장착 확인입니다. 확정 신호는 툴 세터, 손목 카메라는 보조입니다(FR-14). 조명과 무관합니다(NFR-03).
- **핫 스왑은 필요 없어졌습니다.** 손목에 전기 접점이 없어서, 교체 중에 끊을 전원도 없습니다.

### 5-1. 구성 요소

| 구성 요소 | 위치 | 하는 일 |
| --- | --- | --- |
| `bit_manager` | 스킬 층(Python 노드) | `ChangeBit` 액션 서버. 비트 교환 상태 기계(5-3) 진행, 포켓 표 관리·저장, 비트 표 로드, `/bit/state`·`/bit/info` 발행 |
| 버스 드라이버 | `controller_manager` 프로세스 안(C++ 라이브러리) | 서보 시리얼 포트를 **혼자** 엽니다. 관절 1~5의 읽기·쓰기를 한 제어 주기 안에 묶어 보냅니다(동기 읽기·쓰기) |
| 하드웨어 컴포넌트 `so101_arm` | ros2_control 하드웨어 컴포넌트 | 관절 1~5. 항상 활성. 컴포넌트가 이것 하나뿐이라 싱글턴으로 나눠 쓸 필요가 없습니다 |
| `arm_controller` | `controller_manager` | joint_trajectory_controller, **관절 1~4**. MoveIt 궤적을 따름 |
| `spindle_controller` | `controller_manager`(자체 작성) | **관절 5 전담.** 정위치(각도), 회전(속도·회전수 + 토크 한계), 유지 |
| `tool_setter` | 드라이버 층(libgpiod) | 툴 세터 스위치 입력 → `/tool_setter/contact`(눌림 여부 + 측정 시각) |
| 비트 좌표·모델 | `bit_manager` | TF `tool0`→`tool_tcp` 발행(길이 = 툴 세터 측정값, 없으면 비트 표 명목값). MoveIt에 비트를 부착 물체(원기둥)로 등록 |
| 트윈 비트 모델 | 관제 3D(경계) | `/bit/state` → MQTT로 받은 비트 ID와 포켓 표에 맞춰 3D 모델을 바꿈 |

- **URDF에 고정하는 것:** 손목 플랜지 `tool0`(비트 홀더 바닥, 5번 축 위)까지의 팔, 드라이버 헤드, 비트 랙, 툴 세터. 비트만 실행 중에 붙입니다. 비트마다 URDF를 다시 만들 필요가 없습니다.
- **MoveIt 계획 그룹 `arm` = 관절 1~4.** 목표는 비트 끝 위치 + 비트 축 방향이고, 축 회전은 자유입니다. 회전 자유도 하나를 비운 IK 설정이 필요합니다(예: pick_ik, 시험으로 확인).
- **5번 관절 모드는 고정합니다.** 연속 회전이 되는 **다회전 스텝 모드를 우선**으로 두고 바꾸지 않습니다. 모드 값이 비휘발 메모리에 저장되기 때문입니다.
    - **스텝 모드가 먼저인 이유:** 명령이 끊겨도 정한 회전수에서 스스로 멈춥니다. 속도 모드는 Pi가 멈추면 토크 한계로 계속 밀 수 있고, 하드웨어 차단이 없으므로 이 차이가 중요합니다.
    - 스텝 모드가 안 되면(첫 시험) 그때 속도 모드 + 짧은 명령 갱신으로 갑니다.
    - 정위치는 한 바퀴 안 현재 각도(4096 단계)를 읽어 맞춥니다.
    - 회전수는 넘침을 풀어 소프트웨어가 누적합니다.
- **"서보 버스의 주인은 하나" 원칙은 그대로입니다.** `spindle_controller`도 같은 버스 드라이버를 거칩니다.

### 5-2. 비트 표 파일 `config/bits/<bit_id>.yaml`

```yaml
# config/bits/HEX3.yaml  (값은 실측·CAD로 채움)
bit_id: HEX3
type: hex                 # hex | socket | phillips
size: 3mm
fits: [M4_SHCS]           # 맞는 볼트 종류
length: CAD               # tool0 → 비트 끝 명목 길이
length_tol: 실측          # 툴 세터 측정 허용 오차
engage:
  push: 실측              # 맞물림 때 누르는 정도
  search_speed: 실측      # 맞물림 찾기 회전 속도
fasten:
  torque_limit: 실측      # 5번 관절 토크 한계 = 정상 조임 기준 (≤ 1번 관절이 버티는 값)
  speed: 실측
collision: {radius: CAD, length: CAD}
visual_mesh: meshes/bits/HEX3.stl
```

| 읽는 곳 | 쓰는 항목 |
| --- | --- |
| `bit_manager` | length·length_tol(툴 세터 확인), length·collision(TF·MoveIt 부착 물체) |
| `fasten` | engage(결합), fasten(토크 한계·속도) |
| 관제 3D 트윈 | visual_mesh, length |
| 사전 검증 서비스 | collision, length(도달성·충돌 확인) |

**포켓 배치 `config/bit_rack.yaml`**

| 포켓 | 비트 ID | 비트 | 맞는 볼트 |
| --- | --- | --- | --- |
| P1 | `HEX3` | 육각 3mm 파워 비트 | M4 렌치볼트(육각 구멍) |
| P2 | `SKT7` | 7mm 소켓 비트(너트 세터) | M4 육각 머리 볼트 |
| P3 | `PH2` | 십자 2번 파워 비트 | M4 십자 볼트 |

- `bit_rack.yaml`은 **초기 배치**입니다. 실행 중 포켓 표는 `bit_manager`가 바뀔 때마다 저장합니다(재부팅 대비).
- **새 비트 추가 = 비트 표 파일 하나 + 포켓 지정.**
- 비트 3종은 길이를 서로 다르게 고릅니다(가능하면). 잘못 집은 비트도 길이로 걸러냅니다.
- 시험·시연은 `SKT7`·`HEX3`부터 하고, `PH2`는 마지막에 넣습니다(캠아웃 때문에 세게 눌러야 함).

### 5-3. 비트 교환 상태 기계

하드웨어 문서 5-4의 반납·집기 순서와 같습니다. `bit_manager`가 이 상태 기계를 돌리고, 상태를 `/bit/state`로 발행합니다.

```mermaid
stateDiagram-v2
  state "비트 없음 NO_BIT" as NO_BIT
  state "정위치 ORIENT" as ORIENT
  state "반납 RETURN" as RETURN
  state "빈 홀더 확인 CHECK_EMPTY" as CHECK_EMPTY
  state "집기 PICK" as PICK
  state "길이 측정 MEASURE" as MEASURE
  state "사용 가능 BIT_READY" as BIT_READY
  state "고장 FAULT" as FAULT
  [*] --> MEASURE: 부팅 · 달린 비트 확인
  MEASURE --> BIT_READY: 길이 = 비트 표 값 → TCP 갱신
  MEASURE --> NO_BIT: 홀더 길이(비트 없음)
  NO_BIT --> ORIENT: ChangeBit(집기)
  BIT_READY --> ORIENT: ChangeBit(다른 비트)
  ORIENT --> RETURN: 비트 있음
  ORIENT --> PICK: 비트 없음
  RETURN --> CHECK_EMPTY: 포크에 넣고 들어 올림
  CHECK_EMPTY --> RETURN: 비트가 남음 → 다시 반납
  CHECK_EMPTY --> PICK: 빈 홀더 확인(툴 세터)
  CHECK_EMPTY --> NO_BIT: 반납만 요청
  PICK --> MEASURE: 옆으로 빼냄
  MEASURE --> PICK: 비트 없음 → 다시 집기
  RETURN --> FAULT: 재시도 초과 · 주축 서보 이상
  CHECK_EMPTY --> FAULT: 재시도 초과 · 주축 서보 이상
  PICK --> FAULT: 재시도 초과 · 주축 서보 이상
  MEASURE --> FAULT: 다른 비트 길이 · 재시도 초과 · 주축 서보 이상
  FAULT --> MEASURE: 사람 확인 후 해제
```

그림 파일: `diagrams/sw-03-bit-change-state-machine.png`

| 상태 | 하는 일 | 다음으로 가는 조건 |
| --- | --- | --- |
| 비트 없음 `NO_BIT` | 홀더가 비어 있음. MoveIt 부착 물체 없음 | `ChangeBit`(집기) |
| 정위치 `ORIENT` | 팔을 랙 앞 교체 자세로 옮기고, 주축을 정위치(육각 면을 U자 홈 방향에 맞춤) | 비트가 달려 있으면 반납, 비어 있으면 집기 |
| 반납 `RETURN` | 지금 비트의 포켓(포켓 표)에 옆으로 밀어 넣어 포크가 홈을 물게 함 → 위로 뺌. 포크가 비트를 잡고 있어 자석에서 떨어짐 | 들어 올리기 끝 |
| 빈 홀더 확인 `CHECK_EMPTY` | 툴 세터로 길이를 재서 홀더 길이인지 확인 → 포켓 표 갱신·저장 | 빈 홀더 → 집기(반납만이면 비트 없음) / 비트가 남음 → 다시 반납 |
| 집기 `PICK` | 지시한 비트의 포켓에서 같은 각도로 정위치 → 빈 홀더를 비트 위로 내림(자석이 붙음) → 옆으로 빼냄 | 빼내기 끝 |
| 길이 측정 `MEASURE` | 비트 끝으로 툴 세터를 천천히 누르고, 눌리는 순간의 팔 위치(정기구학)로 비트 길이를 잼 | 비트 표 값과 맞음 → 사용 가능 / 홀더 길이 → 부팅 때는 비트 없음, 집은 뒤에는 다시 집기 / 다른 비트 길이 → 고장 |
| 사용 가능 `BIT_READY` | TF `tool0`→`tool_tcp`를 측정 길이로 갱신(CNC 공구 길이 보정), MoveIt 부착 물체 등록, 포켓 표 저장 | `ChangeBit`(다른 비트, 또는 반납만) |
| 고장 `FAULT` | 팔을 멈추고 실패 코드를 보고 | 사람 확인 후 해제 → 길이 측정 |

- **같은 비트면 바로 성공:** 이미 그 비트가 달려 있으면 `ChangeBit`은 움직이지 않고 성공을 돌려줍니다. 서버는 늘 교체 단계를 넣어도 됩니다(분기 없는 지시, 3-2).
- **반납만:** `bit_id`를 비워 보내면 반납 → 빈 홀더 확인 → 비트 없음으로 끝납니다.
- **재시도와 보고(판단3):** 반납·집기·측정 실패는 단계 안에서 정해진 횟수만큼 다시 합니다. 넘으면 `FAULT` → `ChangeBit` 실패 → 서버 보고입니다. 로봇은 볼트 쪽으로 가지 않습니다(FR-14).
- **교체는 스크립트입니다.** 정해진 위치의 반복 동작은 스크립트, 위치가 매번 다른 접촉 작업은 학습 후보입니다(12장). CNC ATC도 정해진 순서로 움직입니다.
- **부팅·재시작 때:** `MEASURE`부터 시작해 달린 비트를 확인합니다. 포켓 표는 저장된 값을 불러옵니다.

| `ChangeBit` 결과 코드 | 의미 | 대표 원인 |
| --- | --- | --- |
| `OK` | 지시한 비트가 `BIT_READY`(같은 비트였으면 바로) | |
| `NG_RETURN` | 반납 뒤에도 비트가 남음(재시도 초과) | 포크에 덜 들어감, 정위치 각도 어긋남 |
| `NG_PICK` | 집은 뒤에도 비트 없음(재시도 초과) | 정위치 각도 어긋남, 포켓이 빔 |
| `NG_MEASURE` | 길이를 재지 못함 | 툴 세터가 안 눌림, 주축 서보 이상 |
| `NG_WRONG_BIT` | 다른 비트의 길이 | 포켓 표와 실제 배치가 다름 |
| `ABORTED` | 중단 | 취소 명령, 정지(STOP) |

### 5-4. 체결 스킬

체결은 **주축(5번 관절)** 서보가 직접 힘을 제한하는 방식입니다. `spindle_controller`가 **토크 한계**를 건 채 돌리고, 서보는 그 값 이상으로 힘을 내지 않습니다. 빠른 반응은 서보 MCU 안에서 끝나고, Pi는 "멈췄는가"만 봅니다.

행동 트리에서는 `AlignToBolt` → `FastenBolt` 두 액션으로 나눕니다. 정렬만 학습 정책으로 바꿔 끼울 수 있게 하기 위해서입니다(12장).

| 단계 | 액션 | 동작 | 끝나는 조건 |
| --- | --- | --- | --- |
| 1. 정렬 | `AlignToBolt` | 비트 축을 볼트 축에 맞춤(관절 1~4, 머리가 위인 볼트라 수직 접근). 스크립트(MoveIt + 손목 카메라 태그) 또는 (조건부) 학습 정책 | 정렬 오차가 허용 범위 안(기준은 D1) |
| 2. 결합 | `FastenBolt` | 비트 표 `engage`(누르는 정도, 찾기 회전 속도)로 천천히 돌리며 누름 → 각이 맞으면 비트가 툭 들어감 | 팔 위치(깊이) 변화 또는 5번 부하 변화 = 맞물림 |
| 3. 회전 | `FastenBolt` | 토크 한계를 비트 표 `fasten.torque_limit`으로 걸고 `fasten.speed`로 회전. 바퀴는 속도 0 유지. 매 주기 위치를 읽어 회전수를 누적(넘침 풀기) | 아래 정지 감지 |
| 4. 정지 감지 | `FastenBolt` | **속도 0 + 부하 포화**가 일정 시간(실측) 이어지면 완료 → 속도 0, 토크 한계 원래대로 | 판정으로 |
| 5. 판정 | `FastenBolt` | 회전수와 포화 여부로 결과 코드를 정함 | 결과 보고 |

- **정상 조임 = 5번 관절 토크 한계로 조인 상태**입니다. 규격 토크가 아닙니다. 로봇은 기준선과 같은 조임을 재현합니다. 사람이 기준선을 만들 때는 설정형 토크 드라이버를 같은 값에 맞춥니다.
- **토크 한계 ≤ 1번 관절이 버티는 값(실측).** 머리가 위인 볼트를 돌리는 반력은 수직축이라 1번 관절(베이스 회전)이 받습니다. 차체도 돌지 않게 바퀴는 속도 0을 유지합니다.
- **결합 값은 볼트 종류마다 다릅니다.** `PH2`는 캠아웃 때문에 더 세게 눌러야 합니다.
- **회전수 누적:** 주축 현재 위치(한 바퀴 안 각도)를 매 주기 읽어 넘침을 풀어 셉니다. 한 주기 사이에 반 바퀴 넘게 돌면 셀 수 없으므로, 속도 상한을 비트 표 `fasten.speed`로 둡니다.
- **기대 회전수 범위**는 볼트마다 서버의 체결 볼트 표에서 받습니다(실측).
- **결과는 토크 값이 아닙니다.** 토크 센서가 없으므로 "토크 한계에 도달해 멈췄는가 + 몇 바퀴 돌았는가"를 기록합니다. 작업이 실제로 효과가 있었는지는 서버가 진동의 기준선 복귀로 확인합니다(판단4).

| 결과 코드 | 의미 | 대표 원인 |
| --- | --- | --- |
| `OK` | 부하 포화로 멈췄고, 누적 회전수가 기대 범위 안 | |
| `NG_NO_ENGAGE` | 결합 단계에서 맞물림이 감지되지 않음 | 정렬 어긋남, 누르는 힘 부족(`PH2` 캠아웃) |
| `NG_TURNS_LOW` | 기대보다 너무 빨리 포화 | 이미 조여 있던 볼트, 나사산 걸림, 이물질 |
| `NG_TURNS_HIGH` | 기대 회전수를 넘어도 포화되지 않음 | 볼트 없음, 나사산 손상(헛돎) |
| `NG_TIMEOUT` | 시간 초과 | 구속, 서보 정지 |
| `NG_BIT` | 비트·주축 이상 | 비트 빠짐, 주축 서보 이상(통신 끊김, 과열) |
| `NG_EQUIPMENT_RUNNING` | 설비가 `DISABLED`가 아님(시작 전 또는 체결 중) | 서버가 설비를 멈추지 않음, 설비 상태가 안 들어옴(게이트웨이 끊김) |
| `ABORTED` | 중단 | 취소 명령, 정지(STOP) |

### 5-5. 대비책

| 문제 | 대비책 | 바뀌는 것 |
| --- | --- | --- |
| (a) 포크 반납·집기가 불안정 | **사람이 비트를 바꿔 끼웁니다.** 로봇이 교체 자세에서 멈추고, 사람이 끼운 뒤 툴 세터 측정으로 확인합니다(`MEASURE` → `BIT_READY`) | `bit_manager`의 반납·집기만 "사람 대기"로 바뀜. `ChangeBit` 액션 형식과 행동 트리는 그대로 |
| (b) `PH2` 체결이 불안정 | `SKT7`·`HEX3` 두 종류로 시연합니다. 주 이상(모터 브래킷)은 `HEX3`이라 영향이 작습니다 | 필로우 블록 B를 정비 대상에서 뺌(대조 실험에는 계속 씀). 코드는 그대로 |

---

## 6. 로봇 컴퓨터 (L2, Pi 5 · Ubuntu Server 24.04 · ROS 2 Jazzy)

### 6-1. 노드 구성

노드 사이 연결이 많아서 **주행 흐름**과 **작업·연결 흐름** 두 장으로 나눠 그립니다. `base_bridge`는 한 노드지만, 주행 흐름에서는 오도메트리를 내보내는 쪽과 속도 명령을 받는 쪽으로 나눠 표시했습니다.

**주행 흐름:** 센서 → 위치 추정 → 주행·도킹 → 명령 선택 → 안전 → 바퀴

```mermaid
flowchart TB
  subgraph S["센서 드라이버"]
    d1["d2_driver"]
    imu["bno055"]
    bin["base_bridge · 카운트 → 오도메트리 적분"]
    cam["head_camera · usb_cam · C920"]
    wc["wrist_camera · D405 · 4번 링크"]
  end
  subgraph E["상태 추정"]
    ekf["robot_localization EKF"]
    slam["slam_toolbox"]
    tag["apriltag_ros ×2"]
    eq["equipment_locator · 태그 → 설비"]
  end
  subgraph P["주행·도킹"]
    nav["Nav2"]
    dock["docking_server"]
  end
  subgraph C["명령 선택·안전"]
    fox["foxglove_bridge · 디버그 조작 · 선택"]
    mm["mode_manager"]
    mux["twist_mux"]
    safety["safety_supervisor"]
  end
  bout["base_bridge · 바퀴 목표 속도 → base_fw"]

  bin -->|/odom/wheel| ekf
  imu -->|/imu/data| ekf
  ekf -->|/odom| slam
  d1 -->|/scan| slam
  d1 -->|/scan| nav
  slam -->|map→odom| nav
  cam -->|/head/image_raw| tag
  wc -->|/wrist/color| tag
  tag --> eq
  eq -->|detected_dock_pose| dock
  nav -->|/cmd_vel_nav| mux
  dock -->|/cmd_vel_dock| mux
  fox -->|/cmd_vel_teleop| mux
  mux -->|/cmd_vel_mux| safety
  mm -->|/robot/state · 팔 수납| safety
  safety -->|/cmd_vel| bout
```

그림 파일: `diagrams/sw-04a-ros2-navigation-flow.png`

**작업·연결 흐름:** 서버 지시 → 임무 실행 → 스킬 → MoveIt·비트 관리 → 제어기 → 버스 드라이버, 그리고 외부와의 연결

```mermaid
flowchart TB
  subgraph X["외부"]
    cpc["관제 PC · 로컬 서버<br/>MQTT 브로커 · 백엔드 · 관제 웹"]
    gpu["GPU PC · 정책 서버 · 조건부"]
  end
  subgraph CN["외부 연결 층"]
    mqtt["mqtt_bridge"]
    evu["evidence_uploader"]
    wvs["web_video_server"]
    rec["recorder"]
    pb["policy_bridge · 조건부"]
  end
  subgraph MI["임무 층"]
    bt["mission_executor · 행동 트리 · 로컬 실행 모드"]
    mode["mode_manager"]
  end
  subgraph SK["스킬 층"]
    nav["Nav2 · 도킹"]
    bm["bit_manager · ChangeBit"]
    ib["inspect_bolts · InspectBolts"]
    stow["stow_arm · StowArm"]
    fa["fasten · AlignToBolt · FastenBolt"]
    moveit["MoveIt move_group"]
  end
  subgraph DR["드라이버 층"]
    ts["tool_setter · GPIO"]
    subgraph CM["controller_manager · 한 프로세스"]
      armc["arm_controller · 관절 1~4"]
      spc["spindle_controller · 관절 5 = 주축"]
      hw["하드웨어 컴포넌트 so101_arm"]
      bus["버스 드라이버"]
    end
  end
  sw["툴 세터 스위치 · 랙 옆"]
  servo["SO-101 서보 버스 · ID 1~5 · 5번 = 주축"]

  cpc <-->|MQTT| mqtt
  cpc <-->|HTTP 업로드| evu
  cpc <-->|MJPEG 영상| wvs
  gpu <-.->|관측 · 동작 묶음| pb
  mqtt <-->|ExecuteOrder · instantActions · /robot/state · /events| bt
  bt <--> mode
  bt --> nav & bm & ib & stow & fa
  bt -->|학습 스킬 · 같은 액션| pb
  bm & ib & stow & fa -->|팔 동작| moveit
  ts -->|/tool_setter/contact| bm
  bm -->|정위치 · 유지| spc
  fa -->|회전 · 토크 한계| spc
  moveit -->|관절 궤적| armc
  pb -.->|관절 목표| armc
  armc --> hw
  spc --> hw
  hw --> bus
  sw -->|GPIO| ts
  bus <-->|TTL 반이중| servo
```

그림 파일: `diagrams/sw-04b-ros2-task-flow.png`

### 6-2. 층별 노드 설명

**드라이버 층** (장치 하나 = 노드 하나)

| 노드 | 담당 장치 | 패키지 | 비고 |
| --- | --- | --- | --- |
| `base_bridge` | NUCLEO #2(차체) | 자체 작성(Python) | 카운터 원값 + 측정 시각 → 넘침 풀기 → 차동 구동 공식(`diff_drive_controller`와 같은 식)으로 `/odom/wheel` 적분. `/cmd_vel` → 좌·우 바퀴 목표 속도. ENABLE·DISABLE·고장 해제 서비스. 차체 상태를 `/base/state`와 `/diagnostics`로 |
| `controller_manager` + 버스 드라이버 | SO-101 서보 버스(관절 1~5, 5번 = 주축) | ros2_control + 자체 하드웨어 플러그인(C++) | **서보 버스의 유일한 주인.** 하드웨어 컴포넌트 `so101_arm`, `arm_controller`(관절 1~4), `spindle_controller`(관절 5)(5-1) |
| `tool_setter` | 툴 세터 스위치(랙 옆 마이크로스위치) | 자체 작성(libgpiod) | 눌림 여부 + 측정 시각을 `/tool_setter/contact`로 발행. `bit_manager`가 그 순간의 팔 위치로 길이를 계산. Pi 5는 예전 `RPi.GPIO`가 안 되므로 libgpiod 사용 |
| `power_monitor` | INA226 ×3(팩 A·B·C, I2C) | 자체 작성(Python) | 팩별 전압·전류를 `/power/packs`로 발행. 잔량·전력 실측 |
| `d2_driver` | CygLiDAR D2 | 자체 작성(Python) | 2D(`/scan`)만. 제조사 ROS 2 드라이버는 CPU·의존성 문제로 쓰지 않음 |
| `head_camera` | C920 Pro | usb_cam | 시작 스크립트로 초점·노출·화이트밸런스·전원 주파수(60Hz)·30fps 고정 |
| `wrist_camera` | D405(4번 링크에 고정) | realsense2_camera | 색·깊이 정렬(align)과 점구름은 끔(CPU 절약) |
| `bno055` | IMU | bno055 | UART 모드, 자력계를 끈 IMU 융합 모드 |

- FR-11의 `/odom`은 `base_bridge`의 `/odom/wheel`(바퀴만)과 EKF의 `/odom`(바퀴 + 자이로)으로 나눠 냅니다.

**추정·인식 층**

| 노드 | 하는 일 |
| --- | --- |
| `robot_state_publisher` | xacro 모델(`tool0`까지의 팔 + 드라이버 헤드 + 비트 랙 + 툴 세터) + `/joint_states` → 로봇 좌표계(TF) |
| `robot_localization` EKF | 바퀴 오도메트리(직진 속도) + 자이로 z(회전 속도) → `/odom`, `odom→base_link` |
| `slam_toolbox` | 1회 지도 작성 후 위치 추정 모드로 사용 |
| `apriltag_ros` ×2 | 머리·손목 카메라에서 태그 인식, 5~10Hz로 제한 |
| `equipment_locator` | 태그 → 설비 좌표계 `equipment_{id}`. 체결 볼트 표의 볼트 위치(설비 마커 기준)로 볼트 좌표 `bolt_{id}` 계산 |
| 비트 상태(`bit_manager`) | `/bit/state`, `/bit/info`, `tool0`→`tool_tcp` TF |

**스킬 층** (액션 서버, 모두 취소·제한 시간·오류 코드를 가짐)

| 액션 | 담당 | 하는 일 | 사전 조건(인터록) |
| --- | --- | --- | --- |
| `NavigateToPose` | Nav2 | 설비 앞 대기 위치까지 이동 | 모드 AUTO, 팔 수납 |
| `DockRobot` / `UndockRobot` | Nav2 docking_server | 태그 기준으로 설비 앞에 정밀 정렬 | 태그 인식, 팔 수납 |
| `ChangeBit` | `bit_manager` | 차체 위 비트 랙에서 비트 반납·집기·길이 측정(5-3). 이동 없음 | 차체 정지, 팔 경로 확보 |
| `InspectBolts` | `inspect_bolts` | 손목 카메라로 그 설비 볼트들의 토크 마킹 촬영·판정, 볼트별 결과 + 근거 이미지 | 설비 도킹 완료 |
| `AlignToBolt` | `fasten` 또는 `policy_bridge` | 비트를 볼트 축에 정렬(5-4) | 설비 도킹 완료 + 지시한 비트 `BIT_READY` + **설비 `DISABLED`**(`/equipment/state`) |
| `FastenBolt` | `fasten` | 결합 → 회전(토크 한계) → 정지 감지 → 판정(5-4) | 정렬 완료 + 비트 표의 `fits`에 그 볼트 종류 + **설비 `DISABLED`** |
| `StowArm` | `stow_arm` | 팔을 수납 자세로(MoveIt 이름 자세) | 없음(언제나 허용) |

- **MoveIt `move_group`:** 팔 경로 계획과 충돌 검사를 맡습니다. 계획 그룹 `arm`은 관절 1~4이고, 지금 달린 비트가 부착 물체(원기둥)로 들어가 있습니다. 관제 PC의 사전 검증 서비스와 **같은 MoveIt 설정**을 씁니다.
- **토크 마킹 판정(`inspect_bolts`):** 볼트와 바탕면에 이어 그은 선이 볼트가 돌면 어긋나는 것을 봅니다. 체결 볼트 표의 볼트 위치로 볼트마다 촬영 자세를 잡고, 볼트 쪽 선과 바탕면 쪽 선의 각도 차로 **볼트별로 정상 · 어긋남 · 판정 불가**를 냅니다. 어느 볼트가 돌았는지가 1차 판정입니다. 기준 각도 차는 실측입니다. 진동과 독립된 두 번째 근거입니다(FR-03).
- **도킹:** Nav2 Jazzy의 docking_server에서 충전 기능이 없는 도크 플러그인(`SimpleNonChargingDock`)을 쓰고, 태그 인식 결과를 도크 위치(`detected_dock_pose`)로 넣습니다. 맞는지는 단계 1(위험 측정)에서 확인합니다.
- **팔 IK 주의:** 계획에 쓰는 관절은 **1~4**입니다. 비트 끝 위치 3개 + 비트 축 기울기 1개 = 조건 4개를 맞추고, 비트 축 회전은 자유입니다(비트는 축대칭, 5번 주축은 따로 돎). 비트 축은 늘 베이스 회전축을 지나는 수직면 안에 있으므로, 머리가 위인 볼트는 닿는 곳 어디서든 수직으로 접근할 수 있습니다. IK는 회전 자유도 하나를 비운 설정으로 풉니다(5-1).
- **설비 정지 확인(개정 E):** 설비를 멈추는 것은 서버이고(3-3), 로봇은 손대기 직전에 한 번 더 확인만 합니다. `/equipment/state`가 `DISABLED`가 아니거나 정해진 시간 안에 값이 오지 않으면 시작하지 않고 `NG_EQUIPMENT_RUNNING`으로 끝냅니다. 체결 중에 설비가 `DISABLED`에서 벗어나면 주축을 멈추고 같은 코드로 끝냅니다. 실제 공장의 LOTO(잠금·표지)에서 "작업 전에 정말 멈췄는지 확인"하는 단계에 해당합니다.
- **FR-18(스킬 실행 인터페이스)와의 관계:** 행동 트리 노드 하나가 스킬 액션 하나를 부르고, 모든 스킬 액션은 진행률·성공/실패 코드·사유를 같은 형식으로 돌려줍니다.

**임무 층**

- `mission_executor`: 지시(order)의 단계 목록을 행동 트리(BehaviorTree.CPP)로 실행합니다. 단계마다 위 액션을 부르고, 실패하면 정해진 횟수만큼 재시도 → 안전 자세 → 보고 순서로 처리합니다(판단3). 지시 안에 조건 분기는 없고, 행동 트리 안의 분기는 재시도·안전 자세 같은 복구에만 씁니다. Groot2로 실행 상태를 볼 수 있습니다.
- **로컬 실행 모드:** 서버 없이 Pi에 있는 시나리오 파일(`config/scenarios/*.yaml`, 지시와 같은 형식)로 같은 행동 트리를 돌립니다. 로봇 내부 통합(15장 단계 3)과 시연 비상 대책에 씁니다. 결과는 로컬에 쌓았다가 서버가 연결되면 보냅니다.
- `mode_manager`: 로봇 모드를 하나로 관리합니다(6-4). 모드에 따라 `twist_mux`의 잠금을 걸고, **주행 중 팔 수납**을 강제합니다. 정지(`stop`)를 받으면 `STOP`으로 바꾸고, 정지 뒤 복귀 절차도 여기서 진행합니다.

**안전 감시**

- `twist_mux`: 디버그 조작·도킹·주행 명령 중 하나를 우선순위로 고르고, 각 입력에 제한 시간을 둡니다.
- `safety_supervisor`: 최종 속도 명령을 한 번 더 걸러 보냅니다. STOP 모드면 0(차체 DISABLE 요청), 팔이 수납 자세가 아니면 주행 0, 디버그 조작이면 속도 상한을 적용합니다. 각 드라이버의 진단 상태를 보고 이상하면 임무를 일시정지합니다.
    - 입력: `/robot/state`(모드·팔 수납), `/diagnostics`, `/power/packs`(팩 전압)
- 이 층은 "감독"입니다. 늦어도 사고가 나지 않게, 실제 정지는 MCU·서보(타임아웃·보호)가 먼저 합니다.
- **하드웨어 비상정지를 뺀 이유:** 이 시제품은 사람이 옆에서 지켜보는 실내 시험용이고, 팔과 바퀴의 힘이 작습니다. 그래서 MCU·서보 자체 보호 + 소프트웨어 정지 + XT30 분리로 갑니다. 산업 현장 로봇이라면 하드웨어 비상정지(STO, 자기유지 회로)는 필수입니다.

**외부 연결 층**

| 노드 | 하는 일 |
| --- | --- |
| `mqtt_bridge` | ROS 2 ↔ MQTT 변환(11장). 이벤트는 로컬 SQLite 대기열에 쌓았다가 브로커가 받았다고 확인(PUBACK)할 때 지움. 연결 상태와 LWT, 서버 연결 감시. 지금 지시에 적힌 설비의 `state`를 구독해 `/equipment/state`로 냄(읽기만) |
| `evidence_uploader` | 근거 이미지와 메타데이터를 HTTP로 백엔드에 올림. 올리지 못하면 대기열에 두고 재연결 때 보냄 |
| `web_video_server` | 머리·손목 영상 HTTP MJPEG |
| `recorder` | 에피소드 시작·종료 서비스. rosbag2(MCAP)로 지정 토픽만 기록 |
| `policy_bridge` (조건부) | 학습 스킬 액션 서버. 관측을 GPU PC 정책 서버로 보내고, 받은 동작 묶음을 팔 제어기 목표로 전달(12장) |
| `foxglove_bridge` (디버그, 선택) | 같은 망 WebSocket. 허용 토픽 목록으로 제한하고, 시연 때는 끔 |

### 6-3. 토픽·액션 목록 (주요)

| 이름 | 타입 | 발행 | 주기 | QoS |
| --- | --- | --- | --- | --- |
| `/scan` | sensor_msgs/LaserScan | d2_driver | 15Hz | 센서용(best effort) |
| `/lidar/points` | sensor_msgs/PointCloud2 | d2_driver | 15Hz 이하 | 센서용 |
| `/head/image_raw` | sensor_msgs/Image | head_camera | 30fps | 센서용 |
| `/wrist/color/image_raw` (D405면 `/wrist/depth/image_rect_raw`도) | sensor_msgs/Image | wrist_camera | 30fps | 센서용 |
| `/imu/data` | sensor_msgs/Imu | bno055 | 100Hz | 센서용 |
| `/odom/wheel` | nav_msgs/Odometry | base_bridge | 100Hz | 신뢰(reliable) |
| `/odom` | nav_msgs/Odometry | EKF | 50Hz | 신뢰 |
| `/base/state` | mm_interfaces/BaseState | base_bridge | 변화 시 + 주기 | 신뢰 + 마지막 값 유지 |
| `/joint_states` | sensor_msgs/JointState | controller_manager | 100Hz | 신뢰 |
| `/cmd_vel` | geometry_msgs/Twist | safety_supervisor | 50Hz | 신뢰 |
| `/bit/state` | mm_interfaces/BitState | bit_manager | 변화 시 + 주기 | 신뢰 + 마지막 값 유지 |
| `/bit/info` | mm_interfaces/BitInfo | bit_manager | 변화 시 | 신뢰 + 마지막 값 유지 |
| `/tool_setter/contact` | mm_interfaces/ToolSetterContact | tool_setter | 변화 시 | 신뢰 |
| `/power/packs` | mm_interfaces/PowerPacks | power_monitor | 주기(실측으로 정함) | 신뢰 |
| `/evidence` | mm_interfaces/Evidence | inspect_bolts | 발생 시 | 신뢰 |
| `/robot/state` | mm_interfaces/RobotState | mode_manager | 2Hz + 변화 시 | 신뢰 + 마지막 값 유지 |
| `/equipment/state` | mm_interfaces/EquipmentState | mqtt_bridge | 변화 시 | 신뢰 + 마지막 값 유지 |
| `/events` | mm_interfaces/Event | 각 스킬·mission_executor | 발생 시 | 신뢰 |
| `/diagnostics` | diagnostic_msgs/DiagnosticArray | 각 드라이버 | 1Hz | 신뢰 |

- 주기는 개정 A의 초기값입니다. `/joint_states`처럼 서보 버스 주기에 달린 값은 서보 5개가 한 버스를 쓰므로 실측으로 다시 정합니다.

**사용자 정의 인터페이스 (`mm_interfaces` 패키지)**

| 종류 | 이름 | 주요 필드 |
| --- | --- | --- |
| msg | `BitState` | bit_id(달린 비트, 없으면 빈 값), state(NO_BIT·ORIENT·RETURN·CHECK_EMPTY·PICK·MEASURE·BIT_READY·FAULT), measured_length, pockets[](pocket_id, bit_id), fault_code, bit_table_version |
| msg | `BitInfo` | bit_id, type, size, fits[], length, torque_limit, speed, bit_table_version (비트 표 파일 내용) |
| msg | `ToolSetterContact` | pressed, stamp |
| msg | `PowerPacks` | 팩별(A·B·C) 전압·전류, stamp |
| msg | `BaseState` | state(DISABLED·ENABLED·FAULT), fault_code, cmd_timeouts, fw_version |
| msg | `EquipmentState` | equipment_id, mode(DISABLED·NO_HOME·HOMING·IDLE·RUNNING·PARKING·FAULT), homed, received_at(MQTT 값을 받은 시각), link(게이트웨이 연결) |
| msg | `InspectResult` | work_order_id, equipment_id, bolt_id, verdict(정상·어긋남·판정 불가), mark_offset_deg, evidence_id |
| msg | `FastenResult` | work_order_id, equipment_id, bolt_id, result 코드, turns(누적 회전수), torque_limit(설정값), saturated, duration_ms, bit_id, bit_table·calibration·fw 버전 |
| msg | `Evidence` | evidence_id, 이미지 경로, 촬영 자세, 시각, work_order_id, bolt_id |
| msg | `RobotState` | mode, order_id, step, step_started_at, bit_id, bit_state, link(서버 연결), errors[], fw·sw·model 버전 |
| msg | `Event` | type, order_id, step, payload(InspectResult·FastenResult 등) |
| action | `ExecuteOrder` | 목표: 지시(단계 목록, 비트 지정) / 진행: 현재 단계 / 결과: 완료·실패 단계와 코드 |
| action | `ChangeBit` | 목표: bit_id(빈 값 = 반납만) / 진행: 상태 / 결과: 결과 코드(OK·NG_RETURN·NG_PICK·NG_MEASURE·NG_WRONG_BIT·ABORTED), 달린 비트, 측정 길이 |
| action | `InspectBolts` | 목표: equipment_id, bolt_id 목록(비우면 그 설비 볼트 전부) / 결과: 볼트별 InspectResult[] |
| action | `AlignToBolt` | 목표: bolt_id, 방식(스크립트·학습) / 결과: 성공·오류 코드 |
| action | `FastenBolt` | 목표: bolt_id, bit_id, 기대 회전수 범위, 제한 시간(토크 한계는 지시가 아니라 비트 표 `fasten`이 정함) / 진행: 단계, 회전수, 부하 / 결과: FastenResult(설비가 멈추지 않았으면 `NG_EQUIPMENT_RUNNING`) |
| action | `StowArm` | 결과: 성공·오류 코드 |
| srv | `SetMode`, `SetBaseState`, `StartEpisode`, `StopEpisode` | |

### 6-4. 로봇 모드

```mermaid
stateDiagram-v2
  [*] --> BOOT
  BOOT --> IDLE: 자가 점검 통과
  IDLE --> AUTO: 지시 수락(서버 또는 로컬)
  AUTO --> PAUSED: 일시정지 · 통신 단절
  PAUSED --> AUTO: 재개 지시
  AUTO --> IDLE: 완료 · 취소
  IDLE --> TELEOP: 조작 권한
  TELEOP --> IDLE: 해제 · 데드맨 끊김
  AUTO --> FAULT: 재시도 초과 · 장치 이상
  FAULT --> IDLE: 원인 해소 후 확인
  IDLE --> STOP: 정지 명령
  AUTO --> STOP: 정지 명령
  PAUSED --> STOP: 정지 명령
  TELEOP --> STOP: 정지 명령
  STOP --> IDLE: 정지 해제 + 소프트웨어 확인 + 차체 다시 ENABLE
```

그림 파일: `diagrams/sw-05-robot-modes.png`

| 모드 | 받는 속도 명령 | 팔 명령(관절 1~4) | 주축 명령(관절 5) |
| --- | --- | --- | --- |
| IDLE | 없음 | 없음 | 없음 |
| AUTO | 주행·도킹(팔이 수납 자세일 때만) | 스킬 | 스킬 |
| PAUSED | 없음(정지 유지) | 현재 자세 유지 | 정지 |
| TELEOP(디버그) | 원격 조작(속도 상한) | 원격 조작(속도 상한) | 조그만 허용 |
| FAULT | 없음 | 없음 | 없음 |
| STOP | 없음(차체 DISABLE) | 현재 자세 유지 | 정지 |

- **정지 명령:** 관제 웹의 **정지 버튼**(MQTT 즉시 명령 `stop`) 또는 디버그 조작기의 정지 버튼입니다. IDLE·AUTO·PAUSED·TELEOP 어디서든 `STOP`으로 갑니다.
- **주행 중 팔 수납:** AUTO에서도 팔이 수납 자세가 아니면 `safety_supervisor`가 주행 속도를 0으로 막습니다. 주행 단계 앞에는 행동 트리가 `StowArm`을 넣습니다.
- **통신 단절:** 서버 연결이 끊기면 지금 단계를 안전하게 마친 뒤 PAUSED로 갑니다. 다음 단계는 실행하지 않습니다(FR-27). 재연결 뒤 서버의 재개 지시를 기다립니다.
- **정지 뒤 복귀 절차:** 정지 해제(즉시 명령 `clearStop`) → 소프트웨어 확인(드라이버 진단 정상) → 차체 `ENABLE` → 달린 비트 다시 확인(`MEASURE`) → IDLE.
- **소프트웨어 정지의 한계:** Pi와 통신이 살아 있어야 동작합니다. Pi가 멈추면 MCU·서보 자체 보호가 대신합니다(NUCLEO 명령 타임아웃 감속 정지, 서보 토크 제한·과부하 보호, 주축은 정한 회전수에서 멈춤). 최후 수단은 XT30 분리입니다.
- **로컬 실행 모드:** 서버 대신 Pi의 시나리오 파일로 지시를 받아 AUTO로 들어갑니다. 모드 자체는 같습니다.

### 6-5. 점검·정비 한 번의 흐름

```mermaid
sequenceDiagram
  participant G as 설비 게이트웨이
  participant S as 서버·백엔드
  participant P as 사전 검증(트윈)
  participant M as mission_executor
  participant N as Nav2·도킹
  participant K as 스킬
  participant V as 주축 서보
  G->>S: 이상 점수 상승
  Note over S: 판단1 · 출동
  S->>M: 점검 지시 · equipment_id · 볼트 목록
  M->>N: 이동 · 설비 도킹
  N-->>M: 도킹 완료
  M->>K: InspectBolts · 볼트별 토크 마킹
  K-->>M: 볼트별 결과 · 근거 이미지
  M->>S: 근거 보고 · 어느 볼트가 돌았는지 · event + HTTP 이미지
  Note over S: 판단2 · 진동 근거 + 마킹 근거 + 운영자 승인
  opt 오경보면
    S->>M: 복귀 지시 · 이상 없음으로 종료·기록
  end
  S->>P: 사전 검증 요청
  P-->>S: 도달성 · 충돌 통과
  S->>G: 설비 명령 · PARK → DISABLE
  G-->>S: state DISABLED
  S->>M: 정비 지시 · bolt_id · bit_id
  Note right of S: bit_id는 체결 볼트 표에서 찾음
  M->>K: ChangeBit · 차체 위 랙 · 이동 없음
  Note right of K: 실패면 재시도 → 서버 보고 → 사람 개입
  K-->>M: BIT_READY
  Note over K: 설비 DISABLED 한 번 더 확인
  M->>K: AlignToBolt · FastenBolt
  K->>V: 토크 한계 · 연속 회전
  V-->>K: 속도 0 + 부하 포화
  K-->>M: 결과 OK · 회전수
  M->>S: 결과 보고 · event
  S->>G: 설비 명령 · ENABLE → HOME → RUN
  G->>S: 등속 구간 진동 특징값
  Note over S: 판단4 · 기준선 복귀 → 마감
  S->>M: 복귀 지시
  M->>N: 언도킹 · 복귀
```

그림 파일: `diagrams/sw-06-mission-sequence.png`

- 서버와 `mission_executor` 사이 메시지는 모두 `mqtt_bridge`를 거칩니다(MQTT). 근거 이미지만 HTTP로 따로 올라갑니다.
- 체결의 빠른 반응(토크 한계)은 주축 서보 안에서 끝나고, Pi는 "속도 0 + 부하 포화"를 보고 완료를 판정합니다.
- **비트 교체에 이동이 없습니다.** 비트 랙이 차체 위에 있으므로, 어디서든(설비 앞에 도킹한 채로도) `ChangeBit`을 할 수 있습니다.
- **진동은 "이 설비에 풀린 체결부가 있다"와 "모터 쪽인지 끝 쪽인지"(S_A/S_B 변화 비)까지**를 알려 줍니다. 어느 볼트인지는 토크 마킹(`InspectBolts`)이 정합니다.
- **설비는 정비 동안 멈춥니다.** 서버가 정비 지시 전에 멈추고(`PARK` → `DISABLE`), 결과 OK 뒤에 다시 돌립니다(`ENABLE` → `HOME` → `RUN`). 판단4는 재가동 뒤 등속 구간 측정으로 합니다. 점검(`InspectBolts`)은 카메라만 쓰므로 설비가 도는 중에도 합니다.
- **체결 볼트 표:** 설비 등록부의 일부입니다. 서버 DB가 원본이고, 로봇은 `equipment_cache.yaml` 사본을 씁니다. CMMS 작업 지시에 필요 공구가 적히는 것과 같습니다.

| 체결 볼트 표 항목 | 내용 |
| --- | --- |
| bolt_id, equipment_id, joint | 어느 설비의 어느 체결부인지 |
| 머리 종류·크기, bit_id | 맞는 비트(정비 지시에 들어감) |
| 볼트 위치 | 설비 마커 기준 |
| 기대 회전수 범위 | `FastenBolt` 판정 기준(실측) |
| 토크 마킹 기준 이미지 | `InspectBolts` 판정 기준 |

| 경로 | 흐름 | 끝 |
| --- | --- | --- |
| 정상 | 볼트 풀림 → 진동 이상 → 점검 지시 → 이동·도킹 → 현장 확인(볼트별 토크 마킹 + 진동) → 근거 보고(어느 볼트) → 판정 + 승인 → 사전 검증 → 설비 정지 → 정비 지시(bolt_id·bit_id) → 비트 교체(차체 위 랙) → 재체결 → 설비 재가동 → 결과 확인 | 진동 기준선 복귀 → 마감 |
| 오경보 | 현장 확인 결과 이상 없음(마킹 이상 없음) | "이상 없음"으로 종료, 오경보로 기록 |
| 실패 | 비트 교체 실패 → 재시도 → 그래도 실패 → 볼트로 가지 않음 | 서버 보고 → 사람 개입 |

### 6-6. 프로세스 배치와 실행

장애가 서로 번지지 않게 프로세스를 나누고, 각 묶음을 systemd 서비스로 띄워 죽으면 다시 살립니다.

| 프로세스 묶음 | 노드 | 우선순위 |
| --- | --- | --- |
| safety | safety_supervisor, twist_mux | 높음 |
| control | controller_manager(+ 버스 드라이버, so101_arm, arm_controller, spindle_controller) | 높음(실행 우선순위를 가장 높게) |
| drivers | base_bridge, tool_setter, power_monitor, bno055, d2_driver | 보통 |
| perception | head_camera + apriltag(머리), wrist_camera + apriltag(손목) | 보통. 같은 컨테이너에 넣어 영상을 복사 없이 전달 |
| navigation | EKF, slam_toolbox, Nav2, docking_server | 보통 |
| manipulation | move_group | 보통 |
| mission | mission_executor, mode_manager, bit_manager, inspect_bolts, fasten, stow_arm | 보통 |
| connectivity | mqtt_bridge, evidence_uploader, web_video_server, policy_bridge, (foxglove_bridge) | 낮음 |
| recording | recorder | 낮음 |

- **실시간 루프는 Pi에 없습니다.** 속도·위치 루프와 즉시 보호는 MCU·서보 안에 있습니다.
- **Pi 부하 대응:** 액티브 쿨러, 실행 우선순위(controller_manager 높게), 카메라 설정(해상도·fps·MJPEG), 무거운 추론은 GPU PC로. 부하는 단계 1(위험 측정)에서 잽니다.
- **런치 구성:** `mm_bringup`의 런치 파일 하나에서 인자로 실행 대상을 바꿉니다.
    - `sim:=true|false`: 실물 또는 Gazebo
    - `mock_hw:=true`: 가짜 팔·차체, `mock_bit:=true`: 가짜 비트 관리자(8장)
    - `local_run:=<시나리오>`: 로컬 실행 모드
    - `policy:=true`: policy_bridge 켜기, `record:=true`: 기록 켜기, `debug:=true`: foxglove_bridge 켜기
- **ROS 2 통신 설정:** `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`로 DDS가 로봇 밖을 찾지 않게 합니다. 같은 PC에서 여러 시뮬레이션을 띄울 때를 위해 `ROS_DOMAIN_ID`도 따로 씁니다. 망의 멀티캐스트 정책과 무관해집니다.

### 6-7. 좌표계(TF)

```mermaid
flowchart LR
  map --> odom --> base_link
  base_link --> laser_link
  base_link --> imu_link
  base_link --> head_camera_link --> head_camera_optical_frame
  base_link --> bit_rack --> POCKET["pocket_{n}"]
  base_link --> tool_setter
  base_link --> arm_base_link
  arm_base_link -->|관절 1~4| wrist_flex_link
  wrist_flex_link --> wrist_camera --> wrist_camera_optical_frame
  wrist_flex_link -->|관절 5 · 주축| J5["5번 관절 링크 · 드라이버 헤드"]
  J5 --> tool0
  tool0 -.->|비트 길이 · 툴 세터 측정| TCP["tool_tcp"]
  map -.->|마커 등록 + 도킹 때 태그| EQ["equipment_{id}"]
  EQ -.->|체결 볼트 표| BOLT["bolt_{id}"]
```

그림 파일: `diagrams/sw-07-tf-tree.png`

- **`tool0`까지는 URDF에 고정**합니다. `tool0`은 비트 홀더 바닥(5번 축 위)입니다. 드라이버 헤드, 비트 랙(`bit_rack`, `pocket_{n}`), 툴 세터(`tool_setter`)도 고정이라 URDF에 넣습니다.
- **`tool0`→`tool_tcp`만 실행 중에 바뀝니다.** `bit_manager`가 비트 길이(툴 세터 측정값, 없으면 비트 표 명목값)로 발행합니다. 비트를 바꾸면 TF와 MoveIt 부착 물체, 트윈의 비트 모델이 함께 바뀝니다.
- **손목 카메라는 `wrist_flex_link`(4번 링크, 손목 굽힘)에 고정합니다.** 주축과 함께 돌지 않아 케이블이 꼬이지 않고, 비트 끝과 볼트 머리를 같은 시점에서 봅니다. 드라이버 헤드는 5번 관절 링크(주축)에 붙습니다.
- **좌표 정합(FR-25):** 설치할 때 설비의 마커를 지도 기준으로 등록해 `equipment_{id}`를 설비 등록부에 넣고, 알려진 점을 팔로 찍어 맞는지 확인합니다. 같은 값이 트윈과 사전 검증에도 들어가므로 가상 검증 결과를 실물에 그대로 쓸 수 있습니다. 도킹할 때는 태그 인식으로 다시 갱신합니다.
- **볼트 좌표** `bolt_{id}`는 체결 볼트 표의 볼트 위치(설비 마커 기준)로 계산합니다. 비트 랙과 툴 세터는 차체에 고정이라 CAD 값을 쓰고, 팔로 찍어 확인합니다.

---

## 7. 설비 감시 소프트웨어 (NUCLEO #1 + 관제 PC 게이트웨이)

모형 설비의 구성은 하드웨어 문서 4-3을, 센서 자리·측정 규격·이상 시나리오는 `docs/vibration-measurement.md`를 따릅니다.

- **구동:** NEMA17 → 모터 브래킷 → 커플링 → 리드 스크류 → 필로우 블록 A·B, 그 사이를 알루미늄 이송 블록이 왕복합니다. 모두 베이스판 위에 고정합니다.
- **체결부 3곳:** 모터 브래킷(**주 이상**), 필로우 블록 A, 필로우 블록 B. 볼트는 모두 M4, 머리가 위이고, 볼트마다 토크 마킹을 그립니다.
- **센서:** ADXL345 2개, 3축 기록. **S_A는 모터 브래킷 세로판 위쪽, S_B는 필로우 블록 B 하우징 윗면**입니다. 기판 뒷면 전체를 순간접착제로 붙입니다.
- 로봇의 BNO055는 진동 용도로 쓰지 않습니다.

### 7-1. 처리 흐름

| 단계 | 어디서 | 하는 일 |
| --- | --- | --- |
| 샘플링 | ADXL345 ×2 + NUCLEO #1 | 센서마다 자체 클록으로 일정 간격 샘플링, FIFO 워터마크 → MCU가 FIFO를 비우고 블록 시각·센서 번호·운동 상태·방향을 붙여 전송(4-5) |
| 회전 속도 | NUCLEO #1 | **출력한 스텝 주파수가 곧 축 회전 속도**입니다(엔코더 없음, 탈조가 없을 때). 블록마다 그동안 출력한 스텝 수를 함께 보냄 |
| 시리얼 수신 | 게이트웨이 | CRC·순번 검사, 빠진 블록 표시, 센서 번호로 나눔, 블록 시각 간격으로 실제 샘플 주기 추정(센서 클록 오차 보정) |
| 구간 고르기 | 게이트웨이 | **운동 상태가 등속인 블록만** 씀. 가속·감속 블록은 회전 주파수가 변해서 버림. 방향(+·−)과 축 회전 속도로 구간에 이름표를 붙임 |
| 버퍼 | 게이트웨이 | 센서·축별 버퍼에 한 등속 구간씩 쌓고, 분석 블록(4096샘플) 단위로 자름 |
| 스펙트럼 | 게이트웨이 | Hann 창 + Welch 평균 FFT(50% 겹침, **한 등속 구간 안에서만**). 주파수 축을 축 회전 주파수(스텝 수로 계산)로 나눠 **차수(1X, 2X…)로 정규화** |
| 특징값 | 게이트웨이 | 아래 표. **센서별로**(S_A, S_B) 따로 냄 |
| 이상 점수 | 게이트웨이 | **같은 속도·같은 방향** 기준선과 비교한 거리 → 임계값 + 연속 횟수 규칙(FR-02 제안). 결정권은 없음 |
| 발행 | 게이트웨이 → MQTT | 등속 구간마다 특징값 + 이상 점수, 가끔 원본 스냅샷, 상태·이벤트(11장) |
| 운전 명령 중계 | 서버 → 게이트웨이 → NUCLEO #1 | MQTT `.../cmd`를 형식·순서만 검사해 `EQ_CTRL`·`EQ_CMD`로 바꿈. 설비가 그 상태가 되면 `CMD_DONE`. 판단하지 않음 |
| 추이·판정 | 서버 | 판단1(출동), 판단4(재가동 뒤 기준선 복귀), 설비 정지·재가동 시점 |

- **F103에는 FPU가 없고 RAM이 20KB입니다.** 4096샘플 블록도 담기 어려우므로 FFT와 특징값 계산은 게이트웨이가 합니다.
- **등속 구간 길이:** 측정 1회에 분석 블록 3개(50% 겹침)를 쓰면 등속 데이터가 약 5.1초 필요합니다. 그래서 스트로크는 "이송 속도 × 5.1초 + 가속·감속 거리" 이상이어야 합니다(`docs/vibration-measurement.md` 2-4).
- **로봇 Pi는 게이트웨이를 겸하지 않습니다.** 로봇은 움직이고, 꺼지면 감시도 멈추기 때문입니다. 2차에는 Wi-Fi MCU 노드(ESP32 등)로 독립 IoT 노드를 만들 수 있습니다.
- **모의·실측 구분(FR-01, NFR-04):** 모든 설비 메시지에 `dataSource`(`MEASURED`·`SIMULATED`)를 넣습니다. 가짜 설비(`tools/mock_equipment`)는 기록 재생이나 합성 신호를 `SIMULATED`로 보냅니다.

### 7-2. 특징값

| 특징 | 계산 | 풀림과의 관계 |
| --- | --- | --- |
| RMS (가속도, 속도) | 센서·축별 전체 크기. 속도는 가속도 스펙트럼을 적분 | 전체 진동 크기. ISO 20816처럼 이상 **감지**에 씀 |
| 1X·2X 크기 | 축 회전 주파수와 그 2배 성분 | 모터축과 나사축이 어긋나면 커짐(정렬 불량은 2X가 커지는 경우가 많음) |
| 3X~10X, 0.5X | 고조파·반고조파 성분 | 헐거운 접촉은 비선형이라 많이 풀면 늘어남 |
| **50X 측대역** | 50X ± 1X, ± 2X 성분 | 모터 전기 주기(1.8° 모터 = 50X) 성분이 브래킷 흔들림 때문에 회전 주기로 변조됨 |
| 첨도, 크레스트 팩터 | 시간 파형 통계 | 브래킷이 들썩이며 부딪히는 충격 |
| 축별 비율 (X:Y:Z) | 축마다 크기 비교 | 들썩임(Z)·축 방향 밀림(X) |
| **S_A/S_B 변화 비** | 기준선 대비 변화량의 비 | 크면 모터 쪽, 작으면 끝 쪽이 풀린 것 |

- **특징값은 센서별로 냅니다.** S_A와 S_B를 따로 계산하고, 둘 다 기준선과 비교합니다.
- **진동은 "풀린 체결부가 있다"와 "어느 쪽인지"까지입니다.** 어느 볼트인지는 토크 마킹(카메라)이 정합니다.
- **감지와 진단을 나눕니다.** 현장 기준처럼 전체 크기로 이상을 감지하고, 원인은 스펙트럼 무늬로 봅니다.
- **스텝 모터의 50X·200X 성분 자체는 늘 있습니다.** 기준선에 포함되므로 이상으로 보지 않고, **기준선 대비 변화**만 봅니다.
- **기준선:** 축 회전 속도별·방향별로 따로 만듭니다. 정상 상태에서 여러 번 다시 조인 뒤의 특징값 분포(평균·흩어짐)입니다. 기준선 파일에는 버전을 붙이고, 이상 점수와 함께 버전을 보냅니다. ML 모델은 선택입니다.
- 모터 브래킷 풀림의 예상 무늬(가설)는 `docs/vibration-measurement.md` 3장에 있습니다.

### 7-3. 구분 가능성 확인 (최우선 실험)

**"정상 재조임 편차 < 풀림 단계별 변화"인가**를 가장 먼저 확인합니다. 정상으로 여러 번 다시 조였을 때 특징값이 흔들리는 폭보다, 볼트를 단계별로 풀었을 때의 변화가 커야 진동으로 풀림을 감지할 수 있습니다.

| 체결부 | 볼트 | 비트 | 이 실험에서 | 결과(S_A, S_B) |
| --- | --- | --- | --- | --- |
| 모터 브래킷 → 베이스 | M4 렌치볼트 | `HEX3` | **주 시험**: 단계별 풂(L1·L2·L3) | 실측 |
| 필로우 블록 A → 베이스 | M4 육각 머리 볼트 | `SKT7` | 선택 | 실측 |
| 필로우 블록 B → 베이스 | M4 십자 볼트 | `PH2` | 대조(R1): S_B 변화가 더 큰지 → 위치 판정 확인 | 실측 |

- 순서와 시나리오 코드(N0·L1~L3·R1·F1~F3·S1)는 `docs/vibration-measurement.md` 4~5장을 따릅니다.
- 안 되면 센서를 위쪽으로 옮기거나, 속도를 바꾸거나, 축 끝에 작은 편심 원판을 더합니다. 그래도 안 되면 토크 마킹(영상)을 주 근거로 씁니다(16장).
- **탈조 확인도 이때 합니다.** 스펙트럼의 1X 주파수가 스텝 수로 계산한 값과 맞아야 하고, 원점 오차가 0 근처여야 합니다.

---

## 8. 실물·시뮬레이션·가짜 교체

위쪽 층(추정·인식 이상)은 아래 표의 어느 쪽이 붙어 있는지 모릅니다. **토픽 이름, 메시지 타입, 액션 형식이 같기 때문입니다.**

| 구성 | 실물 | 시뮬레이션(Gazebo + gz_ros2_control) | 가짜(mock) |
| --- | --- | --- | --- |
| 팔 | 버스 드라이버 + `so101_arm` | gz_ros2_control 팔 관절 | ros2_control 내장 `mock_components/GenericSystem` |
| 비트 | `bit_manager` + 실물 랙·툴 세터 | 비트를 붙였다 떼는 동작은 분리 가능한 관절(gz-sim DetachableJoint 등), 툴 세터는 접촉 센서 또는 위치 비교 | 가짜 비트 관리자(정한 비트 길이로 응답, 반납 실패·길이 불일치 주입) |
| 체결 | 주축 서보 토크 한계 + 부하 | 정해진 회전수에서 포화하는 부하 모델 | 정해진 결과 반환, NG 코드 주입 |
| 바퀴 | `base_bridge` + base_fw | Gazebo 차동 구동 | 명령을 그대로 적분하는 가짜 오도메트리 |
| 센서 | 각 드라이버 | Gazebo 센서 → 같은 토픽 이름 | rosbag 재생 |
| 설비 | NUCLEO #1 + 게이트웨이 | (없음) | `tools/mock_equipment`: 기록 재생·합성 진동, 풀림 주입, 운전 명령에 상태로 응답(`HOME`·`PARK`·`DISABLE` 흉내), `dataSource: SIMULATED` |
| 서버 쪽 로봇 | `mqtt_bridge` (`mm-01`) | 같은 브리지 (`sim-01`) | `tools/mock_robot`(로봇 없이 MQTT만 발행) |
| 로봇 쪽 서버 | 관제 PC 백엔드 | 같음 | 로컬 실행 모드 또는 `tools/mock_server`(지시를 보내고 결과를 받음) |

- **mock_robot·mock_equipment:** 단계 1(걷는 뼈대)에서 백엔드 담당에게 넘겨, 서버·웹이 로봇과 설비 없이 끝에서 끝까지 흐름을 돌려 볼 수 있게 합니다.
- **시뮬레이션 로봇:** 체결 결과까지 나오므로 트윈 시연에서 "감지 → 출동 → 비트 교체 → 체결 → 마감" 전체 흐름을 보여 줄 수 있습니다. Isaac Sim은 학습용(LeIsaac)으로만 씁니다(12장).

---

## 9. 설정·보정·버전

| 파일 | 내용 | 누가 읽나 |
| --- | --- | --- |
| `mm_bringup/config/robot.yaml` | 바퀴 반지름·간격, 엔코더 분해능, 속도·가속 한계, 모드별 상한, base_fw 파라미터(PI 이득, 명령 타임아웃, 전류 한계) | base_bridge → base_fw(`BASE_CONFIG`), safety_supervisor |
| `config/bits/<bit_id>.yaml` | 비트 표(5-2)와 메시 | bit_manager, fasten, 관제 3D 트윈, 사전 검증 서비스 |
| `config/bit_rack.yaml` | 포켓별 초기 배치(P1 = HEX3, P2 = SKT7, P3 = PH2). 실행 중 포켓 표는 `bit_manager`가 바뀔 때마다 저장 | bit_manager |
| `mm_bringup/config/cameras/*.yaml` | 카메라 내부 파라미터(보정 결과) | 카메라 드라이버, apriltag, inspect_bolts |
| `mm_bringup/config/equipment_cache.yaml` | 서버 설비 등록부 사본: 마커 위치, **체결 볼트 표**(bolt_id, 머리 종류·크기, bit_id, 위치, 기대 회전수, 토크 마킹 기준) | equipment_locator, inspect_bolts, fasten |
| `mm_bringup/config/scenarios/*.yaml` | 로컬 실행 모드 시나리오(지시와 같은 형식) | mission_executor |
| `calibration_version` | 보정 묶음 버전 문자열 | 모든 결과 기록에 포함 |
| `gateway/config.yaml` | 설비 ID, 시리얼 포트, 분석 창, 특징 목록, 임계값·연속 횟수, 운전 속도 목록, equip_fw 파라미터(리드, 스트로크 두 끝, 주차 위치, 원점 속도·제한 시간·물러남 거리, 가감속 램프, ODR·범위·워터마크) | 설비 게이트웨이 → equip_fw(`EQ_CONFIG`) |
| `gateway/baselines/<equipmentId>-<속도>-<방향>-<버전>.json` | 정상 기준선(속도별·방향별) | 설비 게이트웨이 |

**추적성:** 결과 하나에서 **펌웨어 버전(base_fw·equip_fw), 소프트웨어 커밋, 보정 버전, 비트 표 버전, 기준선 버전, (학습 정책이라면) 모델 버전**까지 거슬러 올라갈 수 있게, `RobotState`·`FastenResult`와 설비 MQTT 메시지에 버전을 함께 싣습니다.

---

## 10. 저장소 구성

```
mm-robot/
├─ interfaces/                 # 계약: 여기를 먼저 고치고 생성 코드를 갱신
│  ├─ mcu/messages.yaml        # MCU 프레임 정의 → C 헤더·Python 모듈 생성
│  ├─ mqtt/*.schema.json       # 로봇·설비 ↔ 서버 JSON 형식
│  └─ http/evidence.yaml       # 근거 이미지 업로드 형식
├─ config/
│  ├─ bits/                    # 비트 표 <bit_id>.yaml + 메시 (로봇·트윈·사전 검증이 함께 씀)
│  └─ bit_rack.yaml            # 포켓별 초기 배치
├─ firmware/
│  ├─ common/mcu_proto/        # 프레임·CRC (C) + 생성 헤더
│  ├─ base_fw/                 # NUCLEO #2 · 차체
│  └─ equip_fw/                # NUCLEO #1 · 모형 설비
├─ gateway/                    # 설비 게이트웨이 (관제 PC, Python): 수신·FFT·특징값·이상 점수·MQTT
├─ ros2_ws/src/
│  ├─ mm_interfaces/           # msg · srv · action
│  ├─ mm_description/          # xacro(tool0까지 + 드라이버 헤드·비트 랙·툴 세터), 메시, 센서 위치
│  ├─ mm_bringup/              # launch, config
│  ├─ mm_drivers/              # base_bridge, tool_setter, power_monitor, d2_driver
│  ├─ mm_bus/                  # 버스 드라이버 + 하드웨어 컴포넌트 so101_arm + spindle_controller (C++)
│  ├─ mm_moveit_config/        # MoveIt 설정 (사전 검증 서비스도 같은 것을 씀)
│  ├─ mm_localization/         # EKF 설정, equipment_locator
│  ├─ mm_skills/               # bit_manager, inspect_bolts, fasten, stow_arm
│  ├─ mm_mission/              # 행동 트리, mode_manager, 로컬 실행 모드
│  ├─ mm_safety/               # safety_supervisor, twist_mux 설정
│  └─ mm_connectivity/         # mqtt_bridge, evidence_uploader, recorder, policy_bridge
├─ sim/                        # Gazebo 월드·런치, 학습용 LeIsaac 장면
└─ tools/
   ├─ mock_robot/              # 서버 팀용 가짜 로봇
   ├─ mock_equipment/          # 기록 재생·합성 진동
   ├─ mock_server/             # 로봇 단독 시험용 가짜 서버
   └─ dataset/                 # MCAP → LeRobot 데이터셋 변환
```

- 게이트웨이를 이 저장소에 두는 이유: `mcu_proto`의 Python 모듈과 시험 벡터를 펌웨어와 함께 쓰기 때문입니다.

---

## 11. 외부 연결과 배치

### 11-1. 시연 배치

| 장비 | 연결 | 올라가는 소프트웨어 |
| --- | --- | --- |
| 로봇 Pi 5 | Wi-Fi(전용 공유기 5GHz, 인터넷 불필요, 고정 IP) | ROS 2 전체(6장) |
| 관제 PC = 로컬 서버 | 유선 | MQTT 브로커, 백엔드(Spring Boot)·DB, 관제 웹(3D 트윈·영상·승인·중단), 사전 검증 서비스(MoveIt), 설비 게이트웨이, 시간 서버(chrony) |
| GPU PC (RTX 5080) | 유선 | 정책 서버(LeRobot 비동기 추론, 조건부), Gazebo, Isaac Sim/LeIsaac, 학습 |
| NUCLEO #1 | USB → 관제 PC | equip_fw |
| NUCLEO #2 | USB → Pi 5 | base_fw |
| EC2 | 시연 경로 밖 | 개발·스테이징. 같은 compose를 설정 하나로 전환 |
| GPU 서버(H100) | 시연 경로 밖 | 큰 모델 학습, (조건부) Cosmos 증강. Isaac Sim은 RT 코어가 없는 H100에서 돌지 않으므로 RTX 5080에서 |

- 무선은 로봇만 씁니다. 관제 PC와 GPU PC는 유선입니다.

| 연결 | 매체 | 오가는 것 |
| --- | --- | --- |
| 로봇 ↔ 관제 PC | Wi-Fi · MQTT | 지시·상태·즉시 명령·이벤트 |
| 로봇 → 관제 PC | Wi-Fi · HTTP | 영상(MJPEG), 근거 이미지 업로드 |
| 로봇 ↔ GPU PC | Wi-Fi | (학습 스킬 실행 중에만) 관측 ↔ 동작 묶음 |
| NUCLEO #1 ↔ 관제 PC | USB 시리얼 | 설비 블록 프레임·상태·위치 / (반대 방향) 운전 명령 |
| NUCLEO #2 ↔ Pi 5 | USB 시리얼(CAN 프레임 모양) | 바퀴 명령·카운트·상태 |
| Pi 5 ↔ 서보 | TTL 반이중 버스 | 팔 서보 5개(5번 = 주축) |

### 11-2. ROS 2 ↔ 외부 변환 규칙

| ROS 2 / 출처 | 방향 | 외부 | 변환 규칙 |
| --- | --- | --- | --- |
| `mqtt_bridge` 연결 | → | MQTT `mm/v1/{robotId}/connection` | 연결 시 ONLINE(retain), 끊기면 브로커가 LWT로 CONNECTIONBROKEN |
| `/robot/state` | → | MQTT `mm/v1/{robotId}/state` | 1Hz + 변화 시, retain. 모드·지시 ID·단계·비트·오류·버전 |
| `/joint_states` | → | MQTT `.../telemetry/joints` | 10Hz로 솎아냄(섀도우 트윈용) |
| TF `map→base_link`, `/odom` | → | MQTT `.../telemetry/base` | 10Hz, x·y·θ·속도 |
| `/bit/state` | → | MQTT `.../telemetry/bit` + `state`의 비트 필드 | 비트 ID·상태·포켓 표(JSON 키는 camelCase, 예: `bitId`). 관제 3D가 달린 비트·포켓 표를 표시 |
| `/events` | → | MQTT `.../event` | QoS 1, 로컬 대기열에 쌓았다가 확인 후 삭제 |
| `/evidence` | → | HTTP 업로드(백엔드) | 이미지 + 메타데이터. 이벤트에는 이미지 ID만 |
| `ExecuteOrder` 액션 | ← | MQTT `.../order` | JSON 검증 → 액션 목표. 비트 지정(`bitId`, 첫 단계 `CHANGE_BIT`) 포함, 조건 분기 없음. 수락·거절은 state로 |
| `SetMode`·액션 취소 | ← | MQTT `.../instantActions` | pause·resume·cancel·stop·clearStop |
| 영상 토픽 | → | HTTP MJPEG(web_video_server) | 관제 웹이 직접 가져감. 640×480, 15~30fps |
| (조건부) 관측 ↔ 동작 묶음 | ↔ | GPU PC 정책 서버 | LeRobot 비동기 추론 연결. 학습 스킬 실행 중에만(12장) |
| (디버그) `/cmd_vel_teleop` 등 | ← | WebSocket(foxglove_bridge) | TELEOP에서만 유효, 끊기면 정지. 시연 때 끔 |
| rosbag2(MCAP) | → | 파일 복사 | 에피소드 단위로 GPU PC에 복사 → LeRobot 변환 |

**설비 쪽 (게이트웨이가 발행하고, 운전 명령만 받음)**

| 토픽 | 방향 | 내용 |
| --- | --- | --- |
| `mm/v1/equipment/{equipmentId}/telemetry/vibration` | 게이트웨이 → | 등속 구간마다 센서별 특징값, 이상 점수, S_A/S_B 변화 비, 축 회전 속도·방향, 기준선 버전, `dataSource`. 가끔 원본 스냅샷(`kind: snapshot`) |
| `mm/v1/equipment/{equipmentId}/state` | 게이트웨이 → | 설비 모드(`DISABLED`·`NO_HOME`·`HOMING`·`IDLE`·`RUNNING`·`PARKING`·`FAULT`), 원점 확정, 이송 블록 위치, 축 회전 속도, 마지막 명령 ID, 센서 연결, 게이트웨이 연결(LWT). 로봇 `mqtt_bridge`도 이것을 구독함 |
| `mm/v1/equipment/{equipmentId}/event` | 게이트웨이 → | 이상 점수 임계값 넘음·복귀, `CMD_DONE`·`CMD_REJECTED`, 설비 고장, 원점 오차, 블록 빠짐 |
| `mm/v1/equipment/{equipmentId}/cmd` | ← 서버 | `ENABLE`·`HOME`·`RUN`(축 회전 속도)·`STOP`·`PARK`·`DISABLE`·`CLEAR_FAULT` + `cmdId`. 예시는 하드웨어 문서 9-3 |

| 설비 명령 | → NUCLEO #1 | 받는 조건 |
| --- | --- | --- |
| `ENABLE` · `DISABLE` · `CLEAR_FAULT` | `EQ_CTRL` | 언제나(`CLEAR_FAULT`는 FAULT일 때) |
| `HOME` | `EQ_CMD` 원점 잡기 | ENABLED |
| `RUN` | `EQ_CMD` 왕복 운전 + 속도 | 원점 확정 + **기준선이 있는 속도** |
| `STOP` · `PARK` | `EQ_CMD` 정지 · 주차 | ENABLED |

### 11-3. 통신이 끊길 때

**네트워크 없이도 돌아야 하는 것:** MCU 명령 타임아웃 정지, 서보 정지 유지, 진행 중 단계 마무리, 주행·위치 추정, 스크립트 스킬, 설비 샘플링·특징 추출(게이트웨이가 버퍼링).

| 상황 | 로봇 | 관제·서버 |
| --- | --- | --- |
| Wi-Fi·브로커 끊김 | 지금 단계를 안전하게 마치고 PAUSED(FR-27). 다음 단계는 실행하지 않음. 이벤트·결과·근거 이미지는 로컬 대기열에 쌓음 | LWT로 "통신 단절" 표시 |
| 다시 연결 | 쌓인 이벤트를 순서대로 다시 보냄(store-and-forward), 상태 다시 발행, 서버의 재개 지시를 기다림 | 로봇 상태와 작업 상태를 다시 맞춤 |
| 정책 서버 끊김 | 동작 묶음이 바닥나면 서보는 마지막 위치 유지 → 일정 시간 뒤 학습 스킬 실패 보고(12장) | 실패 이벤트 수신 |
| 설비 게이트웨이 끊김 | 설비 상태를 모르므로 `AlignToBolt`·`FastenBolt`를 시작하지 않음(체결 중이면 주축 정지) → `NG_EQUIPMENT_RUNNING` | 게이트웨이 LWT로 "설비 연결 끊김". 설비는 마지막 명령대로 동작 |
| 서버 자체가 없음 | 로컬 실행 모드로 시나리오 실행(비상 대책) | 없음 |

- **서버 연결 감시:** 브로커 연결(keepalive)과 함께, 백엔드가 자기 연결 상태를 LWT와 함께 발행하게 해서(제안: `mm/v1/server/connection`) 백엔드만 죽은 경우도 알아챕니다.

### 11-4. 디지털 트윈과의 연결

URDF 하나가 원본이고, 트윈은 네 가지 역할을 합니다. 1차 목표 수준은 Kritzinger 분류의 **섀도우 + 사전 검증**입니다.

| 역할 | 무엇을 | 로봇 소프트웨어와의 연결 |
| --- | --- | --- |
| 섀도우 | 관제 3D·RViz가 실물 상태를 따라 움직임. 비트를 바꾸면 비트 모델과 랙의 포켓 표시도 바뀜 | MQTT `telemetry/joints`·`base`·`bit` |
| 사전 검증(FR-24) | 지시 전에 정차 자세 도달성·충돌을 MoveIt으로 확인. 통과해야 출동. 물리 시뮬레이션이 아니라 기구학 | 같은 URDF·MoveIt 설정·비트 표·설비 등록부(체결 볼트 표) |
| 좌표 정합(FR-25) | 실물 배치를 마커 기준으로 지도·트윈에 등록, 알려진 점을 팔로 찍어 확인 | equipment_locator, 등록 결과 → 설비 등록부(6-7) |
| 시뮬레이션 로봇 | Gazebo + gz_ros2_control, 같은 MQTT 계약(`sim-01`) | 8장 |

---

## 12. 학습 연결 (조건부, D6)

- **기본은 스크립트 스킬입니다.** 학습은 정렬 구간(접근·비트 정렬) 같은 좁은 구간에만 조건부로 씁니다. 힘이 필요한 접촉 구간(밀착·회전)은 스크립트로 둡니다.
- **학습 후보는 그대로 `AlignToBolt`입니다.** 동작 공간은 **관절 1~4**이고, 5번 주축은 스킬(`spindle_controller`)이 제어합니다.
- **비트 교환은 학습하지 않습니다.** 정해진 위치의 반복 동작이라 스크립트입니다(5-3).
- **볼트 종류가 3개입니다.** 정책 입력에 비트 ID(볼트 종류)를 넣거나, 종류별로 따로 학습합니다. 데이터는 종류별로 나눠 모읍니다.
- **ROS 2가 서보 버스의 유일한 주인입니다.** LeRobot은 학습·추론 라이브러리로만 씁니다(D5).
- **같은 액션 인터페이스:** 학습 스킬은 `AlignToBolt`처럼 스크립트 스킬과 같은 액션으로 노출합니다. 행동 트리에서는 스킬만 바꿔 끼웁니다. 참고 사례는 LeKiwi(Pi 5 + SO-101 + 노트북)입니다.

**데이터 수집 선택지**

| 방법 | 내용 | 주의 |
| --- | --- | --- |
| (a) 손으로 끄는 시연 | 팔 한 대를 손으로 움직이며 **손목 카메라만** 기록(손이 화면에 안 찍힘). 관절 1~4만 기록하고, 주축은 스킬이 돌림 | 관절 토크를 끈 상태의 기록 품질 확인 |
| (b) 휴대폰 원격 조작 | LeRobot이 지원하는 휴대폰 조작 | 지연·정밀도 확인 |
| (c) 실물 팔 = 리더 → Isaac 트윈 = 팔로워 | LeIsaac. 시뮬레이션 데이터와 섞어 쓸 수 있음 | 실물·시뮬레이션 차이 |
| 리더 암 | 최고 품질 선택지. 조건부 2차 | 부품 추가 |

- 관측 입력으로 관절 + 마커 자세(environment_state)를 함께 쓰는 것도 선택지입니다.
- **학습·평가 데이터 분리, 모의·실측 구분(NFR-04):** 에피소드 메타데이터에 넣고, 시연과 같은 조명에서 녹화합니다.

**기록과 변환**

- Pi에서는 rosbag2(MCAP)로 기록하고, 영상은 카메라가 낸 MJPEG을 그대로 저장합니다(Pi에서 다시 인코딩하지 않음).
- PC에서 LeRobot 데이터셋으로 변환·인코딩합니다(`tools/dataset`). 영상 기준(30fps)으로 가장 가까운 관절 값을 맞춥니다.

**실행 구조**

- `policy_bridge`가 관측(손목 영상, 관절 상태, 비트 ID)을 GPU PC 정책 서버로 보내고, 받은 **동작 묶음(action chunk)** 을 `arm_controller`(관절 1~4) 목표로 넘깁니다.
- **비동기 추론(LeRobot):** 지금 묶음을 실행하는 동안 다음 묶음을 계산해 네트워크 지연을 흡수합니다.
- **실패 처리:** 묶음이 바닥나면 서보는 마지막 위치를 유지하고, 일정 시간이 지나면 스킬 실패를 보고합니다. 관절 한계·속도 한계·작업 공간 제한은 `policy_bridge`가 한 번 더 걸러 넘깁니다.
- **학습 위치:** RTX 5080(ACT 정도면 충분) 또는 H100(큰 모델).

**Cosmos 3 (Could)**

- 시뮬레이터가 아니라 월드 파운데이션 모델입니다. 역할은 **학습 데이터 증강**(깊이·분할 조건으로 조명·배경을 바꾸는 전이, Nano·Super만, H100에서)과 (선택) 영상 이해 보조입니다.
- 디지털 트윈이나 정책 제어로는 쓰지 않습니다.
- **확인 실험(실행 가능 · 로봇 형상 보존 · 동작 정합)을 통과할 때만** 씁니다.

---

## 13. 진단·로그·시간

- **진단:** 각 드라이버가 `diagnostic_updater`로 상태(통신 오류 수, 온도, 주기)를 내고, 집계기가 모아 `RobotState.errors`로 서버에 보고합니다. 서보 버스 오류 수는 서보(관절)별로 나눠 셉니다.
- **로그:** 프로세스 로그는 journald, 데이터는 rosbag2로 분리합니다.
- **시간:** 관제 PC가 chrony 시간 서버입니다. Pi 5와 GPU PC가 여기에 맞춥니다.
- **MCU 시각 변환:** `base_bridge`와 게이트웨이는 MCU µs 시각과 받은 시각의 차이를 계속 추정해(가장 작은 지연 기준) MCU 시각을 자기 시각으로 바꿉니다. 진동처럼 간격이 중요한 데이터는 MCU 시각을 그대로 씁니다.
- **학습 데이터 변환:** 30fps 영상 기준으로 가장 가까운 값을 맞춥니다.

---

## 14. 시험

| 단계 | 대상 | 방법 |
| --- | --- | --- |
| 단위 | `mcu_proto`, 오도메트리 적분, 회전수 누적(넘침 풀기), 특징값 계산 | C·Python 공용 테스트 벡터. FFT·차수 정규화는 1X·2X를 아는 합성 신호로 확인. pytest·gtest |
| 펌웨어 벤치 | base_fw, equip_fw | 명령 끊김 시 정지, 스톨·과전류 래치(base_fw), 스텝 가감속 램프·왕복·원점 잡기 반복(원점 오차)·운전 중 원점 눌림 래치·이동 한계·`DISABLE` 뒤 원점 다시 요구(equip_fw), IWDG 재시작, 블록 빠짐 표시, 블록의 운동 상태 표시가 실제 램프와 맞는지(로직 분석기) |
| 엔코더 A/B 실험 | Pi GPIO 콜백 vs STM32 타이머 | 같은 엔코더 신호를 둘에 동시에 연결해 저속·고속, Pi CPU 부하 상태에서 카운트 비교. 개루프 vs MCU 속도 루프 + 상위 방향 보정 직진. 명령 끊김 시 정지. 로직 분석기로 증거를 남김 |
| 엔코더 잡음 분류 | 차체 | 전기 잡음 / 펄스 누락 / 양자화를 시험으로 구분 |
| 부품 | 각 스킬 | 가짜 비트 관리자·가짜 팔로 액션 성공·실패·취소 경로 |
| 주축 첫 시험 | 5번 관절 + 드라이버 헤드 | 15장의 첫 시험 세 항목(회전 간섭, 각도 읽기·토크 한계 정지, 반력) |
| 비트 교환 반복 | bit_manager + 실물 랙·툴 세터 | 반납·집기 반복(비트 3종). 잘못된 비트 주입(길이 불일치 → `NG_WRONG_BIT`), 반납 실패 주입(비트가 남음 → 다시 반납 → `NG_RETURN`) |
| 툴 세터 반복성 | tool_setter + bit_manager | 같은 비트 길이를 여러 번 재서 흩어짐 실측 → `length_tol` 결정 |
| 체결 | fasten + 시험 블록 | 볼트 종류별 결합 성공률(`SKT7` → `HEX3` → `PH2`), 반복 체결로 결과 코드 분포와 회전수 범위 실측 |
| 설비 구분 가능성 | 게이트웨이 + 모형 설비 | 정상 재조임 편차 vs 풀림 단계별 변화(7-3, 모터 브래킷 먼저 + 필로우 블록 B 대조, 최우선) |
| 설비 명령 | 서버(또는 `mock_server`) + 게이트웨이 + equip_fw | `PARK` → `DISABLE` → `ENABLE` → `HOME` → `RUN` 순서, 순서가 틀린 명령은 `CMD_REJECTED`, 기준선 없는 속도 거절 |
| 고장 주입 | 전체 | 아래 표 |
| 시뮬레이션 | 전체 흐름 | Gazebo `sim-01`로 세 경로(정상·오경보·실패) |
| 실물 | 시스템 | 세 경로 반복, 단계별 성공률·소요 시간 기록(NFR-01) |

**고장 주입**

| 주입 | 기대 동작 |
| --- | --- |
| Wi-Fi 끊기·브로커 끄기 | 지금 단계를 마치고 PAUSED, 관제에 "통신 단절", 재연결 뒤 대기열 전송 |
| NUCLEO #2 USB 뽑기 | base_fw 명령 타임아웃으로 감속 정지, `base_bridge` 진단 오류, 임무 일시정지 |
| 툴 세터 선 뽑기 | 비트 측정 실패 → 재시도 → `ChangeBit` 실패(`NG_MEASURE`) → 볼트로 가지 않음 → 서버 보고 |
| 체결 중 비트 빼기 | 체결 중단(`NG_BIT`) → 서버 보고 |
| 정지(관제 정지 버튼) | 바퀴 DISABLE, 팔 자세 유지, 주축 정지, STOP 모드, 정지 해제 절차 |
| 팩 XT30 뽑기 | 그 회로만 꺼짐, INA226 전압 0, 바퀴 팩이면 base_fw FAULT, 팔 팩이면 서보 응답 없음 → 임무 FAULT |
| 정책 서버 끊기 | 서보 마지막 위치 유지 → 학습 스킬 실패 보고 |
| 설비 USB 뽑기 | 게이트웨이 state에 센서 끊김, 이상 점수 발행 중단 표시. 설비는 마지막 명령대로 계속 |
| 원점 스위치 선 뽑기 | 원점 잡기가 제한 시간을 넘어 FAULT → `event` 설비 고장 → 서버는 출동·재가동을 멈추고 사람 확인 |
| 정비 중 설비 운전(`RUN`) 명령 | 로봇 `FastenBolt`가 주축을 멈추고 `NG_EQUIPMENT_RUNNING` → 서버 보고 |

**CI:** 저장소에 올릴 때마다 `colcon build`·`colcon test`, 펌웨어 두 개 빌드, 게이트웨이 단위 시험을 자동으로 돌립니다.

---

## 15. 구현 순서 (단계)

| 단계 | 소프트웨어 작업 | 끝나면 가능해지는 것 |
| --- | --- | --- |
| 0. 시나리오·계약 | `interfaces/`(messages.yaml, MQTT 스키마, 근거 이미지 형식), 비트 표 형식, `mm_interfaces`, 세 경로 시나리오 | 각 파트가 같은 계약으로 동시에 개발 |
| 1. 걷는 뼈대 + 위험 측정 | **주축 첫 시험(아래, 가장 먼저).** `mock_equipment` → 게이트웨이 → 서버 → 지시 → `mock_robot` → 결과 → 마감까지 가짜로 끝에서 끝까지. 가반하중 실측, 배치 계획, Pi 부하·도킹 플러그인 확인 | 전체 흐름과 가장 큰 미지수 확인 |
| 2. 부품별 실물화 | 차체(base_fw + base_bridge), 팔(버스 드라이버 + spindle_controller), 비트 교환(bit_manager + 랙·툴 세터), 센서 드라이버, 설비(equip_fw + 게이트웨이), 서버, 시뮬레이션을 각각 단독 검증 | 부품마다 실물로 동작 |
| 3. 로봇 내부 통합 | 로컬 실행 모드로 서버 없이 점검 → 비트 교체 → 체결 | 로봇 혼자 한 번의 작업 |
| 4. 시스템 통합 | 가짜를 실물로 하나씩 교체, 사전 검증 연결, 세 경로, 고장 주입 | **설비 이상 → 출동 → 비트 교체 → 체결 → 마감 전체 흐름** |
| 5. 신뢰성·확장 | 반복 시험, A/B 실험, (조건부) 학습 스킬·Cosmos 증강 | 성공률 측정(NFR-01) |
| 6. 시연 준비 | 시연 설정 고정, 로컬 실행 비상 대책 점검 | 시연 |

**주축 첫 시험 (팔의 첫 하드웨어 확인, 가장 먼저)**

그리퍼를 떼고 다음 세 가지를 확인합니다.

1. 5번 관절이 출력물 간섭 없이 360° 넘게 도는지
2. 다회전 스텝 모드(우선, 5-1)에서 현재 각도가 읽히는지, 토크 한계를 걸면 멈추는지, 명령이 끊겨도 정한 회전수에서 멈추는지
3. 최대 체결 토크에서 1번 관절이 밀리지 않는지(반력)

그다음 포크 랙 시제품 반납·집기 반복, 툴 세터 길이 측정 반복성, 볼트 종류별 결합 성공률을 잽니다(값은 실측).

- **원칙:** 계약 → 가짜 → 실물 / 아래에서 위로 / 위험한 미지수부터 / 정지 시험은 모터에 처음 전원을 넣기 전에 / 실패 경로는 정상 경로 바로 다음에.
- **핵심 경로:** 주축 첫 시험 → 비트 랙·툴 세터 → 비트 교체 스킬 → 체결 스킬. 가장 위험한 줄이므로 가장 먼저 시작합니다.
- **처음에 막힐 것:** 서보 토크·반력이 작음, 전원(보조배터리 동시 출력, 팔 전압 강하), 계약 누락(단위·좌표 방향). 단계 0·1에서 먼저 확인합니다.
- **병렬 진행:** 단계 0이 끝나면 백엔드 담당은 `mock_robot`·`mock_equipment`로, 트윈 담당은 Gazebo `sim-01`로 나란히 진행합니다.

---

## 16. 확인 대기와 위험

| 항목 | 위험 | 대응 |
| --- | --- | --- |
| **비트 교환·체결 토크 (최우선)** | 서보 토크가 작음(최대 약 2.9N·m, 계속 낼 수 없음) → M4 이하, 정상 조임 = 토크 한계 기준선으로 정의. 반력(1번 관절), 포크 반납 신뢰성, `PH2` 캠아웃, 5번 모드 동작 | 주축 첫 시험(15장)을 가장 먼저. 안 되면 사람이 비트를 바꿔 끼우는 방식, 또는 `SKT7`·`HEX3` 두 종류로 시연(5-5). 같은 `ChangeBit` 액션 |
| 서보 버스 | 관절 5개의 읽기·쓰기 주기에 주축 회전수 누적이 달림 | 버스 주기 실측, 속도 상한을 비트 표 `fasten.speed`로, 관절별 오류 수 진단 |
| 설비 구분 가능성 | 정상 재조임 편차가 풀림 변화보다 크면 진동으로 감지 불가 | 최우선 확인 실험(7-3, 모터 브래킷 먼저). 센서 위치·운전 속도 조정, 축 끝 편심 원판. 안 되면 토크 마킹을 주 근거로 |
| 설비 스텝 모터 탈조 | 스텝을 놓치면 스텝 주파수와 실제 회전이 달라져 차수 분석이 틀어지고, 위치 셈도 틀어짐 | 가감속 램프, 1X 주파수로 확인(7-3), 원점 잡을 때마다 원점 오차 기록, 운전 중 원점 눌림은 즉시 고장 |
| 이송 구간 길이 | 리드가 크면(8mm) 등속 측정에 필요한 스트로크가 길어짐 | 리드·속도를 함께 고름(`docs/vibration-measurement.md` 2-4). 받은 나사로 확인 |
| 설비 운전 명령 합의 | 백엔드가 설비 정지·재가동을 작업 흐름에 넣지 않으면 정비 지시가 막힘 | 서버 팀과 계약 합의(하드웨어 문서 9-3). 그전에는 `mock_server`·로컬 시나리오로 시험 |
| Wi-Fi | 끊김·지연 | 전용 공유기(5GHz), 무선은 로봇만. 끊기면 단계 마무리 후 대기, store-and-forward, 로컬 실행 모드 |
| Pi 5 부하 | 카메라 2대 + 태그 + 지도·주행 + MoveIt + 영상 전송 | 단계 1에서 측정. 액티브 쿨러, 실행 우선순위, 태그 주기·영상 해상도 낮춤, 무거운 추론은 GPU PC |
| 조명 | 사용자 결정은 일반 조명 공장, 팀 문서 NFR-03은 다크팩토리 | **팀 문서와 조율 필요.** 비트 장착 확인은 툴 세터(접촉 스위치)라 조명과 무관. 토크 마킹 판정과 학습 데이터는 시연 조명에서 수집 |
| 설비 시리얼 대역 | 블록 프레임이 ST-LINK 가상 COM 속도를 넘을 수 있음 | ODR을 낮추거나 기록 축을 줄임 |
| D2 드라이버 | ROS 2 지원 불확실 | UART 프로토콜 직접 구현 |
| SO-101 IK(관절 1~4) | 비트 축 회전을 비운 목표라 일반 IK 설정으로는 풀리지 않음 | 회전 자유도 하나를 비운 IK 설정(예: pick_ik), 시험으로 확인 |
| 도킹 플러그인 적합성 | 충전 없는 도크·우리 태그 배치에 맞는지 불확실 | 맞지 않으면 태그 기반 시각 정렬을 직접 작성 |
| 학습 정책 추론 지연 | Wi-Fi 지연으로 동작 묶음이 늦음 | 비동기 추론, 묶음이 바닥나면 정지 → 실패 보고. 학습은 조건부 |
