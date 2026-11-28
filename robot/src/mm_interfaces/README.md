# mm_interfaces

모바일 매니퓰레이터 메시지·액션 정의. 이름은 `Docs/hardware_docs/docs/software-architecture.md` 6-3을 따른다.
스킬 액션은 진행(feedback) · 결과 코드 · 사유를 같은 형식으로 돌려준다 (FR-18).

| 정의 | 내용 |
| --- | --- |
| `action/MoveEndEffector.action` | TCP 목표 위치 + 접근 방향 → IK → 팔 이동 (서버 `robot_moveit_config/scripts/ee_goal_server.py`) |
| `srv/StartEpisode.srv`, `srv/StopEpisode.srv` | 시연 에피소드 기록 시작·종료 (서버 `mm_connectivity` recorder) |
| `msg/TeleopCommand.msg`, `msg/TeleopState.msg`, `srv/TeleopStart.srv`, `srv/TeleopEnd.srv` | 관절·끝단(TCP) 공간 원격 조작 명령(속도 비율), 상태, 세션 시작·끝 (`Docs/spec/teleop-protocol.md`, 서버 `mm_teleop`) |
| `srv/TeleopLocate.srv`, `msg/TeleopAim.msg` | 터치 이동: 손목 영상 화소 → 팔 받침 기준 점과 갈 수 있는지, 공구가 향한 곳 (서버 `mm_teleop` `touch_target.py`). `TeleopCommand` 의 `SPACE_POINT` 로 움직인다. 명세에는 아직 없다 (T-13) |
