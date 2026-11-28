// API 응답 모양 그대로의 mock 데이터 (Docs/spec/api.md 4장·6장·8장 예시).
// 지시·단계 구성은 통신 규격 5.1, 볼트·비트는 백엔드 application.yml 체결 볼트 표를 따른다.
// 실데이터로 바꿀 때 화면 쪽 코드를 고치지 않도록 화면은 이 모양만 보게 한다.
import type {
  AnomalyEvent,
  EquipmentSummary,
  FailureCode,
  InspectionVerdict,
  Iso,
  OperatorEntry,
  OrderType,
  RobotStatus,
  StatusEntry,
  StepType,
  TaskBolt,
  TaskDetail,
  TaskHistory,
  TaskOrder,
  TaskStatus,
  TaskStep,
  TaskSummary,
} from '../api/types'

export const ROBOT_ID = 'mm-01'
export const EQUIPMENT_ID = 'eq-lin-01'

/** 체결 볼트 표. 적은 순서가 점검·정비 순서다 */
export const BOLT_TABLE: { bolt_id: string; bit_id: string }[] = [
  { bolt_id: 'eq-lin-01-b01', bit_id: 'HEX3' },
  { bolt_id: 'eq-lin-01-b02', bit_id: 'SKT7' },
  { bolt_id: 'eq-lin-01-b03', bit_id: 'PH2' },
]

const KST_MS = 9 * 60 * 60 * 1000
/** 단계 하나에 걸리는 시간 (mock) */
const STEP_MS = 20_000

/** epoch ms → ISO-8601 + KST (API 2.2) */
export const kstIso = (ms: number): Iso => new Date(ms + KST_MS).toISOString().replace('Z', '+09:00')

/** 지시 하나에 들어가는 단계와 params (통신 규격 5.1, 5.2). params 는 camelCase */
export function orderSteps(type: OrderType, bitId?: string): { step: StepType; params: Record<string, unknown> }[] {
  const boltIds = BOLT_TABLE.filter((b) => !bitId || b.bit_id === bitId).map((b) => b.bolt_id)
  const dock = `${EQUIPMENT_ID}.dock`
  switch (type) {
    case 'INSPECTION':
      return [
        { step: 'NAVIGATE', params: { target: dock } },
        { step: 'DOCK', params: { equipmentId: EQUIPMENT_ID } },
        { step: 'CHECK_BOLT', params: { boltIds, method: 'TORQUE_MARK' } },
      ]
    case 'MAINTENANCE':
      return [
        { step: 'CHANGE_BIT', params: { bitId } },
        { step: 'NAVIGATE', params: { target: dock } },
        { step: 'DOCK', params: { equipmentId: EQUIPMENT_ID } },
        { step: 'FASTEN', params: { boltIds, bitId } },
        { step: 'CHECK_BOLT', params: { boltIds, method: 'TORQUE_MARK' } },
      ]
    case 'RETURN':
      return [
        { step: 'UNDOCK', params: {} },
        { step: 'NAVIGATE', params: { target: 'home' } },
      ]
  }
}

export interface TaskPlan {
  id: number
  status: TaskStatus
  /** 작업을 만든 시각 (지금부터 몇 분 전) */
  minutesAgo: number
  verdict: InspectionVerdict | null
  /** 화면에서 직접 만든 작업 (API 4.1). 원인 이상 이벤트가 없다 */
  manual?: boolean
  /** 보낸 지시. 판정 전이면 점검 지시만 있다 */
  orders: { type: OrderType; bitId?: string }[]
  /** 성공한 단계 수 (seq 순) */
  succeeded: number
  /** succeeded 다음 단계가 이 코드로 실패했다 */
  failed?: FailureCode
  haltReason?: FailureCode
  review?: TaskDetail['review']
  inspectionNote?: string | null
  /** 단계 하나에 걸린 시간. 기본 STEP_MS */
  stepMs?: number
}

