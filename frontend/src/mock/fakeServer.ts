// 백엔드 없이 화면을 만들기 위한 가짜 서버. api/http.ts 와 같은 DataSource 모양으로 같은 JSON 을 낸다.
// 진행 중인 작업은 TICK_MS 마다 한 단계씩 나아가고, 끝나면 다음 작업을 만든다.
// 작업 상태를 바꾸는 것은 서버뿐이라는 명세(task-state.md)대로, 화면은 task.updated 로만 바뀐 것을 안다.
import { ApiError } from '../api/http'
import type { ControlHandlers, DataSource } from '../api/source'
import type {
  AnomalyEvent,
  AnomalyQuery,
  ControlMessage,
  FailureCode,
  Intervention,
  InspectionVerdict,
  Operator,
  OperatorAction,
  OperatorActionResponse,
  OperatorActionResult,
  RobotEvent,
  RobotEventQuery,
  RobotEventType,
  StepType,
  TaskDetail,
  TaskQuery,
  TaskStatus,
} from '../api/types'
import { OPEN_TASK_STATUSES } from '../api/types'
import {
  EQUIPMENT_ID,
  ROBOT_ID,
  anomaliesWithoutTask,
  anomalyFor,
  buildTask,
  equipmentFor,
  historyOf,
  initialPlans,
  kstIso,
  orderSteps,
  robotFor,
  toSummary,
  type TaskPlan,
} from './fixtures'
import { mockCsv, mockSummary } from './metrics'
import { advanceVibration, latestVibration, vibrationExtension, vibrationHistory } from './vibration'
import { directVideoUrl } from '../api/video'

const TICK_MS = 3_000
const ROBOT_STATUS_MS = 1_000
const TELEMETRY_MS = 200
const LATENCY_MS = 150
/** 작업이 끝나고 다음 작업을 만들 때까지 쉬는 틱 수 */
const IDLE_TICKS = 2

/** 단계가 실패했을 때 로봇이 보내는 실패 코드 (통신 규격 5.8) */
const STEP_FAILURE: Record<StepType, FailureCode> = {
  NAVIGATE: 'NAV_FAILED',
  DOCK: 'DOCK_FAILED',
  UNDOCK: 'UNDOCK_FAILED',
  CHANGE_BIT: 'BIT_CHANGE_FAILED',
  CHECK_BOLT: 'INSPECT_FAILED',
  FASTEN: 'FASTEN_FAILED',
}

/** 판정이 끝나야 정해지는 종료 상태 (task-state.md) */
const FINAL_STATUS: Record<InspectionVerdict, TaskStatus> = {
  LOOSE: 'COMPLETED',
  NO_ISSUE: 'DISMISSED',
  UNDETERMINED: 'ESCALATED',
}
/** 새로 만드는 작업의 판정을 돌아가며 정한다 */
const VERDICT_CYCLE: InspectionVerdict[] = ['LOOSE', 'NO_ISSUE', 'UNDETERMINED']

/** 시각 기준(base)과 함께 둔 작업 계획. 상세는 그때그때 계획에서 만든다 */
interface Entry {
  plan: TaskPlan
  base: number
}

const start = Date.now()
const entries: Entry[] = initialPlans(start).map((plan) => ({ plan, base: start }))
const extraAnomalies = anomaliesWithoutTask(start)
let nextVerdict = 0
let idle = 0
let controlUp = true
let robotUp = true
/** 로봇 메시지를 마지막으로 받은 시각. 끊긴 동안은 멈춘다 (API 8.1 last_seen_at) */
let lastSeen = Date.now()
const listeners = new Set<ControlHandlers>()
let timers: ReturnType<typeof setInterval>[] = []
/** 처음에는 로그인한 상태로 연다. 로그아웃하면 로그인 화면을 백엔드 없이 볼 수 있다 */
let operator: Operator | null = { id: 1, gitlab_username: 'mock-operator', display_name: 'mock 운영자', role: 'ADMIN' }

