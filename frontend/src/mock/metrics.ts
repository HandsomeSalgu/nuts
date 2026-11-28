// 검증 지표(API 4.10~4.12)의 mock. 화면 모양을 보려는 것이라 판정은 백엔드(ERD 6장)를 대략만 따른다:
// 운영자 조작·서버 밖 개입을 보지 않아 부분성공은 나오지 않는다. 실제 판정은 백엔드 값만 믿는다.
import type { CsvFile, MetricsCsvKind, MetricsRange, MetricsStepGroup, MetricsSummary, StepAttempt, StepType, TaskDetail } from '../api/types'
import { isFinished } from '../api/types'
import { kstIso } from '../control/vibration'

const GROUP_OF: Record<StepType, MetricsStepGroup> = {
  NAVIGATE: 'MOVE',
  DOCK: 'MOVE',
  UNDOCK: 'MOVE',
  CHANGE_BIT: 'CHANGE',
  FASTEN: 'WORK',
  CHECK_BOLT: 'CHECK',
}
const GROUP_NAME: Record<MetricsStepGroup, string> = { MOVE: '이동', CHANGE: '교체', WORK: '작업', CHECK: '점검' }
const GROUPS: MetricsStepGroup[] = ['MOVE', 'CHANGE', 'WORK', 'CHECK']

type Verdict = '성공' | '실패' | '판정 대기'

const round3 = (n: number) => Math.round(n * 1000) / 1000
const seconds = (a: StepAttempt) => (a.finished_at ? (Date.parse(a.finished_at) - Date.parse(a.started_at)) / 1000 : null)
/** 로봇이 detail 을 "STUB" 으로 시작해 보고한 시도 (4.11) */
const isStub = (a: StepAttempt) => a.detail?.startsWith('STUB') ?? false

/** 생성 시각이 from 이상 to 미만인 작업을 생성 순서대로 (4.10) */
export function trialsIn(tasks: TaskDetail[], range: MetricsRange) {
  const from = Date.parse(range.from)
  const to = Date.parse(range.to)
  return tasks
    .filter((t) => Date.parse(t.created_at) >= from && Date.parse(t.created_at) < to)
    .sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at) || a.id - b.id)
}

function verdictOf(t: TaskDetail): Verdict {
  if (!isFinished(t.status)) return '판정 대기'
  if (t.status === 'COMPLETED') return t.review ? (t.review.passed ? '성공' : '실패') : '판정 대기'
  return t.status === 'DISMISSED' ? '성공' : '실패'
}

const retriesOf = (t: TaskDetail) => t.steps.reduce((n, s) => n + s.attempts.reduce((m, a) => m + (a.retries ?? 0), 0), 0)

export function mockSummary(tasks: TaskDetail[], range: MetricsRange): MetricsSummary {
  const trials = trialsIn(tasks, range)
  const verdicts = { success: 0, partial: 0, failure: 0, pending: 0 }
  for (const t of trials) {
    const v = verdictOf(t)
    verdicts[v === '성공' ? 'success' : v === '실패' ? 'failure' : 'pending']++
  }

  const groups = GROUPS.map((group) => {
    const attempts = trials.flatMap((t) => t.steps.filter((s) => GROUP_OF[s.step] === group).flatMap((s) => s.attempts))
    const measured = attempts.filter((a) => !isStub(a))
    const ended = measured.filter((a) => a.outcome !== null || a.halted_at !== null)
    const succeeded = measured.filter((a) => a.outcome === 'SUCCEEDED')
    const times = succeeded.map(seconds).filter((s): s is number => s !== null)
    return {
      group,
      name: GROUP_NAME[group],
      attempts: attempts.length,
      stub_attempts: attempts.length - measured.length,
      measured:
        measured.length === 0
          ? null
          : {
              attempts: measured.length,
              ended: ended.length,
              succeeded: succeeded.length,
              success_rate: ended.length ? round3(succeeded.length / ended.length) : null,
              avg_seconds: times.length ? round3(times.reduce((a, b) => a + b, 0) / times.length) : null,
              max_seconds: times.length ? round3(Math.max(...times)) : null,
              retries: measured.reduce((n, a) => n + (a.retries ?? 0), 0),
            },
    }
  })

  return {
    from: kstIso(Date.parse(range.from)),
    to: kstIso(Date.parse(range.to)),
    trials: trials.length,
    verdicts,
    success_rate: trials.length ? round3(verdicts.success / trials.length) : null,
    retries: trials.reduce((n, t) => n + retriesOf(t), 0),
    groups,
  }
}

