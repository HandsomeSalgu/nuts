# 공구가 향한 곳. 발행: mm_teleop touch_target.py (/teleop/aim), 약 5 Hz.
# 조작 화면이 손목 영상 위에 공구 축과 십자를 그린다 (mm_teleop README 질문 19). 명세에 없다.
# 화소는 색 영상 기준이다 (TeleopLocate 의 u, v 와 같음)
uint32 width    # 영상 크기 [px] (camera_info)
uint32 height
# 공구 축(TCP 에서 접근 방향으로 0~0.30 m)을 영상에 투영한 점들. 영상 안에 드는 것만, TCP 쪽부터
float64[] axis_u
float64[] axis_v
# 축이 깊이 영상의 표면과 만나면 true. 그곳의 화소와 TCP 에서 표면까지 축 방향 거리 [m]
bool hit
float64 hit_u
float64 hit_v
float64 hit_distance
