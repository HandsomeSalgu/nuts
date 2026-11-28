# 차체 MCU(NUCLEO #2) 상태. 발행: mm_drivers base_bridge.py (/base/status)
# MCU 의 BASE_STATUS(10 Hz + 바뀔 때)를 받을 때마다, MCU 프레임이 끊기면 그때 한 번 더 낸다.
# 비트 뜻은 interfaces/mcu/messages.yaml 의 BASE_STATUS.

uint8 DISABLED=0
uint8 ENABLED=1
uint8 FAULT=2
uint8 state           # DISABLED · ENABLED · FAULT (link_ok 가 false 면 마지막으로 받은 값)
bool link_ok          # 최근 link_timeout 안에 MCU 프레임을 받음
uint8 faults          # 래치된 고장 비트 (CLEAR_FAULT 전까지)
string[] fault_names  # faults 를 이름으로: STALL_L, ENCODER_R, OVERCURRENT_L ...
bool cmd_timeout_active  # MCU 가 BASE_CMD 끊김으로 감속 정지 중 (고장 아님)
bool iwdg_reset       # MCU 의 마지막 재시작이 워치독 때문
uint32 cmd_timeouts   # MCU 가 켜진 뒤 명령 끊김 횟수
uint16 last_seq       # MCU 가 마지막으로 받은 BASE_CMD 순번
string firmware       # BASE_INFO: git 커밋 8자리 (+ "-dirty"). 아직 모르면 ""
