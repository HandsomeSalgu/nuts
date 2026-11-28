// 로봇이 알려 주는 사유의 표시 이름. 뜻은 mm_interfaces 의 주석(TeleopStart·TeleopEnd·TeleopLocate·TeleopState)과 같다.
import type { LinkStatus } from './link'

export const LINK_LABEL: Record<LinkStatus, string> = {
  connecting: '연결 중',
  open: '연결됨',
  closed: '끊김',
}

/** 서버가 원격 조작 요청을 받지 않은 사유 (API 2.3, 8.6). 로봇이 거절하면(TELEOP_REJECTED) 로봇 사유를 보인다 */
export const SERVER_REASON: Record<string, string> = {
  TELEOP_ACTIVE: '다른 세션이 열려 있음',
  TELEOP_REJECTED: '로봇이 거절함',
  ROBOT_OFFLINE: '로봇이 서버에 연결되어 있지 않음',
  ROBOT_BUSY: '진행 중인 작업이 있음',
  ROBOT_NO_RESPONSE: '로봇이 제때 답하지 않음',
  ROBOT_NOT_FOUND: '모르는 로봇',
  INVALID_REQUEST: '요청 형식이 틀림',
}

/** /teleop/start 거부 (서버 경로면 서버 사유도) */
export const START_REASON: Record<string, string> = {
  ...SERVER_REASON,
  NOT_IDLE: '다른 세션이 진행 중',
  DRIVER_NOT_READY: '관절 측정값이 없거나 오래됨',
  EMPTY_SESSION_ID: '세션 ID 가 비어 있음',
  ARM_POWER_FAILED: '팔을 켜지 못함 (토크·제어기, 로봇 로그 확인)',
}

/** /teleop/end 거부 (서버 경로면 서버 사유도) */
export const END_REASON: Record<string, string> = {
  ...SERVER_REASON,
  NOT_TELEOP: '세션이 이미 끝남',
  SESSION_MISMATCH: '다른 세션',
}

/** /teleop/locate 가 점을 못 찾은 사유 */
export const LOCATE_REASON: Record<string, string> = {
  NOT_READY: '깊이 영상·camera_info 없음',
  STALE_IMAGE: '깊이 영상이 끊김',
  OUT_OF_IMAGE: '영상 밖',
  NO_DEPTH: '깊이 값이 모자람',
  TOO_NEAR: '너무 가까움 (7 cm 미만)',
  TOO_FAR: '너무 멂 (50 cm 초과)',
  NOT_FLAT: '깊이가 고르지 않음 (모서리)',
  NO_JOINT_STATE: '관절 측정값 끊김',
  ARM_MOVING: '팔이 움직이는 중',
  NO_TRANSFORM: '카메라 → 팔 받침 변환 없음',
}

/** /teleop/locate 가 점은 찾았지만 못 가는 사유 */
export const UNREACHABLE_REASON: Record<string, string> = {
  NO_CHAIN: 'URDF 를 아직 못 읽음',
  TCP_MIN_Z: '높이 하한 아래',
  TCP_MIN_RADIUS: '베이스 회전축에 너무 가까움',
  TCP_KEEPOUT: '차체·장착물 금지 구역 안',
  JOINT_RANGE: '관절 범위 밖',
  OUT_OF_REACH: '팔이 닿지 않음',
}

/** TeleopState.limited: 걸린 관절과 작업 공간 한계 */
export const LIMITED_LABEL: Record<string, string> = {
  shoulder_pan: '1번 shoulder_pan',
  shoulder_lift: '2번 shoulder_lift',
  elbow_flex: '3번 elbow_flex',
  wrist_flex: '4번 wrist_flex',
  tcp_min_z: '높이 하한',
  tcp_min_radius: '베이스 축 거리 하한',
  tcp_keepout: '차체·장착물 금지 구역',
  tcp_unavailable: 'TCP 계산 불가 (URDF)',
}

/** 표시 이름 (코드). 모르는 코드면 코드만 */
export const withCode = (labels: Record<string, string>, code: string) =>
  labels[code] ? `${labels[code]} (${code})` : code
