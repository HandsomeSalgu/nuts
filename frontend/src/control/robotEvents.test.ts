import { describe, expect, it } from 'vitest'
import { arrivedLate, eventDetail, eventTone } from './robotEvents'

describe('eventTone', () => {
  it('종류별 색 (API 8.3)', () => {
    expect(eventTone('CONNECTED')).toBe('ok')
    expect(eventTone('DISCONNECTED')).toBe('danger')
    expect(eventTone('LINK_LOST')).toBe('danger')
    expect(eventTone('STOP_ENTERED')).toBe('warn')
    expect(eventTone('STOP_CLEARED')).toBe('ok')
    expect(eventTone('FAULT')).toBe('danger')
  })

  it('모르는 종류는 회색', () => {
    expect(eventTone('SOMETHING_NEW')).toBe('muted')
  })
})

describe('eventDetail', () => {
  it('연결 값을 말로 바꾼다 (통신 규격 4.1)', () => {
    expect(eventDetail({ type: 'CONNECTED', detail: 'ONLINE' })).toBe('로봇이 접속함')
    expect(eventDetail({ type: 'DISCONNECTED', detail: 'OFFLINE' })).toBe('로봇이 정상 종료함')
    expect(eventDetail({ type: 'DISCONNECTED', detail: 'CONNECTIONBROKEN' })).toBe('응답이 없어 끊긴 것으로 봄')
  })

  it('정지는 누가 걸고 풀었는지', () => {
    expect(eventDetail({ type: 'STOP_ENTERED', detail: 'SERVER' })).toBe('서버가 정지시킴')
    expect(eventDetail({ type: 'STOP_ENTERED', detail: 'LOCAL' })).toBe('로봇이 스스로 정지함')
    expect(eventDetail({ type: 'STOP_CLEARED', detail: 'LOCAL' })).toBe('로봇에서 해제함')
  })

  it('고장과 모르는 값은 받은 그대로', () => {
    expect(eventDetail({ type: 'FAULT', detail: 'FATAL GRIPPER_FAULT: 그리퍼 응답 없음' })).toBe('FATAL GRIPPER_FAULT: 그리퍼 응답 없음')
    expect(eventDetail({ type: 'DISCONNECTED', detail: 'WHATEVER' })).toBe('WHATEVER')
  })

  it('비어 있으면 -', () => {
    expect(eventDetail({ type: 'CONNECTED', detail: null })).toBe('-')
    expect(eventDetail({ type: 'CONNECTED', detail: '  ' })).toBe('-')
  })
})

describe('arrivedLate', () => {
  const at = (s: number) => `2026-11-16T10:00:${String(s).padStart(2, '0')}.000+09:00`

  it('5초 넘게 늦게 받았으면 참', () => {
    expect(arrivedLate({ occurred_at: at(0), received_at: at(6) })).toBe(true)
  })

  it('바로 받았거나 시각이 같으면 거짓', () => {
    expect(arrivedLate({ occurred_at: at(0), received_at: at(1) })).toBe(false)
    expect(arrivedLate({ occurred_at: at(3), received_at: at(3) })).toBe(false)
  })

  it('시각을 읽지 못하면 거짓', () => {
    expect(arrivedLate({ occurred_at: 'x', received_at: at(9) })).toBe(false)
  })
})
