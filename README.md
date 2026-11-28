## 스마트팩토리 완전 자동화를 위한 모바일 매니퓰레이터 기반 설비 유지보수 시스템

### NUTS

> SSAFY 자율프로젝트로 진행 (6인 팀 · 2026-10-13 ~ 2026-11-17)

![alt text](./Docs/images/image.png)
본 프로젝트는 설비 이상으로 발생하는 생산 중단 시간을 줄이고, 그에 따른 비용 손실을 최소화하고자 시작했습니다.

스마트팩토리 설비 유지보수 시스템 **NUTS (Navigation and Unattended Tightening System)**는 정비가 필요한 설비와 대상 볼트가 주어진 상황에서, 해당 설비까지 자율주행한 뒤 로봇팔로 정비 작업을 수행하는 시스템입니다.

핵심은 **ACT 모방학습을 활용해 렌치 끝을 대상 볼트의 수직 위까지 접근·정렬하는 것**입니다. 사람의 시연으로 학습한 로봇팔 동작과, 정해진 회전량으로 도구를 구동하는 체결 제어를 나누어 구성합니다.

운영자는 관제 대시보드에서 작업을 등록하고 로봇 상태와 작업 진행 상황, 실행 이력을 확인할 수 있습니다.

### 로봇
![alt text](./Docs/images/A201-DWG-001_로봇_전체_외형도.png)

### 설비
![alt text](./Docs/images/A201-DWG-002_시연설비_외형도.png)

## 목차