const detail = (e: Entry) => buildTask(e.plan, e.base)
const live = () => entries.find((e) => OPEN_TASK_STATUSES.includes(e.plan.status))
const find = (id: number) => {
  const e = entries.find((x) => x.plan.id === id)
  if (!e) throw problem(404, 'TASK_NOT_FOUND', `작업 ${id} 이 없다`)
  return e
}
const totalSteps = (p: TaskPlan) => p.orders.reduce((n, o) => n + orderSteps(o.type, o.bitId).length, 0)

function problem(status: number, code: string, detail: string) {
  const title = status === 400 ? 'Bad Request' : status === 401 ? 'Unauthorized' : status === 404 ? 'Not Found' : 'Conflict'
  return new ApiError({ title, status, detail, instance: '', code })
}

const reply = <T>(f: () => T) =>
  new Promise<T>((resolve, reject) =>
    setTimeout(() => {
      try {
        resolve(f())
      } catch (err) {
        reject(err)
      }
    }, LATENCY_MS),
  )

function emit(m: ControlMessage) {
  if (!controlUp) return
  listeners.forEach((l) => l.onMessage(m))
}
const ts = () => kstIso(Date.now())

/** 연결·정지 기록 (8.3). 처음 접속한 것과, 개발 메뉴로 끊고 이은 것이 쌓인다. 최신이 앞이다 */
const robotEvents: RobotEvent[] = []
function logRobotEvent(type: RobotEventType, detail: string) {
  const at = ts()
  robotEvents.unshift({ id: robotEvents.length + 1, type, task_id: live()?.plan.id ?? null, occurred_at: at, received_at: at, detail })
}
logRobotEvent('CONNECTED', 'ONLINE')

function robotEventPage(q: RobotEventQuery) {
  const all = robotEvents
    .filter((e) => !q.from || Date.parse(e.occurred_at) >= Date.parse(q.from))
    .filter((e) => !q.to || Date.parse(e.occurred_at) < Date.parse(q.to))
  const page = q.page ?? 0
  const size = q.size ?? 20
  return { items: all.slice(page * size, (page + 1) * size), page, size, total: all.length }
}

/**
 * 서버 밖 개입 기록 (4.9). 끝난 작업 중 ID 가 짝수인 것에만 두 건이 있는 것으로 한다.
 * 화면이 기록이 있을 때와 없을 때를 다 볼 수 있게 한다
 */
function interventionsOf(t: TaskDetail): Intervention[] {
  if (OPEN_TASK_STATUSES.includes(t.status) || t.id % 2 !== 0) return []
  const at = t.finished_at ?? t.created_at
  const last = t.steps[t.steps.length - 1]
  return [
    { id: t.id * 10 + 1, task_id: t.id, phase: 'BEFORE', step_seq: null, type: 'ROBOT_MOVED', note: '대기 위치가 어긋나 다시 놓음', recorded_at: at, recorded_by: 'mock-operator' },
    { id: t.id * 10 + 2, task_id: t.id, phase: 'STEP', step_seq: last?.seq ?? 1, type: 'TOOL_FITTED', note: null, recorded_at: at, recorded_by: null },
  ]
}

function robotStatus() {
  const e = live()
  if (robotUp) lastSeen = Date.now()
  return { ...robotFor(e && detail(e), lastSeen), connected: robotUp }
}

function emitTask(e: Entry) {
  emit({ v: 1, type: 'task.updated', ts: ts(), payload: toSummary(detail(e)) })
  emitRobot()
}

/** 로봇이 끊기면 state 가 오지 않으므로 robot.status 도 보내지 않는다 */
function emitRobot() {
  if (robotUp) emit({ v: 1, type: 'robot.status', ts: ts(), payload: robotStatus() })
}

// ---- 운영자 중단·재개·종료 (API 4.5~4.7, -98) ----

/** 로봇이 즉시 명령에 답하는 데 걸리는 시간. 끊겨 있으면 서버가 5초 뒤 NO_ACK 로 정리한다 (통신 규격 6.1) */
const ACK_MS = 800
const NO_ACK_MS = 5_000
let nextOperatorActionId = 1
/** 응답을 기다리는 재개 요청이 있는 작업 (4.6 RESUME_PENDING) */
const resumePending = new Set<number>()