/** 계획 하나로 작업 상세(4.2)를 만든다. 단계는 stepMs 간격으로 이어서 진행한 것으로 둔다 */
export function buildTask(plan: TaskPlan, now = Date.now()): TaskDetail {
  const created = now - plan.minutesAgo * 60_000
  const started = created + 1_200
  const stepMs = plan.stepMs ?? STEP_MS
  const at = (i: number) => started + i * stepMs

  const steps: TaskStep[] = []
  const orders: TaskOrder[] = []
  plan.orders.forEach((o, n) => {
    const orderId = `ord-${plan.id}-${n + 1}`
    const first = steps.length + 1
    for (const s of orderSteps(o.type, o.bitId)) {
      const i = steps.length
      const done = i < plan.succeeded
      const current = i === plan.succeeded
      const failed = current && !!plan.failed
      const running = current && !plan.failed && plan.status === 'RUNNING'
      steps.push({
        seq: i + 1,
        step: s.step,
        order_type: o.type,
        params: s.params,
        status: done ? 'SUCCEEDED' : failed ? 'FAILED' : running ? 'RUNNING' : 'PENDING',
        attempt: done || failed || running ? 1 : 0,
        attempts:
          done || failed || running
            ? [
                {
                  attempt: 1,
                  order_id: orderId,
                  outcome: done ? 'SUCCEEDED' : failed ? 'FAILED' : null,
                  retries: done ? 0 : failed ? 3 : null,
                  failure_code: failed ? plan.failed! : null,
                  detail: failed ? '재시도 3번 뒤에도 실패' : null,
                  bit_id: s.step === 'CHANGE_BIT' && done ? o.bitId ?? null : null,
                  halt_reason: null,
                  started_at: kstIso(at(i)),
                  finished_at: done || failed ? kstIso(at(i + 1) - 500) : null,
                  received_at: done || failed ? kstIso(at(i + 1) - 400) : null,
                  halted_at: null,
                },
              ]
            : [],
      })
    }
    const last = steps.length
    const mine = steps.slice(first - 1, last)
    orders.push({
      order_id: orderId,
      order_type: o.type,
      first_step_seq: first,
      last_step_seq: last,
      status: mine.every((s) => s.status === 'SUCCEEDED')
        ? 'COMPLETED'
        : mine.some((s) => s.status === 'FAILED')
          ? 'FAILED'
          : 'ACCEPTED',
      reject_reason: null,
      failure_code: mine.some((s) => s.status === 'FAILED') ? plan.failed! : null,
      sent_at: kstIso(at(first - 1) - 300),
      accepted_at: kstIso(at(first - 1) - 200),
      finished_at: mine.every((s) => s.status !== 'PENDING' && s.status !== 'RUNNING')
        ? kstIso(at(last) - 300)
        : null,
    })
  })

  const finished = ['COMPLETED', 'ABORTED', 'DISMISSED', 'ESCALATED'].includes(plan.status)
  return {
    id: plan.id,
    robot_id: ROBOT_ID,
    equipment_id: EQUIPMENT_ID,
    anomaly_event_id: plan.manual ? null : plan.id - 10,
    status: plan.status,
    inspection_verdict: plan.verdict,
    halt_reason: plan.haltReason ?? null,
    created_at: kstIso(created),
    started_at: plan.status === 'PENDING' ? null : kstIso(started),
    finished_at: finished ? kstIso(at(steps.length) + 1_000) : null,
    review: plan.review ?? null,
    inspection:
      plan.status === 'ESCALATED'
        ? plan.inspectionNote === undefined
          ? { open: true, resolved_by: null, resolved_at: null, note: null }
          : { open: false, resolved_by: null, resolved_at: kstIso(now - 60_000), note: plan.inspectionNote }
        : null,
    bolts: buildBolts(plan, steps, at),
    orders,
    steps,
  }
}

