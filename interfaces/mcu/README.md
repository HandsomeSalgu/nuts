# interfaces/mcu — MCU 시리얼 메시지

NUCLEO(차체 #2·설비 #1) ↔ Pi 5·설비 게이트웨이 사이 시리얼 프레임과 메시지의 **정의 원본 하나** (하드웨어 문서 7장,
software-architecture 4-3, 명세 Q-1). 여기를 먼저 고치고 생성 파일을 다시 만든다.

```
| SOF 0xAA | ID (u16 LE) | LEN (0~8) | DATA | CRC-16/CCITT-FALSE (u16 LE, ID·LEN·DATA) |   921,600 bps 8N1
```

| 파일 | 내용 |
| --- | --- |
| `messages.yaml` | 프레임, 메시지(ID·필드·enum·비트), `test_vectors`(값 ↔ 프레임 바이트) |
| `generate.py` | yaml → `robot/src/mm_drivers/nodes/mcu_messages.py`(Pi), `firmware/common/mcu_proto/mcu_messages.h`(펌웨어) |

```bash
python3 interfaces/mcu/generate.py           # 생성 파일 다시 쓰기 (커밋한다)
python3 interfaces/mcu/generate.py --check   # 최신인지 (make check 의 mm_drivers 테스트가 부른다)
```

- 생성 파일을 커밋하는 이유: Pi 배포(`robot/rpi/deploy.sh`)는 `robot/` 만 보내고, 펌웨어는 CubeIDE 프로젝트가 헤더를 그대로 쓴다.
- `status: agreed` 는 하드웨어 문서 7-2·진동 데이터 규격에 바이트까지 정해진 것, `draft` 는 #50 에서 바이트 배치를
  제안한 것이다 (펌웨어 담당 확인 전). 진동 메시지(EQ_CONFIG·ACK·BLOCK·SAMPLE)는 진동 규격 F1 판(`equipment_vibration.yaml`)을 옮겼다.
- 프레임·CRC 코드는 진동 기준 구현(`tools/vibration_ref/vib_ref.py`)과 같고 같은 테스트 벡터를 통과한다
  (`robot/src/mm_drivers/nodes/mcu_frame.py`, 테스트 `robot/src/mm_drivers/test/test_mcu_protocol.py`).
