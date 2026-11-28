import { lazy, Suspense } from 'react'
import { Empty, ErrorText, Panel, TaskBadge, TaskTable, VibrationBadge } from '../components'
import { useTasks } from '../control/queries'
import { useControlContext } from '../control/useControl'
import { fmtIso, vibrationCallout } from '../labels'
import { href } from '../router'

// 설비 목록·상세 (API 6.1, 6.2)와 진동 그래프 (6.5, -114). 진동 주의·경고는 카드 왼쪽 띠로도 보여 준다.

// 그래프 라이브러리(Recharts)가 커서 설비 상세를 열 때만 불러온다. 첫 화면 묶음을 키우지 않는다
const VibrationPanel = lazy(() => import('../VibrationChart').then((m) => ({ default: m.VibrationPanel })))

export function EquipmentList() {
  const { state } = useControlContext()
  const equipment = Object.values(state.equipment)
  if (state.syncErrors.equipment) {
    return (
      <div className="page">
        <ErrorText>설비 목록을 읽지 못했습니다: {state.syncErrors.equipment}</ErrorText>
      </div>
    )
  }
  return (
    <div className="page">
      {equipment.length === 0 && <Empty>등록된 설비가 없습니다</Empty>}
      <div className="cards">
        {equipment.map((e) => (
          <a key={e.id} href={href.equipment(e.id)} className={`card ${vibrationCallout(e.vibration?.level)}`}>
            <div className="panel-head">
              <strong>
                {e.id} · {e.name}
              </strong>
              {e.open_task && <TaskBadge status={e.open_task.status} />}
            </div>
            <dl>
              <dt>위치</dt>
              <dd>{e.location ?? '-'}</dd>
              <dt>진동</dt>
              <dd>{e.vibration ? <VibrationBadge level={e.vibration.level} /> : '-'}</dd>
              <dt>진행 중 작업</dt>
              <dd>{e.open_task ? `작업 ${e.open_task.id}` : '-'}</dd>
            </dl>
          </a>
        ))}
      </div>
    </div>
  )
}

export function EquipmentDetail({ id }: { id: string }) {
  const { state } = useControlContext()
  const eq = state.equipment[id]
  const tasks = useTasks({ equipment_id: id, size: 20 })

  return (
    <div className="page">
      <div className="page-head">
        <h2 className="title">
          {id}
          {eq && ` · ${eq.name}`}
        </h2>
        {eq?.open_task && <TaskBadge status={eq.open_task.status} />}
      </div>

      <div className="cols-2-1">
        <Suspense
          fallback={
            <Panel title="진동">
              <Empty>그래프를 불러오는 중입니다</Empty>
            </Panel>
          }
        >
          <VibrationPanel key={id} equipmentId={id} />
        </Suspense>
        <Panel title="정보" className={vibrationCallout(eq?.vibration?.level)}>
          {state.syncErrors.equipment ? (
            <ErrorText>설비 정보를 읽지 못했습니다: {state.syncErrors.equipment}</ErrorText>
          ) : !eq ? (
            <Empty>설비 {id}을(를) 찾을 수 없습니다</Empty>
          ) : (
            <dl>
              <dt>위치</dt>
              <dd>{eq.location ?? '-'}</dd>
              <dt>사용</dt>
              <dd>{eq.active ? '사용 중' : '사용 안 함'}</dd>
              <dt>진동 단계</dt>
              <dd>{eq.vibration ? <VibrationBadge level={eq.vibration.level} /> : '-'}</dd>
              <dt>측정 시각</dt>
              <dd className="num">{fmtIso(eq.vibration?.measured_at)}</dd>
              <dt>진행 중 작업</dt>
              <dd>{eq.open_task ? <a href={href.task(eq.open_task.id)}>작업 {eq.open_task.id}</a> : '-'}</dd>
            </dl>
          )}
        </Panel>
      </div>

      <Panel title="작업 이력">{tasks.error ? <ErrorText>{tasks.error}</ErrorText> : <TaskTable tasks={tasks.data?.items ?? []} />}</Panel>
    </div>
  )
}
