import { ROBOT_IDS } from '../api/source'
import { AnomalyTable, Empty, ErrorText, Panel, RobotLink, TaskLink, TaskTags } from '../components'
import { useAnomalyEvents, useTasks } from '../control/queries'
import { useControlContext } from '../control/useControl'
import { ResolveForm, ReviewForm } from '../forms'
import { STEP_TYPE_LABEL, fmtIso } from '../labels'

/**
 * 사람이 봐야 하는 것: 멈춘 작업, 점검 요청(FR-04), 결과 확인(FR-19), 로봇 연결 끊김, 최근 이상 이벤트(FR-02).
 * 따로 저장된 알림은 없다. 작업 상태·로봇 연결·이상 이벤트에서 모은다 (API 5장, 7.2, 10.2).
 */
/** 최근 이상 이벤트를 몇 개 보일지 */
const ANOMALY_COUNT = 10

export default function Inspections() {
  const { state } = useControlContext()
  const halted = Object.values(state.tasks).filter((t) => t.status === 'HALTED')
  const offline = ROBOT_IDS.map((id) => state.robots[id]).filter((r) => r && !r.connected)
  const inspections = useTasks({ status: ['ESCALATED'], inspection: 'OPEN', size: 100 })
  const reviews = useTasks({ review: 'PENDING', size: 100 })
  const anomalies = useAnomalyEvents({ size: ANOMALY_COUNT })

  return (
    <div className="page">
      {offline.length > 0 && (
        <Panel title="로봇 연결 끊김" className="callout-danger">
          <ul className="plain">
            {offline.map((r) => (
              <li key={r.robot_id}>
                <RobotLink id={r.robot_id} /> 마지막 수신 {fmtIso(r.last_seen_at)}
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <Panel title={`멈춘 작업 (${halted.length})`} className={halted.length ? 'callout-danger' : ''}>
        {halted.length === 0 ? (
          <Empty>멈춘 작업이 없습니다</Empty>
        ) : (
          <ul className="plain">
            {halted.map((t) => (
              <li key={t.id}>
                <TaskLink id={t.id} /> {t.current_step && STEP_TYPE_LABEL[t.current_step]} <TaskTags task={t} />
                <span className="sub">재개·종료는 -98·-116 구현 뒤</span>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel title={`점검 요청 · 처리 전 (${inspections.data?.total ?? '-'})`} className={inspections.data?.total ? 'callout-warn' : ''}>
        <p className="sub">현장 확인으로 판정하지 못한 이상입니다. 사람이 확인하고 처리 완료를 남깁니다 (FR-04).</p>
        {inspections.error && <ErrorText>{inspections.error}</ErrorText>}
        {inspections.data?.items.length === 0 && <Empty>처리할 점검 요청이 없습니다</Empty>}
        {inspections.data?.items.map((t) => (
          <div key={t.id} className="item">
            <div className="tags">
              <TaskLink id={t.id} />
              <span className="sub">
                {t.robot_id} · {t.equipment_id} · 끝남 {fmtIso(t.finished_at)}
              </span>
            </div>
            <ResolveForm taskId={t.id} onDone={inspections.reload} />
          </div>
        ))}
      </Panel>

      <Panel title={`결과 확인 전 (${reviews.data?.total ?? '-'})`}>
        <p className="sub">정비를 마친 작업입니다. 실물과 진동을 다시 보고 합격·불합격을 남깁니다 (FR-19).</p>
        {reviews.error && <ErrorText>{reviews.error}</ErrorText>}
        {reviews.data?.items.length === 0 && <Empty>확인할 작업이 없습니다</Empty>}
        {reviews.data?.items.map((t) => (
          <div key={t.id} className="item">
            <div className="tags">
              <TaskLink id={t.id} />
              <span className="sub">
                {t.robot_id} · {t.equipment_id} · 끝남 {fmtIso(t.finished_at)}
              </span>
            </div>
            <ReviewForm taskId={t.id} onDone={reviews.reload} />
          </div>
        ))}
      </Panel>

      <Panel title={`최근 이상 이벤트${anomalies.data ? ` (${anomalies.data.total})` : ''}`}>
        <p className="sub">
          설비 게이트웨이가 감지한 이상입니다. 경고 단계에서 작업을 만들고, 설비가 작업 중이거나 같은 이상 구간이면 만들지 않습니다
          (FR-02). 최근 {ANOMALY_COUNT}건만 보입니다.
        </p>
        {anomalies.error ? <ErrorText>{anomalies.error}</ErrorText> : <AnomalyTable events={anomalies.data?.items ?? []} />}
      </Panel>
    </div>
  )
}
