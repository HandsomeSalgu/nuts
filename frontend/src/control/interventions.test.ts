import { describe, expect, it } from 'vitest'
import { interventionWhat, interventionWhen } from './interventions'

const STEPS = [
  { seq: 1, step: 'NAVIGATE' as const },
  { seq: 7, step: 'FASTEN' as const },
]

describe('interventionWhen (API 4.9 phase)', () => {
  it('작업 시작 전과 끝난 뒤', () => {
    expect(interventionWhen({ phase: 'BEFORE', step_seq: null }, STEPS)).toBe('작업 시작 전')
    expect(interventionWhen({ phase: 'AFTER', step_seq: null }, STEPS)).toBe('작업 끝난 뒤')
  })

  it('단계 안이면 단계 번호와 이름을 보여 준다', () => {
    expect(interventionWhen({ phase: 'STEP', step_seq: 7 }, STEPS)).toBe('단계 7 체결')
  })

  it('작업에 없는 단계 번호면 번호만 보여 준다', () => {
    expect(interventionWhen({ phase: 'STEP', step_seq: 9 }, STEPS)).toBe('단계 9')
  })

  it('단계 번호가 없으면 단계 안이라고만 한다', () => {
    expect(interventionWhen({ phase: 'STEP', step_seq: null }, STEPS)).toBe('단계 안')
  })

  it('모르는 값은 그대로 보여 준다', () => {
    expect(interventionWhen({ phase: 'LATER', step_seq: null }, STEPS)).toBe('LATER')
  })
})

describe('interventionWhat (API 4.9 type)', () => {
  it('종류를 말로 바꾼다', () => {
    expect(interventionWhat({ type: 'ROBOT_MOVED' })).toBe('로봇을 손으로 옮김')
    expect(interventionWhat({ type: 'TOOL_FITTED' })).toBe('비트·공구를 끼워 줌')
    expect(interventionWhat({ type: 'EQUIPMENT_OPERATED' })).toBe('설비를 손으로 조작함')
    expect(interventionWhat({ type: 'FASTENER_TOUCHED' })).toBe('너트·볼트를 손으로 만짐')
    expect(interventionWhat({ type: 'OTHER' })).toBe('기타')
  })

  it('모르는 종류는 그대로 보여 준다', () => {
    expect(interventionWhat({ type: 'NEW_KIND' })).toBe('NEW_KIND')
  })
})
