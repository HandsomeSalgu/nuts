# equipment/gateway

- 설비 게이트웨이. 기준 문서: `Docs/spec/equipment-protocol.md`(MQTT), `Docs/spec/api.md` 6.4·7.1(HTTP).
  명세와 코드가 다르면 코드를 임의로 맞추지 말고 명세를 고치는 MR을 먼저 올린다.
- 의존성은 uv: `uv sync`, `uv run pytest`. 라이브러리 추가는 사람 확인 후 `uv add` (`uv.lock` 함께 커밋).
- `SerialEquipment`(실제 NUCLEO #1, 명령 중계)는 **사람이 작성한다** (모터 제어). AI 는 채우지 않는다.
- 게이트웨이는 통신이 끊겨도 설비를 멈추지 않는다 (규격 4.1). 시간 초과는 결과만 알린다.
- 비밀 값(`GATEWAY_MQTT_PASSWORD`, `GATEWAY_DEVICE_KEY`)은 환경 변수로만 받는다. 인자·로그·커밋에 넣지 않는다.
