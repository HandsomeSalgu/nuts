// 검증 화면(API 4.10~4.12)의 계산. 측정 기간 입력과 요약 숫자 표시를 화면과 떼어 테스트한다.
import type { Iso, MetricsRange, MetricsSummary } from '../api/types'
import type { Tone } from '../components'
import { kstIso } from './vibration'

/** NFR-01: 동일 시나리오 10회 중 8회 이상 성공 */
export const GOAL_RATE = 0.8
export const GOAL_TRIALS = 10

/** 입력 칸 값. 분까지 쓴 KST 시각 (`2026-11-16T14:00`) */
export interface RangeInput {
  from: string
  to: string
}

const INPUT = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/
const MINUTE_MS = 60_000

/** ms 를 입력 칸 값으로 (KST) */
export const toInput = (ms: number) => kstIso(ms).slice(0, 16)

/** 입력 칸 값을 오프셋이 붙은 ISO-8601 로. 형식이 틀리면 null */
export function fromInput(value: string): Iso | null {
  if (!INPUT.test(value)) return null
  const iso = `${value}:00+09:00`
  return Number.isNaN(Date.parse(iso)) ? null : iso
}

/**
 * 처음 보여 줄 기간: 오늘(KST) 0시부터 지금까지.
 * 끝은 다음 분으로 올린다. 서버가 끝 시각 미만만 고르므로(4.10) 방금 만든 작업이 빠지지 않게 한다
 */
export function defaultRange(now: number): RangeInput {
  return {
    from: `${kstIso(now).slice(0, 10)}T00:00`,
    to: toInput((Math.floor(now / MINUTE_MS) + 1) * MINUTE_MS),
  }
}

/** 입력을 서버에 보낼 기간으로 바꾼다. 서버가 400 으로 막는 것(4.10)을 화면에서 먼저 알려 준다 */
export function parseRange(input: RangeInput): { range: MetricsRange } | { error: string } {
  const from = fromInput(input.from)
  const to = fromInput(input.to)
  if (!from || !to) return { error: '시작과 끝 시각을 모두 넣어 주세요' }
  if (Date.parse(from) >= Date.parse(to)) return { error: '시작 시각이 끝 시각보다 앞이어야 합니다' }
  return { range: { from, to } }
}

/** 비율(0~1)을 퍼센트로. 값이 없으면 '-' */
export const fmtRate = (rate: number | null | undefined) => (rate == null ? '-' : `${(rate * 100).toFixed(1)}%`)

/** 초. 값이 없으면 '-' */
export const fmtSeconds = (seconds: number | null | undefined) => (seconds == null ? '-' : `${seconds.toFixed(1)}초`)

/** 목표(성공률 80% 이상)를 채웠는지. 판정 대기가 남아 아직 어느 쪽도 될 수 있으면 pending */
export type GoalState = 'empty' | 'met' | 'missed' | 'pending'

export function goalState(s: Pick<MetricsSummary, 'trials' | 'verdicts'>): GoalState {
  if (s.trials === 0) return 'empty'
  // 판정 대기가 성공으로 바뀌어도 성공 수는 줄지 않는다. 이미 넘었으면 달성, 다 성공해도 못 넘으면 미달
  if (s.verdicts.success / s.trials >= GOAL_RATE) return 'met'
  if ((s.verdicts.success + s.verdicts.pending) / s.trials < GOAL_RATE) return 'missed'
  return 'pending'
}

export const GOAL_LABEL: Record<Exclude<GoalState, 'empty'>, string> = {
  met: '목표 달성',
  missed: '목표 미달',
  pending: '확정 전',
}

export const GOAL_TONE: Record<Exclude<GoalState, 'empty'>, Tone> = {
  met: 'ok',
  missed: 'danger',
  pending: 'warn',
}
