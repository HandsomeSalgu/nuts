// 원격 조작 메시지. 로봇 쪽 정의(robot/src/mm_interfaces, #167·-68)를 그대로 옮긴다.
// 명세(Docs/spec/teleop-protocol.md)에 아직 없는 것: SPACE_POINT·point·speed, reached, 위치 찾기, aim (T-13).
// 서버 경로를 붙일 때(T-13) 이 모양을 명세의 MQTT 메시지로 옮긴다.

/** TeleopCommand.space */
export const SPACE_JOINT = 0
export const SPACE_TCP = 1
export const SPACE_POINT = 2

/** 관절 1~4. TeleopCommand.joint 순서. 5번(wrist_roll, 주축)은 이 화면에서 쓰지 않는다 (-117 질문 1) */
export const ARM_JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex'] as const

/** mm_interfaces/msg/TeleopCommand. 값은 최대 속도에 대한 비율이다 */
export interface TeleopCommand {
  session_id: string
  seq: number
  space: number
  /** 관절 1~4 속도 비율 [-1, 1] (4칸) */
  joint: number[]
  /** 공구 접근 방향 기준 앞·왼·위·기울기 속도 비율 [-1, 1] (4칸) */
  tcp: number[]
  /** 터치한 점, 팔 받침(arm_base_link) 기준 [m] (3칸) */
  point: number[]
  /** 터치 이동 빠르기 비율 [0, 1] */
  speed: number
  /** 주축 조그 (-1, 0, 1). 이 화면은 늘 0 */
  spindle: number
}

/** mm_interfaces/msg/TeleopState (/teleop/state) */
export interface TeleopState {
  session_id: string
  last_seq: number
  /** 명령이 0.25 s 넘게 끊겨 멈춤 */
  holding: boolean
  /** 0 명령을 받아 움직일 수 있음 */
  armed: boolean
  /** 이번 주기에 멈추거나 느려진 관절과 작업 공간 한계 */
  limited: string[]
  /** 터치 이동이 목표에 닿고 팔도 따라옴 */
  reached: boolean
}

/** mm_interfaces/msg/TeleopAim (/teleop/aim). 화소는 손목 색 영상 기준 */
export interface TeleopAim {
  width: number
  height: number
  /** 공구 축(TCP 에서 0~0.30 m)을 영상에 투영한 점들, TCP 쪽부터 */
  axis_u: number[]
  axis_v: number[]
  /** 축이 표면과 만나면 true. 그곳 화소와 TCP 에서 표면까지 거리 [m] */
  hit: boolean
  hit_u: number
  hit_v: number
  hit_distance: number
}

export interface Point3 {
  x: number
  y: number
  z: number
}

/** mm_interfaces/srv/TeleopLocate 응답. 거리를 모르면(NaN) rosbridge 가 null 로 보낸다 */
export interface LocateResult {
  ok: boolean
  reason: string
  point: Point3
  distance: number | null
  reachable: boolean
  unreachable: string
  goal: Point3
}

/** /teleop/start·/teleop/end 응답 */
export interface CallResult {
  accepted: boolean
  reason: string
}

/** 관절 이름 → 측정 위치 [rad] (/joint_states) */
export type Joints = Readonly<Record<string, number>>
