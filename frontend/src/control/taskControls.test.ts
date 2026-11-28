import { describe, expect, it } from 'vitest'
import type { OperatorActionResponse, OperatorActionUpdated, TaskStatus } from '../api/types'
import { abortElsewhere, buttonsFor, lastActionOf, resumeWaiting } from './taskControls'

const updated = (id: number, taskId: number, result: OperatorActionUpdated['result'], action: OperatorActionUpdated['action'] = 'STOP'): OperatorActionUpdated => ({
  operator_action_id: id,
  task_id: taskId,
  action,
  source: 'OPERATOR',
  result,
  reject_reason: null,
})

const sentResume = (id: number): OperatorActionResponse => ({
  operator_action_id: id,
  task_id: 17,
  action: 'RESUME',
  result: 'PENDING',
  requested_at: '2026-11-13T10:00:00.000+09:00',
  task_status: 'HALTED',
})

describe('buttonsFor', () => {
  it('상태별 버튼 (API 4.5~4.7)', () => {
    expect(buttonsFor('RUNNING', true)).toEqual(['STOP'])
    expect(buttonsFor('HALTED', true)).toEqual(['RESUME', 'ABORT'])
    expect(buttonsFor('PENDING', true)).toEqual(['ABORT'])
  })

  it('종료는 작업 상세(allowAbort)에서만 보인다', () => {
    expect(buttonsFor('HALTED', false)).toEqual(['RESUME'])
    expect(buttonsFor('PENDING', false)).toEqual([])
    expect(buttonsFor('RUNNING', false)).toEqual(['STOP'])
  })

  it('끝난 작업에는 버튼이 없다', () => {
    const finished: TaskStatus[] = ['COMPLETED', 'ABORTED', 'DISMISSED', 'ESCALATED']
    for (const s of finished) expect(buttonsFor(s, true)).toEqual([])
  })
})

describe('abortElsewhere', () => {
  it('종료할 수 있는데 이 화면에 종료 버튼이 없을 때만 안내한다', () => {
    expect(abortElsewhere('HALTED', false)).toBe(true)
    expect(abortElsewhere('PENDING', false)).toBe(true)
    expect(abortElsewhere('HALTED', true)).toBe(false)
    expect(abortElsewhere('RUNNING', false)).toBe(false)
  })
})

describe('lastActionOf', () => {
  it('그 작업의 가장 최근 조작 (id 가 큰 것)', () => {
    const actions = { 3: updated(3, 17, 'ACCEPTED'), 5: updated(5, 17, 'REJECTED', 'RESUME'), 4: updated(4, 18, 'NO_ACK') }
    expect(lastActionOf(actions, 17)?.operator_action_id).toBe(5)
    expect(lastActionOf(actions, 18)?.result).toBe('NO_ACK')
    expect(lastActionOf(actions, 19)).toBeUndefined()
  })
})

describe('resumeWaiting', () => {
  it('보낸 재개의 응답이 오기 전까지 기다린다', () => {
    expect(resumeWaiting(sentResume(7), {}, 'HALTED')).toBe(true)
    expect(resumeWaiting(sentResume(7), { 7: updated(7, 17, 'PENDING', 'RESUME') }, 'HALTED')).toBe(true)
  })

  it('응답이 오거나 작업이 움직이면 기다리지 않는다', () => {
    expect(resumeWaiting(sentResume(7), { 7: updated(7, 17, 'ACCEPTED', 'RESUME') }, 'HALTED')).toBe(false)
    expect(resumeWaiting(sentResume(7), { 7: updated(7, 17, 'NO_ACK', 'RESUME') }, 'HALTED')).toBe(false)
    expect(resumeWaiting(sentResume(7), {}, 'RUNNING')).toBe(false)
  })

  it('보낸 것이 없거나 재개가 아니면 기다리지 않는다', () => {
    expect(resumeWaiting(null, {}, 'HALTED')).toBe(false)
    expect(resumeWaiting({ ...sentResume(7), action: 'STOP' }, {}, 'HALTED')).toBe(false)
    // 새 지시를 보내 바로 RUNNING 이 된 재개는 응답(PENDING)이 아니어도 기다릴 것이 없다
    expect(resumeWaiting({ ...sentResume(7), result: 'NOT_SENT' }, {}, 'HALTED')).toBe(false)
  })
})
