import { ROBOT_IDS } from '../api/source'
import { isFinished } from '../api/types'
import { Empty, EquipmentLink, ErrorText, MiniMap, Panel, RobotBadge, StepList, TaskBadge, TaskTable, TaskTags, VibrationBadge } from '../components'
import { useTask, useTasks } from '../control/queries'
import { useControlContext } from '../control/useControl'
import { BIT_LABEL, STEP_TYPE_LABEL, fmtIso, labelOf } from '../labels'
import { href } from '../router'
import { TaskControls } from '../TaskControls'
import { CameraView } from '../CameraView'

function ActiveTask({ id }: { id: number }) {
  const { data, error } = useTask(id)
  const { state } = useControlContext()
  const summary = state.tasks[id]
  return (
    <Panel
      title={
        <a href={href.task(id)}>
          작업 {id} · {summary.robot_id}
        </a>
      }
      action={<TaskBadge status={summary.status} />}
    >
      <p className="meta tags">
        <EquipmentLink id={summary.equipment_id} />
        {summary.current_step && ` · 현재 ${STEP_TYPE_LABEL[summary.current_step]}`}
        <TaskTags task={summary} />
      </p>
      {error && <ErrorText>{error}</ErrorText>}
      {data && <StepList task={data.task} />}
      <TaskControls taskId={id} status={summary.status} />
    </Panel>
  )
}

export default function Dashboard() {
  const { state } = useControlContext()
  const robots = ROBOT_IDS.map((id) => state.robots[id]).filter(Boolean)
  const active = Object.values(state.tasks)
    .filter((t) => !isFinished(t.status))
    .sort((a, b) => b.id - a.id)
  const equipment = Object.values(state.equipment)
  const inspections = useTasks({ status: ['ESCALATED'], inspection: 'OPEN', size: 1 })
  const reviews = useTasks({ review: 'PENDING', size: 1 })
  const recent = useTasks({ size: 8 })
  const halted = active.filter((t) => t.status === 'HALTED').length
  const vibrating = equipment.filter((e) => e.vibration?.level === 'WARNING' || e.vibration?.level === 'CRITICAL').length

  const kpis = [
    { label: '로봇 연결', value: `${robots.filter((r) => r.connected).length} / ${ROBOT_IDS.length}`, link: href.robots, warn: robots.some((r) => !r.connected) },
    { label: '진행 중 작업', value: active.length, link: href.tasks },
    { label: '진동 주의·경고', value: vibrating, link: href.equipmentList, warn: vibrating > 0 },
    { label: '멈춘 작업', value: halted, link: href.inspections, warn: halted > 0 },
    { label: '점검 요청 (처리 전)', value: inspections.data?.total ?? '-', link: href.inspections, warn: !!inspections.data?.total },
    { label: '결과 확인 전', value: reviews.data?.total ?? '-', link: href.inspections, warn: !!reviews.data?.total },
  ]

  return (
    <div className="page">
      <div className="kpis">
        {kpis.map((k) => (
          <a key={k.label} href={k.link} className={`kpi ${k.warn ? 'kpi-warn' : ''}`}>
            <span className="kpi-label">{k.label}</span>
            <span className="kpi-value">{k.value}</span>
          </a>
        ))}
      </div>

      <div className="cols-2-1">
        <CameraView robotId={ROBOT_IDS[0]} />
        <div className="stack">
          {active.length === 0 && (
            <Panel title="진행 중인 작업">
              <p className="sub">진행 중인 작업이 없습니다</p>
            </Panel>
          )}
          {active.map((t) => (
            <ActiveTask key={t.id} id={t.id} />
          ))}
        </div>
      </div>

      <div className="cols-1-1">
        <Panel title="로봇" action={<a href={href.robots}>로봇 전체</a>}>
          <MiniMap robots={robots} />
          {robots.length === 0 && <Empty>로봇 상태를 아직 받지 못했습니다</Empty>}
          {robots.map((r) => (
            <dl key={r.robot_id}>
              <dt>
                <a href={href.robot(r.robot_id)}>{r.robot_id}</a>
              </dt>
              <dd className="tags">
                <RobotBadge robot={r} />
                {r.step && <span>{STEP_TYPE_LABEL[r.step]}</span>}
                {r.bit_id && <span className="sub">비트 {labelOf(BIT_LABEL, r.bit_id)}</span>}
                <span className="sub">마지막 수신 {fmtIso(r.last_seen_at)}</span>
              </dd>
            </dl>
          ))}
        </Panel>
        <Panel title="설비" action={<a href={href.equipmentList}>설비 전체</a>}>
          {state.syncErrors.equipment ? (
            <ErrorText>설비 목록을 읽지 못했습니다: {state.syncErrors.equipment}</ErrorText>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>이름</th>
                    <th>진동</th>
                    <th>진행 중 작업</th>
                  </tr>
                </thead>
                <tbody>
                  {equipment.map((e) => (
                    <tr key={e.id}>
                      <td>
                        <a href={href.equipment(e.id)}>{e.id}</a>
                      </td>
                      <td>{e.name}</td>
                      <td>{e.vibration ? <VibrationBadge level={e.vibration.level} /> : '-'}</td>
                      <td>{e.open_task ? <a href={href.task(e.open_task.id)}>작업 {e.open_task.id}</a> : '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>

      <Panel title="최근 작업" action={<a href={href.tasks}>작업 전체</a>}>
        {recent.error ? <ErrorText>{recent.error}</ErrorText> : <TaskTable tasks={recent.data?.items ?? []} />}
      </Panel>
    </div>
  )
}
