import { useState } from 'react'
import type { OperatorEntry, TaskDetail as TaskDetailData, TaskQuery, TaskStatus } from '../api/types'
import { isFinished } from '../api/types'
import {
  AnomalyScore,
  Empty,
  EquipmentLink,
  ErrorText,
  Panel,
  ReviewState,
  RobotLink,
  StepList,
  StepTable,
  TaskBadge,
  TaskTable,
  TaskTags,
  VibrationBadge,
} from '../components'
import { interventionWhat, interventionWhen } from '../control/interventions'
import { useAnomalyEvent, useInterventions, useTask, useTasks } from '../control/queries'
import { useControlContext } from '../control/useControl'
import { CreateTask } from '../CreateTask'
import { ResolveForm, ReviewForm } from '../forms'
import { TaskControls } from '../TaskControls'
import {
  ANOMALY_DISPOSITION_LABEL,
  BIT_LABEL,
  FAILURE_CODE_LABEL,
  FASTEN_RESULT_LABEL,
  OPERATOR_ACTION_LABEL,
  OPERATOR_RESULT_LABEL,
  ORDER_STATUS_LABEL,
  ORDER_TYPE_LABEL,
  ROBOT_VERDICT_LABEL,
  STEP_TYPE_LABEL,
  TASK_STATUS_LABEL,
  TORQUE_MARK_LABEL,
  VERDICT_LABEL,
  fmtIso,
  fmtIsoDay,
  isoDuration,
  labelOf,
} from '../labels'
import { href } from '../router'

const STATUSES: TaskStatus[] = ['PENDING', 'RUNNING', 'HALTED', 'COMPLETED', 'DISMISSED', 'ESCALATED', 'ABORTED']
const PAGE_SIZE = 20

/** 진행 중인 작업과 지난 작업 (API 4.3은 목록과 이력을 같은 API로 준다) */
export function TaskList() {
  const { state } = useControlContext()
  const active = Object.values(state.tasks)
    .filter((t) => !isFinished(t.status))
    .sort((a, b) => b.id - a.id)
  const [status, setStatus] = useState<TaskStatus | ''>('')
  const [page, setPage] = useState(0)
  const query: TaskQuery = { status: status ? [status] : undefined, page, size: PAGE_SIZE }
  const list = useTasks(query)
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / PAGE_SIZE)) : 1

  return (
    <div className="page">
      <CreateTask />

      <div className="cards">
        {active.length === 0 && <Empty>진행 중인 작업이 없습니다</Empty>}
        {active.map((t) => (
          <Panel key={t.id} title={<a href={href.task(t.id)}>작업 {t.id}</a>} action={<TaskBadge status={t.status} />}>
            <dl>
              <dt>로봇</dt>
              <dd>
                <RobotLink id={t.robot_id} />
              </dd>
              <dt>설비</dt>
              <dd>
                <EquipmentLink id={t.equipment_id} />
              </dd>
              <dt>현재 단계</dt>
              <dd>{t.current_step ? STEP_TYPE_LABEL[t.current_step] : '-'}</dd>
              <dt>경과</dt>
              <dd>{t.started_at ? isoDuration(t.started_at) : '시작 전'}</dd>
            </dl>
            <p className="tags">
              <TaskTags task={t} />
            </p>
            <TaskControls taskId={t.id} status={t.status} />
          </Panel>
        ))}
      </div>

      <Panel
        title={`작업 이력${list.data ? ` (${list.data.total})` : ''}`}
        action={
          <div className="filters">
            <select
              value={status}
              onChange={(e) => {
                setStatus(e.target.value as TaskStatus | '')
                setPage(0)
              }}
              aria-label="상태"
            >
              <option value="">전체 상태</option>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {TASK_STATUS_LABEL[s]}
                </option>
              ))}
            </select>
            <button className="small" disabled={page === 0} onClick={() => setPage(page - 1)}>
              이전
            </button>
            <span className="sub">
              {page + 1} / {pages}
            </span>
            <button className="small" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>
              다음
            </button>
          </div>
        }
      >
        {list.error ? <ErrorText>{list.error}</ErrorText> : <TaskTable tasks={list.data?.items ?? []} />}
      </Panel>
    </div>
  )
}

