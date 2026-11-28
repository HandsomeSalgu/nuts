import { useState } from 'react'
import { ROBOT_IDS } from '../api/source'
import type { RobotTelemetry } from '../api/types'
import { Badge, Bar, Empty, ErrorText, MiniMap, Panel, RobotBadge, StepList, TaskBadge, TaskLink, TaskTable } from '../components'
import { useRobotEvents, useTask, useTasks } from '../control/queries'
import { arrivedLate, eventDetail, eventTone } from '../control/robotEvents'
import { useControlContext } from '../control/useControl'
import { BIT_LABEL, ORDER_STATE_LABEL, ROBOT_EVENT_LABEL, STEP_TYPE_LABEL, fmtIso, fmtIsoDay, labelOf, rad2deg } from '../labels'
import { href } from '../router'
import { TaskControls } from '../TaskControls'
import { CameraView } from '../CameraView'

/** 연결이 끊긴 지 몇 초인지 (last_seen_at 기준) */
const sinceSeen = (iso: string | null) => (iso ? Math.round((Date.now() - Date.parse(iso)) / 1000) : null)

export function RobotList() {
  const { state } = useControlContext()
  const robots = ROBOT_IDS.map((id) => state.robots[id]).filter(Boolean)
  return (
    <div className="page">
      {robots.length === 0 && <Empty>로봇 상태를 아직 받지 못했습니다</Empty>}
      <div className="cards">
        {robots.map((r) => (
          <a key={r.robot_id} href={href.robot(r.robot_id)} className="card">
            <div className="panel-head">
              <strong>{r.robot_id}</strong>
              <RobotBadge robot={r} />
            </div>
            <dl>
              <dt>현재 작업</dt>
              <dd>{r.task_id ? `작업 ${r.task_id}${r.step ? ` · ${STEP_TYPE_LABEL[r.step]}` : ''}` : '-'}</dd>
              <dt>장착 비트</dt>
              <dd>{r.bit_id ? labelOf(BIT_LABEL, r.bit_id) : '-'}</dd>
              {r.battery?.map((b) => (
                <BatteryRow key={b.pack} pack={b.pack} percent={b.percent} />
              ))}
              <dt>위치</dt>
              <dd className="num">{r.pose ? `(${r.pose.x.toFixed(2)}, ${r.pose.y.toFixed(2)}) m` : '-'}</dd>
            </dl>
          </a>
        ))}
      </div>
      <Panel title="맵">
        <MiniMap robots={robots} />
      </Panel>
    </div>
  )
}

function BatteryRow({ pack, percent }: { pack: string; percent: number }) {
  return (
    <>
      <dt>배터리 {pack}</dt>
      <dd className="with-bar">
        <Bar value={percent} /> {Math.round(percent)}%
      </dd>
    </>
  )
}

function CurrentTask({ id }: { id: number }) {
  const { data, error } = useTask(id)
  return (
    <Panel title={<TaskLink id={id} />} action={data && <TaskBadge status={data.task.status} />}>
      {error && <ErrorText>{error}</ErrorText>}
      {data && (
        <>
          <StepList task={data.task} />
          <TaskControls taskId={id} status={data.task.status} />
        </>
      )}
    </Panel>
  )
}

