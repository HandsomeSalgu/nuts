import { describe, expect, it } from 'vitest'
import { defaultRange, fmtRate, fmtSeconds, fromInput, goalState, parseRange, toInput } from './metrics'

const verdicts = (success: number, partial: number, failure: number, pending: number) => ({ success, partial, failure, pending })

describe('측정 기간 입력', () => {
  it('ms 를 KST 분 단위 입력 값으로 바꾼다', () => {
    expect(toInput(Date.parse('2026-11-16T05:00:30Z'))).toBe('2026-11-16T14:00')
  })

  it('입력 값에 초와 KST 오프셋을 붙인다', () => {
    expect(fromInput('2026-11-16T14:00')).toBe('2026-11-16T14:00:00+09:00')
  })

  it('형식이 틀리거나 없는 날짜면 null', () => {
    expect(fromInput('')).toBeNull()
    expect(fromInput('2026-11-16')).toBeNull()
    expect(fromInput('2026-13-40T14:00')).toBeNull()
  })

  it('기본 기간은 오늘 0시(KST)부터 다음 분까지', () => {
    expect(defaultRange(Date.parse('2026-11-16T14:03:20+09:00'))).toEqual({ from: '2026-11-16T00:00', to: '2026-11-16T14:04' })
  })

  it('KST 자정 직후에도 오늘 날짜를 쓴다 (UTC 로는 전날)', () => {
    expect(defaultRange(Date.parse('2026-11-16T00:10:00+09:00')).from).toBe('2026-11-16T00:00')
  })

  it('맞는 기간은 서버에 보낼 값으로 바꾼다', () => {
    expect(parseRange({ from: '2026-11-16T14:00', to: '2026-11-16T18:00' })).toEqual({
      range: { from: '2026-11-16T14:00:00+09:00', to: '2026-11-16T18:00:00+09:00' },
    })
  })

  it('빈 칸이 있으면 막는다', () => {
    expect(parseRange({ from: '', to: '2026-11-16T18:00' })).toHaveProperty('error')
  })

  it('시작이 끝보다 앞이 아니면 막는다 (같아도 막는다)', () => {
    expect(parseRange({ from: '2026-11-16T18:00', to: '2026-11-16T14:00' })).toHaveProperty('error')
    expect(parseRange({ from: '2026-11-16T14:00', to: '2026-11-16T14:00' })).toHaveProperty('error')
  })
})

describe('숫자 표시', () => {
  it('비율은 퍼센트 소수 한 자리', () => {
    expect(fmtRate(0.8)).toBe('80.0%')
    expect(fmtRate(0.909)).toBe('90.9%')
    expect(fmtRate(0)).toBe('0.0%')
  })

  it('값이 없으면 -', () => {
    expect(fmtRate(null)).toBe('-')
    expect(fmtSeconds(null)).toBe('-')
  })

  it('초는 소수 한 자리', () => {
    expect(fmtSeconds(21.4)).toBe('21.4초')
  })
})

describe('goalState (NFR-01 10회 중 8회)', () => {
  it('회차가 없으면 empty', () => {
    expect(goalState({ trials: 0, verdicts: verdicts(0, 0, 0, 0) })).toBe('empty')
  })

  it('10회 중 8회 성공이면 달성', () => {
    expect(goalState({ trials: 10, verdicts: verdicts(8, 1, 1, 0) })).toBe('met')
  })

  it('10회 중 7회 성공이면 미달. 부분성공은 성공으로 치지 않는다', () => {
    expect(goalState({ trials: 10, verdicts: verdicts(7, 3, 0, 0) })).toBe('missed')
  })

  it('판정 대기가 다 성공해야 넘는 경우는 확정 전', () => {
    expect(goalState({ trials: 10, verdicts: verdicts(7, 0, 1, 2) })).toBe('pending')
  })

  it('판정 대기가 남아도 이미 넘었으면 달성', () => {
    expect(goalState({ trials: 10, verdicts: verdicts(8, 0, 0, 2) })).toBe('met')
  })

  it('판정 대기가 다 성공해도 못 넘으면 미달', () => {
    expect(goalState({ trials: 10, verdicts: verdicts(5, 0, 3, 2) })).toBe('missed')
  })
})
