# 원격 조작 명령 하나. Docs/spec/teleop-protocol.md 4.2 의 teleop 메시지와 같은 내용이다.
# 지금은 조종 화면이, 나중에는 MQTT 브리지가 보낸다. 받는 쪽은 mm_teleop teleop_node.py.
# 값은 최대 속도에 대한 비율이다. 누르고 있는 동안 계속 보내고, 손을 떼면 모두 0 인 메시지를 보낸다.
# SPACE_POINT(터치 이동, -68)는 아직 명세에 없다 (로봇 쪽 먼저, 명세 T-13).

string session_id   # /teleop/start 로 시작한 세션. 다르면 버린다
uint32 seq          # 세션 안에서 1부터 매기는 번호. 마지막으로 받은 번호 이하면 버린다

uint8 SPACE_JOINT = 0
uint8 SPACE_TCP = 1  # 끝단 조작 (명세 T-11, mm_teleop README 질문 11~17)
uint8 SPACE_POINT = 2  # 터치 이동 (-68, mm_teleop README 질문 18~26)
uint8 space

# space = SPACE_JOINT: 관절 1~4 속도 비율 [-1, 1]. 순서 shoulder_pan, shoulder_lift, elbow_flex, wrist_flex
# 다른 space 면 모두 0 이어야 한다
float64[4] joint
# space = SPACE_TCP: 공구 접근 방향 기준 x(앞, 공구가 향한 쪽), y(왼쪽, 수평), z(위, 접근축에 수직)
# 이동과 접근 기울기 pitch(+ = 공구를 위로, TCP 는 제자리) 의 속도 비율 [-1, 1].
# 다른 space 면 모두 0 이어야 한다
float64[4] tcp
# space = SPACE_POINT: 터치한 점, 팔 받침(arm_base_link) 기준 [m] (/teleop/locate 의 point).
# 노드가 이 점 바로 위 point_standoff(기본 3 cm)를 목표 TCP 로, 공구는 수직(아래)으로 잡고 누르고 있는 동안
# 직선으로 가면서 기울기도 함께 바꾼다 (mm_teleop README 질문 25~26).
# 목표에 닿으면 멈추고 TeleopState.reached 를 낸다. 다른 space 면 모두 0 이어야 한다
float64[3] point
# space = SPACE_POINT: 다가가는 빠르기 비율 [0, 1] (1 = TCP 직선 최대 속도). 0 이면 정지 명령이다.
# 다른 space 면 0 이어야 한다
float64 speed

int8 SPINDLE_LOOSEN = -1
int8 SPINDLE_STOP = 0
int8 SPINDLE_TIGHTEN = 1
int8 spindle        # 주축(관절 5, wrist_roll) 조그 방향. 속도는 노드의 고정 조그 속도