1. [핵심 기능](#1-핵심-기능)
2. [핵심 기술](#2-핵심-기술)
3. [기술 스택 및 아키텍처](#3-기술-스택-및-아키텍처)
4. [저장소 구조](#4-저장소-구조)
5. [문서](#5-문서)
6. [팀원 소개](#6-팀원-소개)

## 1. 핵심 기능

### 1.1 대상 볼트가 지정된 정비 작업

어느 설비의 어떤 볼트가 빠졌는지 사전에 주어진 상황을 전제로 작업을 시작합니다. 정비 대상 설비와 볼트 정보를 바탕으로 작업을 등록하면, 로봇이 SLAM·Nav2 기반 자율주행으로 설비 앞까지 이동합니다. 이후 고정형 체결 도구를 장착한 SO-ARM101 로봇팔로 대상 볼트에 접근합니다.

| 기능 | 설명 |
| --- | --- |
| 작업 등록 및 관리 | 정비 대상 설비와 볼트가 지정된 작업을 생성하고 진행 상태를 관리합니다. |
| 자율주행 | SLAM으로 작성한 지도를 바탕으로 Nav2를 활용해 대상 설비 앞까지 스스로 이동합니다. |
| ACT 기반 접근·정렬 | 렌치 끝을 대상 볼트의 수직 위까지 이동시키고 정렬하는 동작을 학습합니다. |
| 체결 회전 제어 | 접근·정렬 이후 정해진 회전량으로 도구를 구동하는 단계를 별도 코드로 구성합니다. |
| 실시간 관제 | 로봇 상태와 단계별 작업 진행 상황을 확인하고 중단·재개·종료를 요청합니다. |
| 작업 이력 기록 | 단계별 시작·종료 시각, 시도 횟수, 실행 결과와 운영자 조작을 기록합니다. |

> **시연 전제와 범위:** 정비 대상 설비와 빠진 볼트 정보는 사전에 주어집니다. ACT의 목표 범위는 렌치 끝의 접근·정렬까지이며, 체결 회전은 학습 대상에 포함하지 않습니다. 모형 설비와 고정형 체결 도구를 사용합니다.

### 1.2 작업 진행 과정

| 단계 | 수행 주체 | 내용 |
| --- | --- | --- |
| 1. 대상 지정·작업 등록 | 운영자·서버 | 빠진 볼트가 있는 설비와 대상 볼트 정보를 바탕으로 작업을 생성합니다. |
| 2. 작업 지시 | 서버 | 로봇에 작업을 전달하고 단계별 진행 상태를 관리합니다. |
| 3. 자율주행 | 모바일 로봇·Nav2 | 지도를 바탕으로 대상 설비 앞까지 자율주행하고 작업 위치에 정차합니다. |
| 4. 접근·정렬 | 로봇팔·ACT | 렌치 끝이 대상 볼트의 수직 위에 오도록 팔을 움직이고 정렬합니다. |
| 5. 체결 회전 | 별도 제어 코드 | ACT 동작 이후 정해진 회전량으로 도구를 구동하도록 구성합니다. |
| 6. 복귀·기록 | 로봇·서버 | 복귀 후 작업을 종료하고 단계별 실행 결과를 기록합니다. |

### 1.3 실시간 관제 및 원격 조작

관제 웹에서 로봇 상태, 카메라 영상, 작업 진행 상황과 이력을 확인합니다. 운영자는 작업을 중단·재개·종료하거나 원격 조작 화면에서 로봇을 조작할 수 있습니다.

## 2. 핵심 기술

### 2.1 SLAM·Nav2 기반 자율주행

SLAM으로 주행 환경의 지도를 작성하고, Nav2를 활용해 지정된 설비 앞까지 자율주행합니다. 정비 대상 설비가 지정되면 로봇이 작업 위치로 이동하고, 도착 후 로봇팔의 접근·정렬 단계로 이어집니다.

### 2.2 ACT 모방학습 기반 접근·정렬

LeRobot의 **ACT (Action Chunking with Transformers)** 정책으로 사람이 시연한 로봇팔 동작을 학습합니다. 카메라 영상과 관절 상태를 입력으로 활용해 렌치 끝을 대상 볼트의 수직 위까지 접근·정렬하는 것을 목표로 합니다.

| 구분 | 접근·정렬 | 체결 회전 |
| --- | --- | --- |
| 제어 방식 | ACT 모방학습 정책 | 정해진 회전량을 실행하는 코드 |
| 대상 관절 | 팔 관절 1~4 | 5번 관절 |
| 역할 | 렌치 끝을 볼트 수직 위로 이동·정렬 | 도구의 주축을 정해진 양만큼 회전 |

카메라 영상은 ACT가 팔의 다음 동작을 정하기 위한 입력으로 사용합니다. 대상 설비와 볼트는 작업 시작 전에 지정합니다.

### 2.3 시연 데이터 수집과 학습

사람이 로봇팔을 조작한 시연을 수집하고, 관절 1~4의 각도와 영상 데이터를 학습에 활용합니다. 데이터 수집·변환·학습·평가·추론 과정을 관리하며, 학습에 사용하지 않은 시연으로 예측 동작을 평가합니다.

학습 구성과 실행 방법은 [AI 문서](./ai/README.md)를 참고하세요.

### 2.4 작업 상태 관리 및 실시간 통신

서버는 작업 생성부터 지시, 실행 결과 수신, 복귀와 종료까지의 상태를 관리합니다. 로봇과는 MQTT로 작업 지시·중단 명령·상태·결과를 주고받으며, 관제 웹에는 HTTP API와 WebSocket으로 작업 정보와 상태 변경을 전달합니다.

시작·종료 시각, 시도 횟수와 운영자 조작을 기록해 작업 진행 과정을 확인할 수 있도록 합니다.

### 2.5 개발·검증 환경과 발전 방향

ROS 2 기반 로봇 소프트웨어와 시뮬레이션 환경을 구성해 로봇 모델과 동작을 검토했습니다. Isaac Sim, Gazebo, MoveIt 2 관련 구성은 저장소에서 함께 관리합니다.

추가 시연 데이터 확보와 ACT 학습을 통해 대상 볼트 위치 변화에 대응하는 범위도 넓히고자 합니다.

## 3. 기술 스택 및 아키텍처

### 3.1 기술 스택

| 영역 | 기술 및 장비 |
| --- | --- |
| Frontend | React, TypeScript, Vite, Recharts |
| Backend | Java 21, Spring Boot, Spring Security, Spring Data JPA, Flyway |
| Database | PostgreSQL |
| 통신 | HTTP API, WebSocket, MQTT 5, EMQX, rosbridge |
| 로봇 소프트웨어 | ROS 2 Jazzy, slam_toolbox, Nav2, ros2_control, so101_hardware |
| Physical AI | Python, PyTorch, LeRobot, ACT, GPU 서버 학습·추론 서버 |
| 하드웨어 | 이동 차체, SO-ARM101, 고정형 체결 도구, Raspberry Pi 5, NUCLEO-F103RB |
| 자율주행 센서 | CygLiDAR D2 |
| 카메라 | Logitech C920, Intel RealSense D405 |
| 개발·검증 | Isaac Sim, Gazebo, MoveIt 2 |
| 인프라 | AWS EC2, Docker Compose, Jenkins, Caddy |

### 3.2 전체 시스템 아키텍처

![alt text](./Docs/images/시스템아키텍쳐.png)

관제·업무 처리는 AWS EC2, 로봇 제어는 Raspberry Pi 5, ACT v2 학습·추론은 GPU 서버에서 수행합니다. 아래는 로컬 저장소의 연결 설정과 ACT v2 추론 코드를 기준으로 정리한 구성입니다.



- **관제 경로:** 웹 → Caddy → Spring Boot → EMQX → 로봇의 `mqtt_bridge`. 로봇 상태와 실행 결과는 반대 방향으로 전달합니다.
- **ACT 추론 경로:** GPU 서버가 로봇의 rosbridge에 직접 연결해 머리·손목 영상과 `/joint_states`를 구독하고, 관절 1~4의 목표를 `/teleop/joint_target`으로 발행합니다.
- **영상 조회 경로:** 카메라 → 로봇의 `web_video_server` → Spring Boot 영상 중계 API → 관제 웹. 서버에서 로봇 영상 주소에 접근할 수 있도록 설정한 경우에 사용합니다.

### 3.3 로봇 내부 제어 아키텍처

자율주행은 LiDAR·지도·차체 제어 경로를 사용하고, 팔의 접근·정렬과 체결 회전은 서로 다른 제어기로 수행합니다.

![alt text](<./Docs/images/로봇 내부 제어 아키텍처@1x.png>)

SLAM은 지도를 만드는 단계이고, Nav2는 저장된 지도와 LiDAR·오도메트리를 활용해 지정된 설비 앞으로 이동하는 단계입니다. ACT는 팔 관절 1~4의 접근·정렬을 담당하고, 5번 관절의 체결 회전량은 별도 코드로 제어합니다.

### 3.4 실행 흐름과 연결 범위

시연 흐름은 **대상 지정·작업 등록 → 설비 앞까지 자율주행 → ACT 접근·정렬 → 별도 체결 회전 → 복귀·기록**입니다.

구성도는 통신 경로와 개별 제어 구조를 나타냅니다. 로컬 저장소의 `mqtt_bridge` 작업 단계 처리기에는 stub이 남아 있어, 서버의 작업 지시가 자율주행·ACT·체결 전체를 자동으로 이어 실행하는 통합 경로까지 완료된 것으로 표시하지 않았습니다.

개발·검증 환경으로 Isaac Sim, Gazebo, MoveIt 2를 관리하며, 배포는 Jenkins와 Docker Compose를 사용합니다.

| 근거 | 확인할 내용 |
| --- | --- |
| [서버 프록시 설정](./infra/caddy/Caddyfile) | 웹·API·WebSocket·MQTT 외부 연결 경로 |
| [로봇 서버 연결](./robot/src/mm_connectivity/README.md) | MQTT 연결·원격 조작·작업 실행부 범위 |
| [ACT v2 추론 코드](./ai/scripts/act_v2_rosbridge_trial.py) | GPU 서버 추론·영상 및 관절 상태 구독·목표 발행 |
| [실물 주행 구성](./robot/src/mm_bringup/README.md) | SLAM·Nav2·차체 연결 |
| [팔 하드웨어 구성](./robot/src/so101_hardware/README.md) | 관절 1~4 위치 제어·5번 회전 제어 |
| [인프라 구성 및 배포](./infra/README.md) | EC2·컨테이너·CI/CD |

## 4. 저장소 구조

| 디렉터리 | 내용 |
| --- | --- |
| [ai](./ai/) | ACT 모방학습 데이터 수집·변환·학습·평가·추론 스크립트와 실험 기록 |
| [backend](./backend/) | Spring Boot 기반 작업·설비 관리 API, MQTT 연동, WebSocket 상태 전달 및 영상 중계 |
| [frontend](./frontend/) | React 기반 실시간 관제 대시보드, 작업 이력 조회 및 원격 조작 화면 |
| [robot/src](./robot/src/) | ROS 2 패키지: SLAM·Nav2 주행, 서버 연결, 센서 드라이버, 로봇팔 제어 및 시뮬레이션 |
| [robot/rpi](./robot/rpi/) | Raspberry Pi 설정, 장치 연결, 자동 시작 구성 및 실물 로봇팔 실행 스크립트 |
| [robot/tools](./robot/tools/) | 시연 데이터 변환, 모의 서버, 조종 화면 등 개발·검증 도구 |
| [firmware](./firmware/) | 차체·모형 설비의 MCU 펌웨어, 공통 통신 코드 및 호스트 테스트 |
| [equipment](./equipment/) | 설비 게이트웨이와 진동 분석 개발 자료 (현재 시연 범위 밖) |
| [interfaces](./interfaces/) | MCU 통신 메시지 정의 및 관련 인터페이스 자료 |
| [infra](./infra/) | EC2·Docker Compose·Caddy 구성, Jenkins 파이프라인 및 배포·백업 스크립트 |
| [bot](./bot/) | 수정 요청 봇 서버와 관련 테스트 |
| [Docs](./Docs/) | 프로젝트 기획·요구사항·API·통신 명세, 하드웨어 설계 및 CAD 자료 |
| [scripts](./scripts/) | 공통 품질 검사, 파트별 검사 및 개발 보조 스크립트 |

## 5. 문서

### 기획·설계

- [프로젝트 개요](./Docs/PROJECT_OVERVIEW.md)
- [프로젝트 기획서](./Docs/PROJECT_PLAN.md)
- [요구사항 정의서](./Docs/REQUIREMENTS.md)
- [하드웨어 아키텍처](./Docs/hardware_docs/docs/hardware-architecture.md)
- [소프트웨어 아키텍처](./Docs/hardware_docs/docs/software-architecture.md)
- [로봇·설비 CAD 및 출력 파일](./Docs/hardware_docs/CAD/)

### 컨벤션·협업

- [Git 브랜치·커밋·MR 컨벤션](./Docs/GIT_CONVENTION.md)
- [AI 활용·검증·리뷰 가이드](./Docs/AI_GUIDE.md)

### API·통신

- [관제 API 명세](./Docs/spec/api.md)
- [데이터베이스 ERD](./Docs/spec/erd.md)
- [작업 상태 및 전이 규칙](./Docs/spec/task-state.md)
- [로봇–서버 통신 규격](./Docs/spec/robot-server-protocol.md)
- [원격 조작 통신 규격](./Docs/spec/teleop-protocol.md)

### 로봇·AI

- [실물 로봇 설정·장치 연결](./robot/rpi/README.md)
- [SLAM·Nav2 자율주행 구성](./robot/src/mm_bringup/README.md)
- [로봇팔 하드웨어·관절 제어](./robot/src/so101_hardware/README.md)
- [ACT 데이터 수집·학습·평가](./ai/README.md)
- [로봇팔 시연 데이터 수집 가이드](./ai/docs/arm-data-collection.md)
- [AI 학습·추론 환경](./ai/docs/compute-env.md)

### 인프라·배포

- [EC2 서버 구성·CI/CD](./infra/README.md)

> 기획·설계 문서에는 초기 계획과 변경 이력이 포함되어 있습니다. 현재 시연 범위는 이 README의 핵심 기능을 참고하세요.

## 6. 팀원 소개

<!-- TODO: GitHub 핸들 확인, 상세 역할 채우기 -->

<table>
  <tr>
    <td align="center"><img src="./Docs/images/member-handsomesalgu.jpg" width="100" height="100" style="border-radius:50%"/></td>
    <td align="center"><img src="./Docs/images/member-lsmin124.png" width="100" height="100" style="border-radius:50%"/></td>
    <td align="center"><img src="./Docs/images/member-queenyoon123.png" width="100" height="100" style="border-radius:50%"/></td>
    <td align="center"><img src="./Docs/images/member-minyeongg.jpg" width="100" height="100" style="border-radius:50%"/></td>
    <td align="center"><img src="./Docs/images/member-pearlseo73.png" width="100" height="100" style="border-radius:50%"/></td>
  </tr>
  <tr>
    <td align="center"><b>권태혁</b></td>
    <td align="center"><b>이승민</b></td>
    <td align="center"><b>박윤진</b></td>
    <td align="center"><b>박민영</b></td>
    <td align="center"><b>서진주</b></td>

  </tr>
  <tr>
    <td align="center">@HandsomeSalgu</td>
    <td align="center">@LsMin124</td>
    <td align="center">@queenyoon123</td>
    <td align="center">@minyeongg</td>
    <td align="center">@pearlseo73</td>
  </tr>
  <tr>
    <td align="center">PM</td>
    <td align="center">HW</td>
    <td align="center">BE</td>
    <td align="center">INFRA</td>
    <td align="center">AI</td>
  </tr>

</table>