/** 작업을 만든 이상 이벤트 (7.2). 직접 만든 작업이면 없다 */
function AnomalyCause({ task }: { task: TaskDetailData }) {
  const { data: event, error, loading } = useAnomalyEvent(task)
  if (task.anomaly_event_id === null) return <>- (직접 만든 작업)</>
  if (loading && !event) return <span className="sub">불러오는 중…</span>
  if (error) return <span className="text-danger">이벤트 {task.anomaly_event_id}을(를) 읽지 못했습니다: {error}</span>
  if (!event) return <>이벤트 {task.anomaly_event_id}</>
  const sensor = event.detail?.dominant_sensor
  return (
    <span className="tags">
      <span className="num">{fmtIso(event.detected_at)} 감지</span>
      <VibrationBadge level={event.level} />
      <span>
        점수 <AnomalyScore event={event} />
      </span>
      {typeof sensor === 'string' && <span className="sub">센서 {sensor}</span>}
      <span className="sub">{ANOMALY_DISPOSITION_LABEL[event.disposition] ?? event.disposition}</span>
    </span>
  )
}

/** 운영자 조작 (4.4). 서버가 보낸 pause 는 사람 개입이 아니라 따로 적는다 (4.5) */
function OperatorText({ entry: e }: { entry: OperatorEntry }) {
  const who = e.source === 'SERVER' ? '서버 자동 일시정지' : `운영자 ${OPERATOR_ACTION_LABEL[e.action] ?? e.action}`
  return (
    <>
      {who} · {OPERATOR_RESULT_LABEL[e.result] ?? e.result}
      {e.user && ` · ${e.user}`}
    </>
  )
}

/**
 * 서버 밖 개입 기록 (API 4.9, NFR-01 ②). 보기만 한다: 입력은 화면에 두지 않기로 했다 (4.9, 측정 주관 답 2026-11-04).
 * 검증 판정(4.10~4.12)의 "서버 밖 개입"이 이 기록이다
 */
