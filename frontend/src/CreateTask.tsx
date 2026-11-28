// 작업 직접 생성 (API 4.1, 시연·시험용). 이상 감지를 기다리지 않고 점검 작업을 시작한다.
// 버튼은 백엔드 API 를 부르기만 한다. 작업을 만들고 로봇에 점검 지시를 보내는 것은 서버다 (task-state.md 11장).
import { useState } from 'react'
import { ROBOT_IDS } from './api/source'
import { Panel } from './components'
import { createCheck, equipmentOption } from './control/createTask'
import { errorMessage } from './control/queries'
import { useControlContext } from './control/useControl'
import { href } from './router'

/**
 * 설비를 고르고 한 번 더 확인한 뒤 만든다. 실제 로봇이 움직이므로 한 번에 눌리지 않게 한다.
 * 만들면 그 작업의 상세 화면으로 간다
 */
export function CreateTask() {
  const { state, source } = useControlContext()
  const list = Object.values(state.equipment)
  const [picked, setPicked] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()

  // 고르지 않았으면 첫 설비다. 설비가 하나뿐인 시연에서는 고를 일이 없다
  const equipment = list.find((e) => e.id === picked) ?? list[0]
  const check = createCheck(equipment, ROBOT_IDS.map((id) => state.robots[id]))

  const create = async () => {
    if (!equipment) return
    setBusy(true)
    setError(undefined)
    try {
      const task = await source.createTask({ equipment_id: equipment.id })
      setConfirm(false)
      window.location.hash = href.task(task.id)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Panel title="작업 만들기 (시연·시험용)">
      {list.length === 0 ? (
        <p className="meta">{state.syncErrors.equipment ? `설비 목록을 읽지 못했습니다: ${state.syncErrors.equipment}` : '등록된 설비가 없습니다'}</p>
      ) : (
        <>
          <div className="filters">
            <select
              value={equipment.id}
              disabled={confirm || busy}
              onChange={(e) => {
                setPicked(e.target.value)
                setError(undefined)
              }}
              aria-label="설비"
            >
              {list.map((e) => (
                <option key={e.id} value={e.id}>
                  {equipmentOption(e)}
                </option>
              ))}
            </select>
            <button className="ok" disabled={!!check.blocked || confirm || busy} onClick={() => setConfirm(true)}>
              작업 만들기
            </button>
            <span className="meta">
              {check.blocked ?? '이상 감지를 기다리지 않고 점검 작업을 시작합니다'}
              {check.openTaskId != null && (
                <>
                  {' · '}
                  <a href={href.task(check.openTaskId)}>작업 {check.openTaskId} 보기</a>
                </>
              )}
            </span>
          </div>
          {confirm && !check.blocked && (
            <div className="controls-confirm" role="alertdialog" aria-label="작업 만들기 확인">
              <p>
                설비 {equipment.id}의 점검 작업을 만듭니다. <strong>로봇이 바로 설비로 출발합니다.</strong> 로봇 주변에 사람이 없는지 확인해 주세요.
                {check.warning && <> {check.warning}</>}
              </p>
              <div className="controls-row">
                <button className="ok" disabled={busy} onClick={create}>
                  {busy ? '만드는 중…' : '만들기'}
                </button>
                <button disabled={busy} onClick={() => setConfirm(false)}>
                  취소
                </button>
              </div>
            </div>
          )}
          {error && <p className="controls-status text-danger">만들지 못했습니다: {error}</p>}
        </>
      )}
    </Panel>
  )
}