/** 점검 지시의 CHECK_BOLT 가 끝났으면 현장 확인 값을, 정비 단계가 끝났으면 체결·재확인 값을 채운다 */
function buildBolts(plan: TaskPlan, steps: TaskStep[], at: (i: number) => number): TaskBolt[] {
  const doneAt = (pred: (s: TaskStep) => boolean) => {
    const s = steps.find((x) => pred(x) && x.status === 'SUCCEEDED')
    return s ? kstIso(at(s.seq) - 500) : null
  }
  const inspectedAt = doneAt((s) => s.order_type === 'INSPECTION' && s.step === 'CHECK_BOLT')

  return BOLT_TABLE.map(({ bolt_id, bit_id }, i) => {
    const loose = plan.verdict === 'LOOSE' && i === 0
    const unknown = plan.verdict === 'UNDETERMINED' && i === 0
    const inMaintenance = (s: TaskStep) =>
      s.order_type === 'MAINTENANCE' && ((s.params.boltIds as string[] | undefined) ?? []).includes(bolt_id)
    const fastenedAt = loose ? doneAt((s) => inMaintenance(s) && s.step === 'FASTEN') : null
    const recheckedAt = loose ? doneAt((s) => inMaintenance(s) && s.step === 'CHECK_BOLT') : null
    return {
      bolt_id,
      registered: true,
      bit_id,
      torque_mark: inspectedAt ? (loose ? 'MISALIGNED' : unknown ? 'NOT_VISIBLE' : 'ALIGNED') : null,
      robot_verdict: inspectedAt ? (loose ? 'LOOSE_SUSPECTED' : unknown ? 'UNKNOWN' : 'OK') : null,
      evidence_url: inspectedAt ? `/evidence/ord-${plan.id}-1/${bolt_id}-wrist.jpg` : null,
      inspected_at: inspectedAt,
      fasten_result: fastenedAt ? 'OK' : null,
      revolutions: fastenedAt ? 2.5 : null,
      stop_reason: fastenedAt ? 'TORQUE_LIMIT' : null,
      fastened_at: fastenedAt,
      recheck_verdict: recheckedAt ? 'OK' : null,
    }
  })
}

/** 작업 상세 → 목록 항목 (4.3). current_step 은 아직 성공하지 않은 첫 단계 */
export function toSummary(t: TaskDetail): TaskSummary {
  return {
    id: t.id,
    robot_id: t.robot_id,
    equipment_id: t.equipment_id,
    anomaly_event_id: t.anomaly_event_id,
    status: t.status,
    current_step: t.steps.find((s) => s.status !== 'SUCCEEDED')?.step ?? null,
    inspection_verdict: t.inspection_verdict,
    halt_reason: t.halt_reason,
    created_at: t.created_at,
    started_at: t.started_at,
    finished_at: t.finished_at,
    review: t.review,
    inspection: t.inspection,
  }
}

/** 작업 상세 → 타임라인 (4.4). 운영자가 종료한 작업에는 종료 조작을 상태 변경보다 먼저 둔다 (같은 시각이면 조작이 먼저) */
export function historyOf(t: TaskDetail): TaskHistory {
  const entries: (StatusEntry | OperatorEntry)[] = [
    { at: t.created_at, kind: 'STATUS', from_status: null, to_status: 'PENDING', reason: null },
  ]
  let last: TaskStatus = 'PENDING'
  const push = (at: Iso, to_status: TaskStatus, reason: FailureCode | null = null) => {
    entries.push({ at, kind: 'STATUS', from_status: last, to_status, reason })
    last = to_status
  }

  if (t.started_at) push(t.started_at, 'RUNNING')
  const failedAt = t.steps.find((s) => s.status === 'FAILED')?.attempts[0]?.finished_at
  if (t.halt_reason && failedAt) push(failedAt, 'HALTED', t.halt_reason)
  if (t.finished_at && t.status === 'ABORTED') {
    // 지시가 이미 실패로 끝나 로봇에 보낼 cancel 이 없다 (4.7)
    entries.push({ at: t.finished_at, kind: 'OPERATOR', action: 'ABORT', source: 'OPERATOR', result: 'NOT_SENT', user: null })
  }
  if (t.finished_at) push(t.finished_at, t.status)
  return { task_id: t.id, entries }
}