function operatorAction(e: Entry, action: OperatorAction): OperatorActionResponse {
  return {
    operator_action_id: nextOperatorActionId++,
    task_id: e.plan.id,
    action,
    result: 'PENDING',
    requested_at: ts(),
    task_status: e.plan.status,
  }
}

/** 로봇 응답(또는 응답 없음)을 operator_action.updated 로 알린다 (10.2) */
function settle(a: OperatorActionResponse, result: OperatorActionResult, after: number, then?: () => void) {
  setTimeout(() => {
    then?.()
    emit({
      v: 1,
      type: 'operator_action.updated',
      ts: ts(),
      payload: {
        operator_action_id: a.operator_action_id,
        task_id: a.task_id,
        action: a.action,
        source: 'OPERATOR',
        result,
        reject_reason: null,
      },
    })
  }, after)
}

/** 진행 중인 작업을 한 단계 진행한다. 지시가 끝나면 판정·다음 지시·종료를 서버처럼 정한다 */
function tick() {
  const e = live()
  if (!e) {
    if (++idle > IDLE_TICKS) createTask()
    return
  }
  const p = e.plan
  if (p.status !== 'RUNNING' && p.status !== 'PENDING') return
  // 로봇이 끊기면 진행하지 않는다. 끊김으로 작업을 멈출지는 R-2 결정 전이다
  if (!robotUp) return
  if (p.status === 'PENDING') {
    p.status = 'RUNNING'
  } else {
    p.succeeded++
    if (p.succeeded === totalSteps(p)) {
      const last = p.orders[p.orders.length - 1].type
      if (last === 'INSPECTION') {
        p.verdict = VERDICT_CYCLE[nextVerdict++ % VERDICT_CYCLE.length]
        p.orders.push(p.verdict === 'LOOSE' ? { type: 'MAINTENANCE', bitId: 'HEX3' } : { type: 'RETURN' })
      } else if (last === 'MAINTENANCE') {
        p.orders.push({ type: 'RETURN' })
      } else {
        p.status = FINAL_STATUS[p.verdict!]
        idle = 0
      }
    }
  }
  emitTask(e)
}

/** manual: 화면에서 직접 만든 작업 (4.1). 원인 이상 이벤트가 없다 */
function createTask(manual = false) {
  const now = Date.now()
  const id = Math.max(...entries.map((x) => x.plan.id)) + 1
  const e: Entry = {
    plan: {
      id,
      status: 'PENDING',
      minutesAgo: 0,
      verdict: null,
      manual,
      orders: [{ type: 'INSPECTION' }],
      succeeded: 0,
      stepMs: TICK_MS,
    },
    base: now,
  }
  entries.unshift(e)
  // 서버처럼 이상 이벤트를 받아 작업을 만든 순서로 알린다 (7.1, 10.2)
  const anomaly = anomalyFor(detail(e))
  if (anomaly) emit({ v: 1, type: 'anomaly.created', ts: ts(), payload: anomaly })
  emitTask(e)
  return e
}

/** 이상 이벤트 목록 (7.2). 작업을 만든 것은 작업에서, 나머지는 고정 목록에서 */
function anomalies(q: AnomalyQuery) {
  const all = [...entries.map((e) => anomalyFor(detail(e))), ...extraAnomalies]
    .filter((a): a is AnomalyEvent => !!a)
    .filter((a) => !q.equipment_id || q.equipment_id.trim().toLowerCase() === a.equipment_id)
    .filter((a) => !q.from || Date.parse(a.detected_at) >= Date.parse(q.from))
    .filter((a) => !q.to || Date.parse(a.detected_at) < Date.parse(q.to))
    .sort((a, b) => Date.parse(b.detected_at) - Date.parse(a.detected_at))
  const page = q.page ?? 0
  const size = q.size ?? 20
  return { items: all.slice(page * size, (page + 1) * size), page, size, total: all.length }
}

