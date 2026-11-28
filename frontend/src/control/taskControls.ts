// 관제 화면의 중단·재개·종료 버튼 규칙 (API 4.5~4.7, -116). 화면 없이 테스트할 수 있게 순수 함수로 둔다.
// 버튼은 백엔드 API 를 부를 뿐이고, 작업 상태를 바꾸고 로봇에 명령을 보내는 것은 서버다 (task-state.md).
import type { OperatorAction, OperatorActionResponse, OperatorActionUpdated, TaskStatus } from '../api/types'

/**
 * 작업 상태별로 보이는 버튼.
 * - RUNNING: 중단 (4.5, RUNNING 만 받는다)
 * - HALTED: 재개 (4.6) · 종료 (4.7)
 * - PENDING: 종료 (4.7, 시작 전 작업도 끝낼 수 있다)
 * 종료는 되돌릴 수 없어 멈춘 이유와 시도 기록이 보이는 작업 상세에서만 둔다 (allowAbort)
 */
export function buttonsFor(status: TaskStatus, allowAbort: boolean): OperatorAction[] {
  switch (status) {
    case 'RUNNING':
      return ['STOP']
    case 'HALTED':
      return allowAbort ? ['RESUME', 'ABORT'] : ['RESUME']
    case 'PENDING':
      return allowAbort ? ['ABORT'] : []
    default:
      return []
  }
}

/** 종료할 수 있는데 이 화면에는 종료 버튼이 없을 때, 작업 상세로 안내한다 */
export const abortElsewhere = (status: TaskStatus, allowAbort: boolean) =>
  !allowAbort && (status === 'PENDING' || status === 'HALTED')

/** 이 작업의 가장 최근 조작 결과 (operator_action.updated). 서버가 보낸 pause(source SERVER)도 포함한다 */
export function lastActionOf(actions: Record<number, OperatorActionUpdated>, taskId: number): OperatorActionUpdated | undefined {
  let last: OperatorActionUpdated | undefined
  for (const a of Object.values(actions)) {
    if (a.task_id === taskId && (!last || a.operator_action_id > last.operator_action_id)) last = a
  }
  return last
}

/**
 * 이 화면에서 보낸 재개 요청이 아직 로봇 응답을 기다리는지.
 * 기다리는 동안 작업은 HALTED 이지만 로봇은 움직이기 시작할 수 있어, 서버가 중단·재개를 막는다 (4.5, 4.6 RESUME_PENDING).
 */
export function resumeWaiting(
  sent: OperatorActionResponse | null,
  actions: Record<number, OperatorActionUpdated>,
  status: TaskStatus,
): boolean {
  if (!sent || sent.action !== 'RESUME' || sent.result !== 'PENDING' || status !== 'HALTED') return false
  const settled = actions[sent.operator_action_id]
  return !settled || settled.result === 'PENDING'
}