/** 관절 텔레메트리. 필드는 HW(-15)가 정하기 전이라, names·positions 가 있으면 표로, 아니면 받은 그대로 보여 준다 */
function Joints({ data }: { data?: RobotTelemetry['data'] }) {
  if (!data) return <Empty>관절 값을 아직 받지 못했습니다</Empty>
  const { names, positions } = data as { names?: unknown; positions?: unknown }
  if (Array.isArray(names) && Array.isArray(positions)) {
    return (
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>관절</th>
              <th>위치</th>
            </tr>
          </thead>
          <tbody>
            {names.map((n, i) => (
              <tr key={String(n)}>
                <td>
                  <code>{String(n)}</code>
                </td>
                <td className="num">{typeof positions[i] === 'number' ? `${rad2deg(positions[i]).toFixed(1)}°` : '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }
  return <pre className="raw">{JSON.stringify(data, null, 2)}</pre>
}

const EVENT_PAGE_SIZE = 10

/** 연결·정지 기록 (API 8.3). 언제 끊기고 붙었는지, 정지·고장이 어느 작업 중에 났는지 본다 */
function RobotEvents({ id }: { id: string }) {
  const [page, setPage] = useState(0)
  const events = useRobotEvents(id, { page, size: EVENT_PAGE_SIZE })
  const total = events.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / EVENT_PAGE_SIZE))
  const items = events.data?.items ?? []

  return (
    <Panel
      title={`연결·정지 기록${events.data ? ` (${total})` : ''}`}
      action={
        <div className="filters">
          <button className="small" onClick={events.reload} disabled={events.loading}>
            새로 고침
          </button>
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
      {events.error ? (
        <ErrorText>기록을 읽지 못했습니다: {events.error}</ErrorText>
      ) : items.length === 0 ? (
        <Empty>{events.loading ? '불러오는 중…' : '기록이 없습니다'}</Empty>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>일어난 시각</th>
                <th>종류</th>
                <th>작업</th>
                <th>내용</th>
              </tr>
            </thead>
            <tbody>
              {items.map((e) => (
                <tr key={e.id}>
                  <td className="num">
                    {fmtIsoDay(e.occurred_at)}
                    {arrivedLate(e) && <div className="sub">받은 시각 {fmtIsoDay(e.received_at)}</div>}
                  </td>
                  <td>
                    <Badge tone={eventTone(e.type)}>{labelOf(ROBOT_EVENT_LABEL, e.type)}</Badge>
                  </td>
                  <td>
                    <TaskLink id={e.task_id} />
                  </td>
                  <td className="sub">{eventDetail(e)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Panel>
  )
}

export function RobotDetail({ id }: { id: string }) {
  const { state } = useControlContext()
  const robot = state.robots[id]
  const recent = useTasks({ size: 10 })
  if (!robot) return <Empty>로봇 {id}의 상태를 아직 받지 못했습니다</Empty>
  const since = sinceSeen(robot.last_seen_at)

  return (
    <div className="page">
      <div className="page-head">
        <h2 className="title">{robot.robot_id}</h2>
        <RobotBadge robot={robot} />
        <a href={href.teleop(robot.robot_id)} className="head-link">
          원격 조작
        </a>
      </div>

      <div className="cols-2-1">
        <CameraView robotId={robot.robot_id} />
        <div className="stack">
          <Panel title="상태">
            <dl>
              <dt>연결</dt>
              <dd className={robot.connected ? '' : 'text-danger'}>
                {robot.connected ? '연결됨' : '끊김'} · 마지막 수신 {fmtIso(robot.last_seen_at)}
                {since != null && since > 2 && ` (${since}초 전)`}
              </dd>
              <dt>모드</dt>
              <dd>
                <RobotBadge robot={robot} /> <code>{robot.mode ?? '-'}</code>
              </dd>
              <dt>지시</dt>
              <dd>
                {robot.order_id ? <code>{robot.order_id}</code> : '-'}
                {robot.order_state && ` · ${labelOf(ORDER_STATE_LABEL, robot.order_state)}`}
              </dd>
              <dt>단계</dt>
              <dd>{robot.step ? `${robot.step_seq}. ${STEP_TYPE_LABEL[robot.step]}` : '-'}</dd>
              <dt>위치</dt>
              <dd className="num">{robot.pose ? `x ${robot.pose.x.toFixed(2)} · y ${robot.pose.y.toFixed(2)} m` : '-'}</dd>
              <dt>방향</dt>
              <dd className="num">{robot.pose ? `${rad2deg(robot.pose.theta).toFixed(0)}°` : '-'}</dd>
              <dt>장착 비트</dt>
              <dd>{robot.bit_id ? `${robot.bit_id} (${labelOf(BIT_LABEL, robot.bit_id)})` : '-'}</dd>
              {robot.battery?.map((b) => (
                <BatteryRow key={b.pack} pack={b.pack} percent={b.percent} />
              ))}
            </dl>
          </Panel>
          <Panel title="오류">
            {robot.errors?.length ? (
              <ul className="plain">
                {robot.errors.map((e) => (
                  <li key={e.code} className={e.level === 'FATAL' ? 'text-danger' : ''}>
                    <code>{e.code}</code> {e.level} · {e.message}
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>오류가 없습니다</Empty>
            )}
          </Panel>
        </div>
      </div>

      <div className="cols-1-1">
        {robot.task_id ? (
          <CurrentTask id={robot.task_id} />
        ) : (
          <Panel title="현재 작업">
            <Empty>실행 중인 지시가 없습니다</Empty>
          </Panel>
        )}
        <Panel title="관절 (SO-ARM101)">
          <Joints data={state.telemetry[id]?.joints} />
        </Panel>
      </div>

      <div className="cols-1-1">
        <Panel title="위치">
          <MiniMap robots={Object.values(state.robots)} focus={robot.robot_id} />
        </Panel>
        <Panel title="이 로봇의 최근 작업" action={<a href={href.tasks}>전체 이력</a>}>
          {recent.error ? <ErrorText>{recent.error}</ErrorText> : <TaskTable tasks={(recent.data?.items ?? []).filter((t) => t.robot_id === id)} />}
        </Panel>
      </div>

      <RobotEvents id={robot.robot_id} />
    </div>
  )
}