/** 관절 텔레메트리. 필드는 HW(-15) 확정 전이라 임시 모양이다 (이름·위치 rad) */
const JOINTS = ['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex', 'wrist_roll', 'gripper']
function telemetry() {
  if (!robotUp) return
  const t = Date.now() / 1000
  emit({
    v: 1,
    type: 'robot.telemetry',
    ts: ts(),
    payload: {
      robot_id: ROBOT_ID,
      kind: 'joints',
      data: { names: JOINTS, positions: JOINTS.map((_, i) => +(0.4 * Math.sin(t / 2 + i)).toFixed(3)) },
    },
  })
}

/** 등속 구간이 끝날 때마다 진동 요약을 받은 것처럼 알린다 (10.2 equipment.vibration) */
function vibration() {
  const payload = advanceVibration()
  if (payload) emit({ v: 1, type: 'equipment.vibration', ts: ts(), payload })
}

const VIBRATION_DEFAULT_MS = 10 * 60_000
const VIBRATION_MAX_MS = 60 * 60_000

function startTimers() {
  timers = [
    setInterval(tick, TICK_MS),
    setInterval(emitRobot, ROBOT_STATUS_MS),
    setInterval(telemetry, TELEMETRY_MS),
    // 구간(SEGMENT_MS)이 끝났는지 1초마다 본다. 끝난 구간이 있을 때만 보낸다
    setInterval(vibration, 1_000),
  ]
}

function hello(l: ControlHandlers) {
  l.onStatus('open')
  l.onMessage({ v: 1, type: 'hello', ts: ts(), payload: { server_time: ts() } })
}

function matches(t: TaskDetail, q: TaskQuery) {
  if (q.status?.length && !q.status.includes(t.status)) return false
  if (q.equipment_id && q.equipment_id.trim().toLowerCase() !== t.equipment_id) return false
  if (q.from && Date.parse(t.created_at) < Date.parse(q.from)) return false
  if (q.to && Date.parse(t.created_at) >= Date.parse(q.to)) return false
  if (q.review === 'PENDING' && !(t.status === 'COMPLETED' && !t.review)) return false
  if (q.review === 'DONE' && !t.review) return false
  if (q.inspection === 'OPEN' && !t.inspection?.open) return false
  if (q.inspection === 'RESOLVED' && !(t.inspection && !t.inspection.open)) return false
  return true
}

