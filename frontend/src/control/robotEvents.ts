// 로봇 연결·정지 기록 (API 8.3) 을 화면에 보여 줄 말로 바꾼다.
import type { RobotEvent, RobotEventType } from '../api/types'

export type EventTone = 'ok' | 'warn' | 'danger' | 'info' | 'muted'

const TONE: Record<RobotEventType, EventTone> = {
  CONNECTED: 'ok',
  DISCONNECTED: 'danger',
  LINK_LOST: 'danger',
  STOP_ENTERED: 'warn',
  STOP_CLEARED: 'ok',
  FAULT: 'danger',
}

/** 기록 종류의 색. 모르는 종류(서버가 값을 늘렸을 때)는 회색 */
export const eventTone = (type: string): EventTone => TONE[type as RobotEventType] ?? 'muted'

/** connection 값 (통신 규격 4.1) */
const CONNECTION_DETAIL: Record<string, string> = {
  ONLINE: '로봇이 접속함',
  OFFLINE: '로봇이 정상 종료함',
  CONNECTIONBROKEN: '응답이 없어 끊긴 것으로 봄',
}

/** 정지를 건 쪽 (STOP_ENTERED·STOP_CLEARED 의 source) */
const STOP_SOURCE: Record<string, string> = {
  SERVER: '서버가 정지시킴',
  LOCAL: '로봇이 스스로 정지함',
}

/**
 * detail 을 사람이 읽을 말로. 아는 값이 아니면 받은 그대로 보여 준다
 * (FAULT 는 "{level} {code}: {detail}" 형식이라 그대로 둔다, 8.3)
 */
export function eventDetail(e: Pick<RobotEvent, 'type' | 'detail'>): string {
  const raw = e.detail?.trim() ?? ''
  if (!raw) return '-'
  if (e.type === 'CONNECTED' || e.type === 'DISCONNECTED') return CONNECTION_DETAIL[raw] ?? raw
  if (e.type === 'STOP_ENTERED') return STOP_SOURCE[raw] ?? raw
  if (e.type === 'STOP_CLEARED') return raw === 'SERVER' ? '서버가 해제함' : raw === 'LOCAL' ? '로봇에서 해제함' : raw
  return raw
}

/** 로봇이 보낸 시각과 서버가 받은 시각이 이만큼 넘게 벌어지면 받은 시각도 보여 준다 (끊긴 동안 쌓였다가 늦게 온 기록) */
const LATE_MS = 5_000

export function arrivedLate(e: Pick<RobotEvent, 'occurred_at' | 'received_at'>): boolean {
  const gap = Date.parse(e.received_at) - Date.parse(e.occurred_at)
  return Number.isFinite(gap) && gap > LATE_MS
}
