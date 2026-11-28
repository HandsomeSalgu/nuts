# 원격 조작 상태. Docs/spec/teleop-protocol.md 4.3 state.teleop 과 같은 내용에 armed 를 더했다.
# 바뀔 때 바로, 그 밖에는 1 Hz 로 낸다. 발행: mm_teleop teleop_node.py (/teleop/state)

string session_id  # 진행 중인 세션. 없으면 ""
uint32 last_seq    # 마지막으로 받아들인 명령 번호 (명령마다가 아니라 상태를 낼 때만 갱신, 보통 1 Hz)
bool holding       # 명령이 T_hold 넘게 끊겨 멈춰 있음. 화면에 "연결 지연으로 멈춤"
bool armed         # 0 명령을 받아 움직일 수 있음. false 면 화면에 "손을 뗐다가 다시 누르세요" (명세에 없음)
# 범위 끝·앞섬 제한·측정값 없음으로 이번 주기에 멈추거나 느려진 관절 (mm_teleop teleop_motion).
# TCP 조작에서는 작업 공간 한계 이름도 들어간다: tcp_min_z (높이 하한), tcp_min_radius (베이스 축
# 거리 하한), tcp_keepout (차체·장착물 금지 상자, -68 질문 24), tcp_unavailable (URDF 에서 TCP 사슬을 못 읽음)
string[] limited
# 터치 이동(SPACE_POINT)이 목표 TCP 에 닿았고 팔도 따라와(관절마다 0.05 rad 안) 손을 떼도 그 자리에 선다
# (-68, 명세에 없음)
bool reached
# 세션이 없을 때만: 마지막 세션을 teleop_node 가 스스로 끝낸 사유 (명세 4.4 TELEOP_ENDED reason).
# SESSION_TIMEOUT (명령이 T_session 넘게 없음), ARM_LOST (팔이 오류로 빠짐, -207).
# 요청(/teleop/end)으로 끝났거나 세션이 있으면 ""
string ended_reason