/** 작업을 만든 이상 이벤트 (7.2). 게이트웨이가 감지하고 서버가 받자마자 작업을 만든 것으로 둔다 */
export function anomalyFor(t: TaskDetail): AnomalyEvent | null {
  if (t.anomaly_event_id === null) return null
  const created = Date.parse(t.created_at)
  const score = 12 + ((t.id * 7) % 15) + 0.3108
  return {
    id: t.anomaly_event_id,
    external_id: `mock-anomaly-${t.anomaly_event_id}`,
    equipment_id: t.equipment_id,
    detected_at: kstIso(created - 1_500),
    level: 'CRITICAL',
    source: 'MOCK',
    detail: anomalyDetail(score, 3),
    received_at: kstIso(created - 300),
    disposition: 'TASK_CREATED',
    // 점검 요청으로 넘긴 작업은 이상이 남아 있는 것으로 둔다
    cleared_at: t.finished_at && t.status !== 'ESCALATED' ? kstIso(Date.parse(t.finished_at) + 60_000) : null,
    task_id: t.id,
  }
}

function anomalyDetail(score: number, consecutive: number): AnomalyEvent['detail'] {
  return {
    anomaly_score: +score.toFixed(4),
    threshold: 3.0,
    consecutive,
    dominant_sensor: 'S_A',
    change_ratio_ab: 10.2404,
    baseline_id: 'bl-eq-lin-01-2.0rps-p-001',
    operating: { shaft_rps: 2.0, direction: '+' },
  }
}

/** 작업을 만들지 않은 이상 이벤트. 처리 결과(disposition)를 화면에서 하나씩 볼 수 있게 둔다 */
export function anomaliesWithoutTask(now = Date.now()): AnomalyEvent[] {
  const event = (id: number, minutesAgo: number, level: AnomalyEvent['level'], disposition: AnomalyEvent['disposition']) => ({
    id,
    external_id: `mock-anomaly-${id}`,
    equipment_id: EQUIPMENT_ID,
    detected_at: kstIso(now - minutesAgo * 60_000),
    level,
    source: 'MOCK' as const,
    detail: anomalyDetail(level === 'CRITICAL' ? 9.12 : 4.05, level === 'CRITICAL' ? 3 : 1),
    received_at: kstIso(now - minutesAgo * 60_000 + 120),
    disposition,
    cleared_at: null,
    task_id: null,
  })
  return [
    // 작업 17 이 진행 중이라 만들지 않음
    event(901, 1, 'CRITICAL', 'EQUIPMENT_BUSY'),
    // 주의 단계는 작업을 만들지 않는다 (A-5)
    event(902, 30, 'WARNING', 'NO_TASK'),
    // 작업 15 를 점검 요청으로 넘긴 뒤 같은 이상 구간에서 다시 옴
    event(903, 70, 'CRITICAL', 'SUPPRESSED'),
  ]
}

/**
 * 시연에서 볼 만한 경우를 하나씩 둔다. 설비·로봇이 하나라 끝나지 않은 작업은 하나만 있을 수 있다 (EQUIPMENT_BUSY).
 * 점검 3 + 정비 5 + 복귀 2 = 10단계
 */