export const fakeServer: DataSource = {
  name: 'mock',
  me: () =>
    reply(() => {
      if (!operator) throw problem(401, 'UNAUTHENTICATED', '로그인이 필요하다')
      return operator
    }),
  loginUrl: null,
  /** mock 은 아무 이름이나 받는다 */
  devLogin: (username) =>
    reply(() => {
      const name = username.trim()
      operator = { id: 1, gitlab_username: name, display_name: null, role: 'OPERATOR' }
      return operator
    }),
  logout: () =>
    reply(() => {
      operator = null
    }),
  onUnauthenticated: () => () => {},
  getRobot: (id) =>
    reply(() => {
      if (id !== ROBOT_ID) throw problem(404, 'ROBOT_NOT_FOUND', `로봇 ${id} 이 없다`)
      return robotStatus()
    }),
  listRobotEvents: (id, q = {}) =>
    reply(() => {
      if (id !== ROBOT_ID) throw problem(404, 'ROBOT_NOT_FOUND', `로봇 ${id} 이 없다`)
      return robotEventPage(q)
    }),
  // mock 은 영상이 없다. 로봇과 같은 망에서 VITE_CAMERA_SOURCE=direct 면 mock 데이터로도 실제 영상을 본다
  videoUrl: (_id, camera) => directVideoUrl(camera),
  listEquipment: () => reply(() => equipmentFor(entries.map(detail), latestVibration())),
  getVibration: (id, q = {}) =>
    reply(() => {
      if (id.trim().toLowerCase() !== EQUIPMENT_ID) throw problem(404, 'EQUIPMENT_NOT_FOUND', `설비 ${id} 이 없다`)
      const to = q.to ? Date.parse(q.to) : Date.now()
      const from = q.from ? Date.parse(q.from) : to - VIBRATION_DEFAULT_MS
      if (from > to) throw problem(400, 'INVALID_REQUEST', 'from 이 to 보다 늦다')
      if (to - from > VIBRATION_MAX_MS) throw problem(400, 'INVALID_REQUEST', 'from~to 는 1시간 이하여야 한다')
      const max = q.max_points ?? 600
      if (!Number.isInteger(max) || max < 1 || max > 3600) throw problem(400, 'INVALID_REQUEST', 'max_points 는 1~3600 이다')
      return vibrationHistory(from, to, q.sensor_id?.trim() || undefined, max)
    }),
  createTask: (body) =>
    reply(() => {
      const id = body.equipment_id?.trim().toLowerCase()
      if (!id) throw problem(400, 'INVALID_REQUEST', 'equipment_id 가 없다')
      if (id !== EQUIPMENT_ID) throw problem(404, 'EQUIPMENT_NOT_FOUND', `설비 ${id} 이 없다`)
      const open = live()
      if (open) throw problem(409, 'EQUIPMENT_BUSY', `설비 ${id} 에 끝나지 않은 작업 ${open.plan.id} 이 있다`)
      return detail(createTask(true))
    }),
  listTasks: (q = {}) =>
    reply(() => {
      const page = q.page ?? 0
      const size = q.size ?? 20
      const all = entries
        .map(detail)
        .filter((t) => matches(t, q))
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.id - a.id)
      return { items: all.slice(page * size, (page + 1) * size).map(toSummary), page, size, total: all.length }
    }),
  getTask: (id) => reply(() => detail(find(id))),
  getTaskHistory: (id) => reply(() => historyOf(detail(find(id)))),
  listInterventions: (id) => reply(() => interventionsOf(detail(find(id)))),
  listAnomalyEvents: (q = {}) => reply(() => anomalies(q)),
  getMetricsSummary: (range) => reply(() => mockSummary(entries.map(detail), range)),
  downloadMetricsCsv: (kind, range) => reply(() => mockCsv(kind, entries.map(detail), range)),
  reviewTask: (id, body) =>
    reply(() => {
      const e = find(id)
      if (e.plan.status !== 'COMPLETED') throw problem(409, 'INVALID_TRANSITION', `작업 ${id} 은 COMPLETED 가 아니다`)
      if (e.plan.review) throw problem(409, 'ALREADY_REVIEWED', `작업 ${id} 은 이미 확인했다`)
      e.plan.review = { passed: body.passed, note: body.note || null, reviewed_by: null, reviewed_at: ts() }
      emitTask(e)
      return detail(e)
    }),
  resolveInspection: (id, body) =>
    reply(() => {
      const e = find(id)
      if (e.plan.status !== 'ESCALATED') throw problem(409, 'INVALID_TRANSITION', `작업 ${id} 은 ESCALATED 가 아니다`)
      if (e.plan.inspectionNote !== undefined) throw problem(409, 'ALREADY_RESOLVED', `작업 ${id} 은 이미 처리했다`)
      e.plan.inspectionNote = body.note || null
      emitTask(e)
      return detail(e)
    }),
  // 4.5: 작업은 바로 HALTED(STOP_REQUESTED). 로봇 응답과 상관없이 멈춘 상태로 남는다
  stopTask: (id) =>
    reply(() => {
      const e = find(id)
      if (e.plan.status !== 'RUNNING' || resumePending.has(id)) {
        throw problem(409, 'INVALID_TRANSITION', `작업 ${id} 은 RUNNING 이 아니다`)
      }
      e.plan.status = 'HALTED'
      e.plan.haltReason = 'STOP_REQUESTED'
      const a = operatorAction(e, 'STOP')
      emitTask(e)
      settle(a, robotUp ? 'ACCEPTED' : 'NO_ACK', robotUp ? ACK_MS : NO_ACK_MS)
      return a
    }),
  // 4.6: 운영자가 멈춘 지시는 즉시 명령 resume(로봇이 수락하면 RUNNING), 실패로 멈춘 작업은 실패한 단계부터 새 지시(바로 RUNNING)
  resumeTask: (id) =>
    reply(() => {
      const e = find(id)
      if (e.plan.status !== 'HALTED') throw problem(409, 'INVALID_TRANSITION', `작업 ${id} 은 HALTED 가 아니다`)
      if (!robotUp) throw problem(409, 'ROBOT_OFFLINE', `로봇 ${ROBOT_ID} 이 연결되어 있지 않다`)
      if (resumePending.has(id)) throw problem(409, 'RESUME_PENDING', `작업 ${id} 은 이미 응답을 기다리는 재개 요청이 있다`)
      const restart = () => {
        e.plan.status = 'RUNNING'
        e.plan.failed = undefined
        e.plan.haltReason = undefined
      }
      if (e.plan.failed) {
        restart()
        const a = operatorAction(e, 'RESUME')
        emitTask(e)
        settle(a, 'ACCEPTED', ACK_MS)
        return a
      }
      const a = operatorAction(e, 'RESUME')
      resumePending.add(id)
      settle(a, 'ACCEPTED', ACK_MS, () => {
        resumePending.delete(id)
        restart()
        emitTask(e)
      })
      return a
    }),
  // 4.7: 시작 전이나 멈춘 작업만. 작업은 바로 끝나고, 살아 있는 지시가 있으면 cancel 결과를 따로 알린다
  abortTask: (id) =>
    reply(() => {
      const e = find(id)
      if (e.plan.status !== 'PENDING' && e.plan.status !== 'HALTED') {
        throw problem(409, 'INVALID_TRANSITION', `작업 ${id} 은 RUNNING 이거나 이미 끝났다`)
      }
      const orderAlive = e.plan.status === 'HALTED' && !e.plan.failed
      const a = operatorAction(e, 'ABORT')
      e.plan.status = 'ABORTED'
      resumePending.delete(id)
      idle = 0
      emitTask(e)
      if (orderAlive) settle(a, robotUp ? 'ACCEPTED' : 'NO_ACK', robotUp ? ACK_MS : NO_ACK_MS)
      return detail(e)
    }),
  connect(l) {
    listeners.add(l)
    if (listeners.size === 1) startTimers()
    l.onStatus('connecting')
    setTimeout(() => (controlUp ? hello(l) : l.onStatus('closed')), LATENCY_MS)
    return () => {
      listeners.delete(l)
      if (listeners.size === 0) {
        timers.forEach(clearInterval)
        timers = []
      }
    }
  },
}