function Interventions({ task }: { task: TaskDetailData }) {
  const list = useInterventions(task.id)
  const items = list.data ?? []
  return (
    <Panel
      title={`서버 밖 개입 기록${list.data ? ` (${items.length})` : ''}`}
      action={
        <button className="small" onClick={list.reload} disabled={list.loading}>
          새로 고침
        </button>
      }
    >
      {list.error ? (
        <ErrorText>기록을 읽지 못했습니다: {list.error}</ErrorText>
      ) : items.length === 0 ? (
        <Empty>{list.loading ? '불러오는 중…' : isFinished(task.status) ? '남긴 개입 기록이 없습니다' : '개입 기록은 작업이 끝난 뒤에 남깁니다'}</Empty>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>언제</th>
                <th>무엇을</th>
                <th>메모</th>
                <th>남긴 사람</th>
                <th>남긴 시각</th>
              </tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.id}>
                  <td>{interventionWhen(i, task.steps)}</td>
                  <td>{interventionWhat(i)}</td>
                  <td className="sub">{i.note ?? '-'}</td>
                  <td>{i.recorded_by ?? '-'}</td>
                  <td className="num">{fmtIsoDay(i.recorded_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="meta">로봇을 손으로 옮기거나 비트를 끼워 준 것처럼 서버가 모르는 사람 개입입니다. 검증 판정에 반영됩니다.</p>
    </Panel>
  )
}

export function TaskDetail({ id }: { id: number }) {
  const { data, error, loading } = useTask(id)
  if (!data) return loading ? <Empty>불러오는 중…</Empty> : <ErrorText>{error ?? `작업 ${id}을(를) 찾을 수 없습니다`}</ErrorText>
  const { task, history } = data

  return (
    <div className="page">
      <div className="page-head">
        <h2 className="title">작업 {task.id}</h2>
        <TaskBadge status={task.status} />
        <TaskTags task={task} />
        <ReviewState task={task} />
      </div>

      <div className="cols-1-1">
        <Panel title="개요">
          <dl>
            <dt>로봇</dt>
            <dd>
              <RobotLink id={task.robot_id} />
            </dd>
            <dt>설비</dt>
            <dd>
              <EquipmentLink id={task.equipment_id} />
            </dd>
            <dt>원인 이상 이벤트</dt>
            <dd>
              <AnomalyCause task={task} />
            </dd>
            <dt>판정</dt>
            <dd>{task.inspection_verdict ? VERDICT_LABEL[task.inspection_verdict] : '점검 전'}</dd>
            <dt>생성</dt>
            <dd className="num">{fmtIso(task.created_at)}</dd>
            <dt>시작</dt>
            <dd className="num">{fmtIso(task.started_at)}</dd>
            <dt>종료</dt>
            <dd className="num">{fmtIso(task.finished_at)}</dd>
            <dt>소요</dt>
            <dd className="num">{task.started_at ? isoDuration(task.started_at, task.finished_at) : '-'}</dd>
          </dl>
        </Panel>
        <Panel title="진행">
          <StepList task={task} />
          <TaskControls taskId={task.id} status={task.status} allowAbort />
        </Panel>
      </div>

      {task.status === 'COMPLETED' && (
        <Panel title="사람 결과 확인 (FR-19)">
          {task.review ? (
            <dl>
              <dt>결과</dt>
              <dd>{task.review.passed ? '합격' : '불합격'}</dd>
              <dt>내용</dt>
              <dd>{task.review.note ?? '-'}</dd>
              <dt>확인 시각</dt>
              <dd className="num">{fmtIso(task.review.reviewed_at)}</dd>
            </dl>
          ) : (
            <ReviewForm taskId={task.id} />
          )}
        </Panel>
      )}
      {task.inspection && (
        <Panel title="점검 요청 (FR-04)" className={task.inspection.open ? 'callout-warn' : ''}>
          {task.inspection.open ? (
            <>
              <p className="sub">현장 확인으로 판정하지 못했습니다. 사람이 확인한 뒤 처리 완료를 남깁니다.</p>
              <ResolveForm taskId={task.id} />
            </>
          ) : (
            <dl>
              <dt>처리 내용</dt>
              <dd>{task.inspection.note ?? '-'}</dd>
              <dt>처리 시각</dt>
              <dd className="num">{fmtIso(task.inspection.resolved_at)}</dd>
            </dl>
          )}
        </Panel>
      )}

      <Panel title="볼트">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>볼트</th>
                <th>비트</th>
                <th>마킹</th>
                <th>로봇 판정</th>
                <th>체결</th>
                <th>회전수</th>
                <th>정비 뒤 확인</th>
              </tr>
            </thead>
            <tbody>
              {task.bolts.map((b) => (
                <tr key={b.bolt_id}>
                  <td>
                    <code>{b.bolt_id}</code>
                    {!b.registered && <div className="sub text-danger">표에 없는 볼트</div>}
                  </td>
                  <td>{b.bit_id ? labelOf(BIT_LABEL, b.bit_id) : '-'}</td>
                  <td>{b.torque_mark ? TORQUE_MARK_LABEL[b.torque_mark] : '-'}</td>
                  <td>{b.robot_verdict ? ROBOT_VERDICT_LABEL[b.robot_verdict] : '-'}</td>
                  <td>{b.fasten_result ? FASTEN_RESULT_LABEL[b.fasten_result] : '-'}</td>
                  <td className="num">{b.revolutions ?? '-'}</td>
                  <td>{b.recheck_verdict ? ROBOT_VERDICT_LABEL[b.recheck_verdict] : '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <Panel title="지시">
        {task.orders.length === 0 ? (
          <Empty>아직 보낸 지시가 없습니다</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>지시</th>
                  <th>종류</th>
                  <th>단계</th>
                  <th>상태</th>
                  <th>보냄</th>
                  <th>수락</th>
                  <th>끝남</th>
                  <th>실패·거절</th>
                </tr>
              </thead>
              <tbody>
                {task.orders.map((o) => (
                  <tr key={o.order_id}>
                    <td>
                      <code>{o.order_id}</code>
                    </td>
                    <td>{ORDER_TYPE_LABEL[o.order_type]}</td>
                    <td className="num">
                      {o.first_step_seq}~{o.last_step_seq}
                    </td>
                    <td>{ORDER_STATUS_LABEL[o.status]}</td>
                    <td className="num">{fmtIso(o.sent_at)}</td>
                    <td className="num">{fmtIso(o.accepted_at)}</td>
                    <td className="num">{fmtIso(o.finished_at)}</td>
                    <td>{o.failure_code ? <code>{o.failure_code}</code> : (o.reject_reason ?? '-')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel title="단계별 기록">
        <StepTable task={task} />
      </Panel>

      <Interventions task={task} />

      <Panel title="타임라인">
        <ul className="events">
          {history.entries.map((e, i) =>
            e.kind === 'STATUS' ? (
              <li key={i} className={e.to_status === 'HALTED' ? 'error' : ''}>
                <time>{fmtIso(e.at)}</time>
                <span>
                  {e.from_status ? `${TASK_STATUS_LABEL[e.from_status]} → ` : ''}
                  {TASK_STATUS_LABEL[e.to_status]}
                  {e.reason && ` (${FAILURE_CODE_LABEL[e.reason]})`}
                </span>
              </li>
            ) : (
              <li key={i} className={e.result === 'REJECTED' || e.result === 'NO_ACK' ? 'error' : ''}>
                <time>{fmtIso(e.at)}</time>
                <span>
                  <OperatorText entry={e} />
                </span>
              </li>
            ),
          )}
        </ul>
      </Panel>
    </div>
  )
}
