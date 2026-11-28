// 사람이 남기는 기록: 결과 확인(API 4.8, FR-19)과 점검 요청 처리(5.2, FR-04). 둘 다 작업 상태는 바꾸지 않는다.
import { useState } from 'react'
import { ApiError } from './api/http'
import type { TaskDetail } from './api/types'
import { useControlContext } from './control/useControl'

/** 백엔드가 note 를 500자까지 받는다 (4.8) */
const NOTE_MAX = 500

function useSubmit() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const run = async (f: () => Promise<TaskDetail>, done?: () => void) => {
    setBusy(true)
    setError(undefined)
    try {
      await f()
      done?.()
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.detail : String(e))
    } finally {
      setBusy(false)
    }
  }
  return { busy, error, run }
}

/** 결과는 task.updated 로 돌아오므로 화면은 따로 갱신하지 않는다 */
export function ReviewForm({ taskId, onDone }: { taskId: number; onDone?: () => void }) {
  const { source } = useControlContext()
  const [note, setNote] = useState('')
  const { busy, error, run } = useSubmit()
  const submit = (passed: boolean) => run(() => source.reviewTask(taskId, { passed, note: note.trim() || undefined }), onDone)
  return (
    <div className="form">
      <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={NOTE_MAX} rows={2} placeholder="확인 내용 (선택, 500자까지)" aria-label="확인 내용" />
      <div className="form-actions">
        <button className="ok" disabled={busy} onClick={() => submit(true)}>
          합격
        </button>
        <button className="warn" disabled={busy} onClick={() => submit(false)}>
          불합격
        </button>
      </div>
      {error && <p className="sub text-danger">{error}</p>}
    </div>
  )
}

export function ResolveForm({ taskId, onDone }: { taskId: number; onDone?: () => void }) {
  const { source } = useControlContext()
  const [note, setNote] = useState('')
  const { busy, error, run } = useSubmit()
  return (
    <div className="form">
      <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={NOTE_MAX} rows={2} placeholder="처리 내용 (선택, 500자까지)" aria-label="처리 내용" />
      <div className="form-actions">
        <button className="warn" disabled={busy} onClick={() => run(() => source.resolveInspection(taskId, { note: note.trim() || undefined }), onDone)}>
          점검 처리 완료
        </button>
      </div>
      {error && <p className="sub text-danger">{error}</p>}
    </div>
  )
}