/** 개발용 조작. 화면의 개발 메뉴에서 끊김·멈춤을 흉내 낸다 */
export const mockControls = {
  /**
   * 진동 명세 변경안(-114: 6.5 threshold, equipment.vibration samples)을 낼지.
   * 끄면 지금 명세대로 내므로 화면이 서버 반영 전처럼 동작하는지 볼 수 있다
   */
  vibrationExtension: vibrationExtension.get,
  setVibrationExtension: vibrationExtension.set,
  /** 관제 실시간 연결 끊김·복구. 복구하면 hello 부터 다시 보낸다 (API 10.1) */
  setControlLink(up: boolean) {
    controlUp = up
    listeners.forEach((l) => (up ? hello(l) : l.onStatus('closed')))
  },
  /** 로봇 연결 끊김·복구 (robot.link) */
  setRobotLink(up: boolean) {
    if (robotUp !== up) logRobotEvent(up ? 'CONNECTED' : 'DISCONNECTED', up ? 'ONLINE' : 'CONNECTIONBROKEN')
    robotUp = up
    if (up) lastSeen = Date.now()
    emit({
      v: 1,
      type: 'robot.link',
      ts: ts(),
      payload: { robot_id: ROBOT_ID, connected: up, last_seen_at: kstIso(lastSeen) },
    })
    emitRobot()
  },
  /** 진행 중인 단계가 실패해 작업이 멈춘 것처럼 만든다 (HALTED 화면 확인용). 재개는 -98·-116 전이라 새로 고침해야 풀린다 */
  haltLive() {
    const e = live()
    if (!e || e.plan.status !== 'RUNNING') return
    const step = detail(e).steps.find((s) => s.status === 'RUNNING')
    if (!step) return
    const code = STEP_FAILURE[step.step]
    e.plan.status = 'HALTED'
    e.plan.failed = code
    e.plan.haltReason = code
    emitTask(e)
  },
}
