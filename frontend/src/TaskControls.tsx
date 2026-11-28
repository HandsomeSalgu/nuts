// 관제 화면의 작업 중단·재개·종료 버튼 (FR-23, API 4.5~4.7, -116).
// 버튼은 백엔드 API 를 부르기만 한다. 작업 상태를 바꾸고 로봇에 pause·resume·cancel 을 보내는 것은 서버이고,
// 화면은 task.updated 와 operator_action.updated 로 결과를 안다 (task-state.md).
import { useState } from 'react'
import { ApiError } from './api/http'
import type { OperatorAction, OperatorActionResponse, OperatorActionUpdated, TaskStatus } from './api/types'
import { useControlContext } from './control/useControl'
import { abortElsewhere, buttonsFor, lastActionOf, resumeWaiting } from './control/taskControls'
import { OPERATOR_ACTION_LABEL, OPERATOR_RESULT_LABEL } from './labels'
import { href } from './router'

const BUTTON_LABEL: Record<OperatorAction, string> = { STOP: '작업 중단', RESUME: '재개', ABORT: '종료' }

const message = (e: unknown) => (e instanceof ApiError ? e.problem.detail : e instanceof Error ? e.message : String(e))

/** 마지막 조작과 로봇 응답. 서버가 스스로 보낸 pause 는 따로 적는다 (4.5 "서버가 보내는 pause") */
function LastAction({ action }: { action: OperatorActionUpdated }) {
  const who = action.source === 'SERVER' ? '서버 자동 ' : ''
  return (
    <p className="controls-status">
      마지막 조작: {who}
      {OPERATOR_ACTION_LABEL[action.action]} · {OPERATOR_RESULT_LABEL[action.result]}
      {action.reject_reason && ` (${action.reject_reason})`}
    </p>
  )
}

/**
 * 작업 조작 버튼. 대시보드·작업 목록·로봇 상세는 중단·재개만, 작업 상세는 종료까지 둔다 (allowAbort).
 * 중단은 한 번에 눌리게 확인을 묻지 않고, 되돌릴 수 없는 종료만 화면 안에서 한 번 더 확인한다.
 */
export function TaskControls({ taskId, status, allowAbort = false }: { taskId: number; status: TaskStatus; allowAbort?: boolean }) {
  const { state, source } = useControlContext()
  const [busy, setBusy] = useState<OperatorAction | null>(null)
  const [error, setError] = useState<string>()
  const [sent, setSent] = useState<OperatorActionResponse | null>(null)
  const [confirmAbort, setConfirmAbort] = useState(false)

  const buttons = buttonsFor(status, allowAbort)
  const waiting = resumeWaiting(sent, state.operatorActions, status)
  const last = lastActionOf(state.operatorActions, taskId)
  if (!buttons.length && !abortElsewhere(status, allowAbort) && !last) return null

  const run = async (action: OperatorAction) => {
    setBusy(action)
    setError(undefined)
    try {
      if (action === 'STOP') setSent(await source.stopTask(taskId))
      else if (action === 'RESUME') setSent(await source.resumeTask(taskId))
      else {
        await source.abortTask(taskId)
        setConfirmAbort(false)
      }
    } catch (e) {
      setError(message(e))
    } finally {
      setBusy(null)
    }
  }

  const locked = busy !== null || waiting

  return (
    <div className="controls">
      {buttons.length > 0 && (
        <div className="controls-row">
          {buttons.map((b) =>
            b === 'ABORT' ? (
              <button key={b} className="abort" disabled={locked || confirmAbort} onClick={() => setConfirmAbort(true)}>
                {BUTTON_LABEL[b]}
              </button>
            ) : (
              <button key={b} className={b === 'STOP' ? 'stop' : 'resume'} disabled={locked} onClick={() => run(b)}>
                {busy === b ? `${BUTTON_LABEL[b]} 요청 중…` : BUTTON_LABEL[b]}
              </button>
            ),
          )}
        </div>
      )}
      {confirmAbort && buttons.includes('ABORT') && (
        <div className="controls-confirm" role="alertdialog" aria-label="작업 종료 확인">
          <p>
            작업 {taskId}을(를) 종료합니다. <strong>되돌릴 수 없습니다.</strong> 로봇은 설비 앞에 남고 사람이 현장에서 옮깁니다.
          </p>
          <div className="controls-row">
            <button className="stop" disabled={busy !== null} onClick={() => run('ABORT')}>
              {busy === 'ABORT' ? '종료 요청 중…' : '종료 확인'}
            </button>
            <button disabled={busy !== null} onClick={() => setConfirmAbort(false)}>
              취소
            </button>
          </div>
        </div>
      )}
      {waiting && <p className="controls-status">재개 요청을 보냈습니다. 로봇 응답을 기다리는 중입니다 (최대 5초)</p>}
      {!waiting && last && <LastAction action={last} />}
      {abortElsewhere(status, allowAbort) && (
        <p className="controls-status">
          종료는 <a href={href.task(taskId)}>작업 {taskId} 상세</a>에서 합니다
        </p>
      )}
      {error && <p className="controls-status text-danger">{error}</p>}
    </div>
  )
}
