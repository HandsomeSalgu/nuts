import type { ReactNode } from 'react'
import type { AnomalyEvent, RobotStatus, StepAttempt, StepStatus, TaskDetail, TaskStatus, TaskStep, TaskSummary, VibrationLevel } from './api/types'
import { isFinished } from './api/types'
import {
  ANOMALY_DISPOSITION_LABEL,
  BIT_LABEL,
  MEASUREMENT_SOURCE_LABEL,
  VIBRATION_LEVEL_LABEL,
  FAILURE_CODE_LABEL,
  ORDER_STATUS_LABEL,
  ORDER_TYPE_LABEL,
  ROBOT_MODE_LABEL,
  STEP_STATUS_LABEL,
  STEP_TYPE_LABEL,
  TASK_STATUS_LABEL,
  VERDICT_LABEL,
  fmtIso,
  fmtIsoDay,
  isoDuration,
  labelOf,
} from './labels'
import { href } from './router'

export function Panel({ title, action, className = '', children }: { title: ReactNode; action?: ReactNode; className?: string; children: ReactNode }) {
  return (
    <section className={`panel ${className}`}>
      <div className="panel-head">
        <h2>{title}</h2>
        {action}
      </div>
      {children}
    </section>
  )
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>

/** 아직 없는 API 를 쓰는 자리. 무엇을 기다리는지 적는다 */
export const Pending = ({ children }: { children: ReactNode }) => <p className="empty pending">준비 중 · {children}</p>

export const ErrorText = ({ children }: { children: ReactNode }) => <p className="empty text-danger">{children}</p>

export type Tone = 'ok' | 'warn' | 'danger' | 'info' | 'muted'

export const Badge = ({ tone, children }: { tone: Tone; children: ReactNode }) => <span className={`badge tone-badge-${tone}`}>{children}</span>

const TASK_TONE: Record<TaskStatus, Tone> = {
  PENDING: 'muted',
  RUNNING: 'info',
  HALTED: 'danger',
  COMPLETED: 'ok',
  DISMISSED: 'ok',
  ESCALATED: 'warn',
  ABORTED: 'muted',
}

const STEP_TONE: Record<StepStatus, Tone> = { PENDING: 'muted', RUNNING: 'info', SUCCEEDED: 'ok', FAILED: 'danger' }

export const TaskBadge = ({ status }: { status: TaskStatus }) => <Badge tone={TASK_TONE[status]}>{TASK_STATUS_LABEL[status]}</Badge>
export const StepBadge = ({ status }: { status: StepStatus }) => <Badge tone={STEP_TONE[status]}>{STEP_STATUS_LABEL[status]}</Badge>

/** 로봇은 연결 상태가 먼저고, 연결돼 있을 때 모드를 보여 준다 (API 8.1) */
export function RobotBadge({ robot }: { robot?: RobotStatus }) {
  if (!robot?.connected) return <Badge tone="danger">연결 끊김</Badge>
  const tone: Tone =
    robot.mode === 'AUTO' ? 'info' : robot.mode === 'IDLE' ? 'ok' : robot.mode === 'PAUSED' ? 'warn' : robot.mode === 'FAULT' || robot.mode === 'STOP' ? 'danger' : 'muted'
  return <Badge tone={tone}>{labelOf(ROBOT_MODE_LABEL, robot.mode)}</Badge>
}

/** 판정과 멈춘 이유 */
export function TaskTags({ task }: { task: Pick<TaskDetail, 'inspection_verdict' | 'halt_reason' | 'status'> }) {
  return (
    <>
      {task.inspection_verdict && <Badge tone={task.inspection_verdict === 'LOOSE' ? 'warn' : 'muted'}>판정 {VERDICT_LABEL[task.inspection_verdict]}</Badge>}
      {task.halt_reason && (
        <Badge tone={task.status === 'HALTED' ? 'danger' : 'muted'}>
          {FAILURE_CODE_LABEL[task.halt_reason]} <code>{task.halt_reason}</code>
        </Badge>
      )}
    </>
  )
}

const VIBRATION_TONE: Record<VibrationLevel, Tone> = { NORMAL: 'ok', WARNING: 'warn', CRITICAL: 'danger' }

/** 진동 판정 (6.1). 기준선이 없으면 level 이 null 이다 */
export const VibrationBadge = ({ level }: { level: VibrationLevel | null }) =>
  level ? <Badge tone={VIBRATION_TONE[level]}>{VIBRATION_LEVEL_LABEL[level]}</Badge> : <Badge tone="muted">기준선 없음</Badge>

/** 이상 점수와 임계값 (7.1 detail). 형식이 확정 전이라 없으면 '-' */
export function AnomalyScore({ event }: { event: Pick<AnomalyEvent, 'detail'> }) {
  const score = event.detail?.anomaly_score
  const threshold = event.detail?.threshold
  if (typeof score !== 'number') return <>-</>
  return (
    <>
      {score.toFixed(1)}
      {typeof threshold === 'number' && <span className="sub"> / 기준 {threshold}</span>}
    </>
  )
}

export const RobotLink = ({ id }: { id?: string | null }) => (id ? <a href={href.robot(id)}>{id}</a> : <>-</>)
export const EquipmentLink = ({ id }: { id?: string | null }) => (id ? <a href={href.equipment(id)}>{id}</a> : <>-</>)
export const TaskLink = ({ id }: { id?: number | null }) => (id != null ? <a href={href.task(id)}>작업 {id}</a> : <>-</>)

/** 마지막 시도 */
const lastAttempt = (s: TaskStep): StepAttempt | undefined => s.attempts[s.attempts.length - 1]

/** params 에서 사람이 볼 값 (통신 규격 5.2) */
function stepParams(s: TaskStep) {
  const p = s.params
  if (typeof p.bitId === 'string') return `${p.bitId} (${labelOf(BIT_LABEL, p.bitId)})`
  if (Array.isArray(p.boltIds)) return (p.boltIds as string[]).join(', ')
  if (typeof p.target === 'string') return p.target
  if (typeof p.equipmentId === 'string') return p.equipmentId
  return ''
}

/** 지시별로 묶은 단계 목록. 지시는 점검 → 정비 → 복귀 순으로 붙는다 (task-state.md 2장) */
export function StepList({ task }: { task: TaskDetail }) {
  if (task.orders.length === 0) return <Empty>아직 보낸 지시가 없습니다</Empty>
  return (
    <div className="orders">
      {task.orders.map((o) => (
        <div key={o.order_id}>
          <div className="order-head">
            {ORDER_TYPE_LABEL[o.order_type]} <code>{o.order_id}</code>
            <span className="sub">{ORDER_STATUS_LABEL[o.status]}</span>
          </div>
          <ol className="steps" start={o.first_step_seq}>
            {task.steps
              .filter((s) => s.seq >= o.first_step_seq && s.seq <= o.last_step_seq)
              .map((s) => (
                <li key={s.seq} value={s.seq} className={`step-${s.status.toLowerCase()}`}>
                  <span className="step-name">{STEP_TYPE_LABEL[s.step]}</span>
                  <span className="sub">{stepParams(s)}</span>
                  {(lastAttempt(s)?.retries ?? 0) > 0 && <span className="retry">재시도 {lastAttempt(s)!.retries}</span>}
                </li>
              ))}
          </ol>
        </div>
      ))}
    </div>
  )
}

/** 단계별 기록 표 (FR-20). 마지막 시도 기준이고, 시도가 여럿이면 횟수를 보여 준다 */
export function StepTable({ task }: { task: TaskDetail }) {
  if (task.steps.length === 0) return <Empty>단계가 없습니다</Empty>
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>지시</th>
            <th>단계</th>
            <th>대상</th>
            <th>상태</th>
            <th>시도</th>
            <th>시작</th>
            <th>종료</th>
            <th>소요</th>
            <th>실패</th>
          </tr>
        </thead>
        <tbody>
          {task.steps.map((s) => {
            const a = lastAttempt(s)
            return (
              <tr key={s.seq} className={s.status === 'RUNNING' ? 'row-current' : ''}>
                <td className="num">{s.seq}</td>
                <td>{ORDER_TYPE_LABEL[s.order_type]}</td>
                <td>{STEP_TYPE_LABEL[s.step]}</td>
                <td className="sub">{stepParams(s)}</td>
                <td>
                  <StepBadge status={s.status} />
                </td>
                <td className="num">
                  {s.attempt || '-'}
                  {a?.retries ? <span className="retry"> · 재시도 {a.retries}</span> : null}
                </td>
                <td className="num">{fmtIso(a?.started_at)}</td>
                <td className="num">{fmtIso(a?.finished_at)}</td>
                <td className="num">{a ? isoDuration(a.started_at, a.finished_at) : '-'}</td>
                <td>
                  {a?.failure_code ? (
                    <>
                      <code>{a.failure_code}</code>
                      {a.detail && <div className="sub">{a.detail}</div>}
                    </>
                  ) : (
                    '-'
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}


/** 로봇 위치 (map 좌표, m). 설비 위치는 로봇 지도에 있어 아직 그리지 않는다 (통신 규격 D-3) */
export function MiniMap({ robots, focus }: { robots: RobotStatus[]; focus?: string }) {
  // 맵 좌표 10×9 m 가정, 원점은 가운데. SLAM 지도 연동 시 교체
  const S = 24
  const W = 10
  const H = 9
  return (
    <svg className="minimap" viewBox={`0 0 ${W * S} ${H * S}`} role="img" aria-label="로봇 위치">
      <rect width={W * S} height={H * S} className="floor" />
      {robots
        .filter((r) => r.pose)
        .map((r) => (
          <a key={r.robot_id} href={href.robot(r.robot_id)}>
            <g
              transform={`translate(${(r.pose!.x + W / 2) * S},${(H / 2 - r.pose!.y) * S})`}
              className={`robot-mark ${r.connected ? '' : 'robot-mark-offline'} ${focus && focus !== r.robot_id ? 'dim' : ''}`}
            >
              <g transform={`rotate(${(-r.pose!.theta * 180) / Math.PI})`}>
                <circle r={8} className="robot-body" />
                <line x2={12} className="robot-heading" />
              </g>
              <text y={-12} textAnchor="middle">
                {r.robot_id}
              </text>
            </g>
          </a>
        ))}
    </svg>
  )
}

/** 작업 목록 표 (4.3 항목) */
export function TaskTable({ tasks }: { tasks: TaskSummary[] }) {
  if (tasks.length === 0) return <Empty>조건에 맞는 작업이 없습니다</Empty>
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>작업</th>
            <th>생성</th>
            <th>로봇</th>
            <th>설비</th>
            <th>상태</th>
            <th>현재 단계</th>
            <th>판정·멈춘 이유</th>
            <th>소요</th>
            <th>확인</th>
          </tr>
        </thead>
        <tbody>
          {tasks.map((t) => (
            <tr key={t.id}>
              <td>
                <TaskLink id={t.id} />
              </td>
              <td className="num">{fmtIso(t.created_at)}</td>
              <td>
                <RobotLink id={t.robot_id} />
              </td>
              <td>
                <EquipmentLink id={t.equipment_id} />
              </td>
              <td>
                <TaskBadge status={t.status} />
              </td>
              <td>{t.current_step && !isFinished(t.status) ? STEP_TYPE_LABEL[t.current_step] : '-'}</td>
              <td>
                <span className="tags">
                  <TaskTags task={t} />
                </span>
              </td>
              <td className="num">{t.started_at ? isoDuration(t.started_at, t.finished_at) : '-'}</td>
              <td>
                <ReviewState task={t} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** 사람 확인이 남았는지 (FR-19 결과 확인, FR-04 점검 요청) */
export function ReviewState({ task }: { task: Pick<TaskDetail, 'status' | 'review' | 'inspection'> }) {
  if (task.status === 'COMPLETED') {
    if (!task.review) return <Badge tone="warn">결과 확인 전</Badge>
    return <Badge tone={task.review.passed ? 'ok' : 'danger'}>{task.review.passed ? '확인 · 합격' : '확인 · 불합격'}</Badge>
  }
  if (task.inspection) return <Badge tone={task.inspection.open ? 'warn' : 'ok'}>{task.inspection.open ? '점검 처리 전' : '점검 처리함'}</Badge>
  return <>-</>
}

export function Bar({ value, max = 100, tone }: { value: number; max?: number; tone?: 'ok' | 'warn' | 'danger' }) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100))
  const t = tone ?? (pct < 20 ? 'danger' : pct < 50 ? 'warn' : 'ok')
  return (
    <span className="bar">
      <span className={`bar-fill tone-${t}`} style={{ width: `${pct}%` }} />
    </span>
  )
}

/** 이상 이벤트 목록 (7.2). 작업을 만든 이벤트는 그 작업으로 간다 */
export function AnomalyTable({ events }: { events: AnomalyEvent[] }) {
  if (events.length === 0) return <Empty>받은 이상 이벤트가 없습니다</Empty>
  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>감지</th>
            <th>설비</th>
            <th>단계</th>
            <th>이상 점수</th>
            <th>처리</th>
            <th>작업</th>
            <th>출처</th>
          </tr>
        </thead>
        <tbody>
          {events.map((a) => (
            <tr key={a.id}>
              <td className="num">{fmtIsoDay(a.detected_at)}</td>
              <td>
                <EquipmentLink id={a.equipment_id} />
              </td>
              <td>
                <VibrationBadge level={a.level} />
              </td>
              <td className="num">
                <AnomalyScore event={a} />
              </td>
              <td>
                {ANOMALY_DISPOSITION_LABEL[a.disposition] ?? a.disposition}
                {a.cleared_at && <div className="sub">구간 끝남 {fmtIsoDay(a.cleared_at)}</div>}
              </td>
              <td>
                <TaskLink id={a.task_id} />
              </td>
              <td className="sub">{MEASUREMENT_SOURCE_LABEL[a.source] ?? a.source}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