export function initialPlans(now = Date.now()): TaskPlan[] {
  return [
    // 정비 지시 중 비트 교체 (API 4.2 예시와 같은 흐름)
    {
      id: 17,
      status: 'RUNNING',
      minutesAgo: 2,
      verdict: 'LOOSE',
      orders: [{ type: 'INSPECTION' }, { type: 'MAINTENANCE', bitId: 'HEX3' }],
      succeeded: 3,
    },
    // 정비 마감, 결과 확인 전 (FR-19)
    {
      id: 16,
      status: 'COMPLETED',
      minutesAgo: 40,
      verdict: 'LOOSE',
      orders: [{ type: 'INSPECTION' }, { type: 'MAINTENANCE', bitId: 'HEX3' }, { type: 'RETURN' }],
      succeeded: 10,
    },
    // 판정 불가 → 점검 요청, 처리 전 (FR-04)
    {
      id: 15,
      status: 'ESCALATED',
      minutesAgo: 75,
      verdict: 'UNDETERMINED',
      orders: [{ type: 'INSPECTION' }, { type: 'RETURN' }],
      succeeded: 5,
    },
    // 오경보 (FR-03)
    {
      id: 14,
      status: 'DISMISSED',
      minutesAgo: 120,
      verdict: 'NO_ISSUE',
      orders: [{ type: 'INSPECTION' }, { type: 'RETURN' }],
      succeeded: 5,
    },
    // 비트 교체 실패로 멈춘 뒤 운영자가 종료 (FR-08)
    {
      id: 13,
      status: 'ABORTED',
      minutesAgo: 180,
      verdict: 'LOOSE',
      orders: [{ type: 'INSPECTION' }, { type: 'MAINTENANCE', bitId: 'HEX3' }],
      succeeded: 3,
      failed: 'BIT_CHANGE_FAILED',
      haltReason: 'BIT_CHANGE_FAILED',
    },
    // 정비 마감, 결과 확인함
    {
      id: 12,
      status: 'COMPLETED',
      minutesAgo: 1440,
      verdict: 'LOOSE',
      orders: [{ type: 'INSPECTION' }, { type: 'MAINTENANCE', bitId: 'HEX3' }, { type: 'RETURN' }],
      succeeded: 10,
      review: {
        passed: true,
        note: '마킹 일치, 진동 기준선 복귀',
        reviewed_by: null,
        reviewed_at: kstIso(now - 1380 * 60_000),
      },
    },
  ]
}

export const initialTasks = (now = Date.now()) => initialPlans(now).map((p) => buildTask(p, now))

/** 로봇 현재 상태 (8.1). 진행 중인 작업의 단계를 그대로 비춘다 */
export function robotFor(task: TaskDetail | undefined, now = Date.now()): RobotStatus {
  const step = task?.steps.find((s) => s.status === 'RUNNING' || s.status === 'FAILED')
  const order = step && task?.orders.find((o) => o.first_step_seq <= step.seq && step.seq <= o.last_step_seq)
  return {
    robot_id: ROBOT_ID,
    connected: true,
    last_seen_at: kstIso(now),
    mode: !task || !step ? 'IDLE' : task.status === 'HALTED' ? 'FAULT' : 'AUTO',
    task_id: task?.id ?? null,
    order_id: order?.order_id ?? null,
    order_state: order ? (order.status === 'FAILED' ? 'FAILED' : 'RUNNING') : null,
    step_seq: step?.seq ?? null,
    step: step?.step ?? null,
    pose: { x: 1.25, y: -0.4, theta: 1.571 },
    bit_id: 'HEX3',
    battery: [{ pack: 'base', percent: 76 }],
    errors: [],
  }
}

/** 설비 목록 (6.1). vibration 은 mock 진동 요약(mock/vibration.ts)의 최신값이다 */
export function equipmentFor(tasks: TaskDetail[], vibration: EquipmentSummary['vibration']): EquipmentSummary[] {
  const open = tasks.find((t) => t.status === 'PENDING' || t.status === 'RUNNING' || t.status === 'HALTED')
  return [
    {
      id: EQUIPMENT_ID,
      name: '리드 스크류 이송축',
      location: 'A 구역',
      active: true,
      vibration,
      open_task: open ? { id: open.id, status: open.status } : null,
    },
  ]
}