/** KST `yyyy-MM-dd HH:mm:ss`. 없으면 빈칸 (4.10 CSV 형식) */
const csvTime = (iso: string | null) => (iso ? kstIso(Date.parse(iso)).slice(0, 19).replace('T', ' ') : '')
const csvSeconds = (from: string | null, to: string | null) => (from && to ? ((Date.parse(to) - Date.parse(from)) / 1000).toFixed(3) : '')
const cell = (v: string | number | null) => {
  const s = v === null ? '' : String(v)
  return /[",\r\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s
}
/** 파일 이름의 시각 `20261106-1400` (KST) */
const fileTime = (iso: string) => kstIso(Date.parse(iso)).slice(0, 16).replace(/[-:]/g, '').replace('T', '-')

const TRIAL_HEAD = [
  '작업 ID',
  '설비 ID',
  '시작 시각',
  '끝 시각',
  '소요 시간(초)',
  '최종 상태',
  '결과 확인',
  '판정',
  '판정 이유',
  '운영자 조작 횟수',
  '서버 밖 개입 횟수',
  '서버 밖 개입 내용',
  '로봇 자동 재시도 합',
  '멈춘 이유',
  '이상 신호 데이터 출처',
]
const STEP_HEAD = [
  '작업 ID',
  '지시',
  '단계 번호',
  '단계',
  '묶음',
  '시도',
  '측정',
  '결과',
  '재시도',
  '실패 코드',
  '비트',
  '시작 시각',
  '끝 시각',
  '소요 시간(초)',
  '상세',
  '서버 밖 개입',
]

function trialRows(trials: TaskDetail[]) {
  return trials.map((t) => [
    t.id,
    t.equipment_id,
    csvTime(t.created_at),
    csvTime(t.finished_at),
    csvSeconds(t.created_at, t.finished_at),
    t.status,
    t.review ? (t.review.passed ? '통과' : '불합격') : '',
    verdictOf(t),
    '',
    '',
    0,
    '',
    retriesOf(t),
    t.halt_reason,
    t.anomaly_event_id === null ? '' : 'MOCK',
  ])
}

function stepRows(trials: TaskDetail[]) {
  return trials.flatMap((t) =>
    t.steps.flatMap((s) =>
      s.attempts.map((a) => [
        t.id,
        s.order_type,
        s.seq,
        s.step,
        GROUP_NAME[GROUP_OF[s.step]],
        a.attempt,
        isStub(a) ? 'stub' : '실측',
        a.outcome ?? (a.halted_at ? 'HALTED' : ''),
        a.retries,
        a.failure_code ?? a.halt_reason,
        a.bit_id,
        csvTime(a.started_at),
        csvTime(a.finished_at),
        csvSeconds(a.started_at, a.finished_at),
        a.detail,
        '',
      ]),
    ),
  )
}

/** 회차 표·단계 표 (4.10, 4.11). UTF-8 BOM, CRLF, 첫 줄이 머리글 */
export function mockCsv(kind: MetricsCsvKind, tasks: TaskDetail[], range: MetricsRange): CsvFile {
  const trials = trialsIn(tasks, range)
  const lines = kind === 'trials' ? [TRIAL_HEAD, ...trialRows(trials)] : [STEP_HEAD, ...stepRows(trials)]
  const text = '﻿' + lines.map((row) => row.map(cell).join(',')).join('\r\n') + '\r\n'
  return {
    filename: `${kind}_${fileTime(range.from)}_${fileTime(range.to)}.csv`,
    blob: new Blob([text], { type: 'text/csv;charset=utf-8' }),
  }
}
