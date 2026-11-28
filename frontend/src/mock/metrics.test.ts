import { describe, expect, it } from 'vitest'
import type { StepAttempt, TaskDetail, TaskStep } from '../api/types'
import { mockCsv, mockSummary, trialsIn } from './metrics'

const RANGE = { from: '2026-11-16T14:00:00+09:00', to: '2026-11-16T18:00:00+09:00' }

const attempt = (over: Partial<StepAttempt> = {}): StepAttempt => ({
  attempt: 1,
  order_id: 'o-1',
  outcome: 'SUCCEEDED',
  retries: 0,
  failure_code: null,
  detail: null,
  bit_id: null,
  halt_reason: null,
  started_at: '2026-11-16T14:01:00+09:00',
  finished_at: '2026-11-16T14:01:20+09:00',
  received_at: '2026-11-16T14:01:20+09:00',
  halted_at: null,
  ...over,
})

const step = (seq: number, type: TaskStep['step'], attempts: StepAttempt[]): TaskStep => ({
  seq,
  step: type,
  order_type: 'MAINTENANCE',
  params: {},
  status: 'SUCCEEDED',
  attempt: attempts.length,
  attempts,
})

const task = (id: number, over: Partial<TaskDetail> = {}): TaskDetail => ({
  id,
  robot_id: 'mm-01',
  equipment_id: 'eq-01',
  anomaly_event_id: id,
  status: 'COMPLETED',
  inspection_verdict: 'LOOSE',
  halt_reason: null,
  created_at: '2026-11-16T14:00:00+09:00',
  started_at: '2026-11-16T14:00:05+09:00',
  finished_at: '2026-11-16T14:05:00+09:00',
  review: { passed: true, note: null, reviewed_by: null, reviewed_at: '2026-11-16T14:06:00+09:00' },
  inspection: null,
  bolts: [],
  orders: [],
  steps: [],
  ...over,
})

describe('trialsIn', () => {
  it('생성 시각이 시작 이상 끝 미만인 작업만 고른다', () => {
    const tasks = [
      task(1, { created_at: '2026-11-16T13:59:59+09:00' }),
      task(2, { created_at: '2026-11-16T14:00:00+09:00' }),
      task(3, { created_at: '2026-11-16T18:00:00+09:00' }),
    ]
    expect(trialsIn(tasks, RANGE).map((t) => t.id)).toEqual([2])
  })
})

describe('mockSummary', () => {
  it('회차가 없으면 성공률이 null 이고 묶음은 늘 4개다', () => {
    const s = mockSummary([], RANGE)
    expect(s.trials).toBe(0)
    expect(s.success_rate).toBeNull()
    expect(s.groups.map((g) => g.group)).toEqual(['MOVE', 'CHANGE', 'WORK', 'CHECK'])
    expect(s.groups.every((g) => g.measured === null)).toBe(true)
  })

  it('판정별로 세고 성공률은 성공 / 회차다', () => {
    const s = mockSummary(
      [task(1), task(2, { review: null }), task(3, { status: 'ABORTED', review: null }), task(4, { status: 'RUNNING', finished_at: null, review: null })],
      RANGE,
    )
    expect(s.verdicts).toEqual({ success: 1, partial: 0, failure: 1, pending: 2 })
    expect(s.success_rate).toBe(0.25)
  })

  it('stub 시도는 실측에서 빼고, 실측만 성공률과 시간을 낸다', () => {
    const s = mockSummary(
      [
        task(1, {
          steps: [
            step(1, 'NAVIGATE', [attempt({ detail: 'STUB nav' })]),
            step(2, 'FASTEN', [attempt({ outcome: 'FAILED', retries: 2 }), attempt({ attempt: 2, finished_at: '2026-11-16T14:01:30+09:00' })]),
          ],
        }),
      ],
      RANGE,
    )
    const move = s.groups.find((g) => g.group === 'MOVE')!
    const work = s.groups.find((g) => g.group === 'WORK')!
    expect(move).toMatchObject({ attempts: 1, stub_attempts: 1, measured: null })
    expect(work.measured).toEqual({ attempts: 2, ended: 2, succeeded: 1, success_rate: 0.5, avg_seconds: 30, max_seconds: 30, retries: 2 })
    expect(s.retries).toBe(2)
  })
})

describe('mockCsv', () => {
  it('파일 이름에 기간(KST)을 넣는다', () => {
    expect(mockCsv('trials', [], RANGE).filename).toBe('trials_20261116-1400_20261116-1800.csv')
  })

  it('BOM 으로 시작하고 첫 줄이 머리글, 줄 끝은 CRLF 다', async () => {
    const blob = mockCsv('trials', [task(1)], RANGE).blob
    // text() 는 BOM 을 떼고 읽으므로 BOM 은 바이트로 본다
    expect([...new Uint8Array(await blob.arrayBuffer()).slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf])
    const lines = (await blob.text()).split('\r\n')
    expect(lines[0]).toContain('작업 ID,설비 ID,시작 시각')
    expect(lines[1]).toContain('1,eq-01,2026-11-16 14:00:00,2026-11-16 14:05:00,300.000,COMPLETED,통과,성공')
  })

  it('단계 표는 시도마다 한 줄이고, 쉼표가 있는 칸은 따옴표로 감싼다', async () => {
    const text = await mockCsv('steps', [task(1, { steps: [step(1, 'FASTEN', [attempt({ detail: 'a, b' })])] })], RANGE).blob.text()
    expect(text.split('\r\n')[1]).toContain('"a, b"')
  })
})
