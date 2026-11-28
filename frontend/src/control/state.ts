// 관제 화면의 실시간 상태. 연결 직후 HTTP 로 다시 읽은 값(snapshot)에 WebSocket 메시지를 덮어쓴다 (API 10.1).
// 값은 API 모양 그대로 둔다. 화면에 맞게 바꾸는 것은 화면 쪽에서 한다.
import type { LinkStatus } from '../api/source'
import type {
  AnomalyEvent,
  ControlMessage,
  EquipmentSummary,
  EquipmentVibration,
  Iso,
  OperatorActionUpdated,
  RobotStatus,
  RobotTelemetry,
  TaskSummary,
  TelemetryKind,
} from '../api/types'
import { isFinished } from '../api/types'

export type SyncTarget = 'robots' | 'equipment' | 'tasks'

export interface ControlState {
  link: LinkStatus
  /** 마지막으로 받은 메시지의 서버 시각. 끊겼을 때 '마지막 갱신'으로 보여 준다 (NFR-06 ⑤) */
  lastMessageAt: Iso | null
  /** 연결 뒤 다시 읽기를 마쳤는지 */
  synced: boolean
  /** 다시 읽지 못한 것과 이유. 화면은 그 부분에 오류를 보여 준다 */
  syncErrors: Partial<Record<SyncTarget, string>>
  robots: Record<string, RobotStatus>
  /** 로봇·종류마다 가장 최근 값 */
  telemetry: Record<string, Partial<Record<TelemetryKind, RobotTelemetry['data']>>>
  /** 진행 중인 작업과, 연결된 뒤 바뀐 작업 */
  tasks: Record<number, TaskSummary>
  equipment: Record<string, EquipmentSummary>
  /** 설비마다 마지막으로 받은 equipment.vibration. 진동 그래프가 이것이 바뀔 때 점을 이어 붙인다 (-114) */
  vibration: Record<string, EquipmentVibration>
  /** 중단·재개·종료 결과 (-98) */
  operatorActions: Record<number, OperatorActionUpdated>
  /** 연결된 뒤 마지막으로 받은 이상 이벤트 (anomaly.created). 목록은 이것이 바뀌면 HTTP 로 다시 읽는다 */
  lastAnomaly: AnomalyEvent | null
}

export type ControlAction =
  | { type: 'link'; status: LinkStatus }
  | { type: 'message'; message: ControlMessage }
  | {
      type: 'snapshot'
      robots?: RobotStatus[]
      equipment?: EquipmentSummary[]
      /** 진행 중인 작업 (status=PENDING,RUNNING,HALTED) */
      tasks?: TaskSummary[]
      errors: Partial<Record<SyncTarget, string>>
    }

export const initialControlState = (): ControlState => ({
  link: 'connecting',
  lastMessageAt: null,
  synced: false,
  syncErrors: {},
  robots: {},
  telemetry: {},
  tasks: {},
  equipment: {},
  vibration: {},
  operatorActions: {},
  lastAnomaly: null,
})

const byKey = <T>(items: T[], key: (t: T) => string | number) =>
  Object.fromEntries(items.map((t) => [key(t), t])) as Record<string | number, T>

/** 설비 카드의 open_task 를 작업 변화에 맞춘다 (6.1) */
function withOpenTask(equipment: ControlState['equipment'], t: TaskSummary): ControlState['equipment'] {
  const eq = equipment[t.equipment_id]
  if (!eq) return equipment
  const open_task = !isFinished(t.status)
    ? { id: t.id, status: t.status }
    : eq.open_task?.id === t.id
      ? null
      : eq.open_task
  return open_task === eq.open_task ? equipment : { ...equipment, [eq.id]: { ...eq, open_task } }
}

function applyMessage(s: ControlState, m: ControlMessage): ControlState {
  const next = { ...s, lastMessageAt: m.ts }
  switch (m.type) {
    case 'hello':
      return next
    case 'robot.status':
      return { ...next, robots: { ...s.robots, [m.payload.robot_id]: m.payload } }
    case 'robot.link': {
      const { robot_id, connected, last_seen_at } = m.payload
      const prev = s.robots[robot_id]
      if (!prev) return next
      return { ...next, robots: { ...s.robots, [robot_id]: { ...prev, connected, last_seen_at } } }
    }
    case 'robot.telemetry': {
      const { robot_id, kind, data } = m.payload
      return { ...next, telemetry: { ...s.telemetry, [robot_id]: { ...s.telemetry[robot_id], [kind]: data } } }
    }
    case 'task.updated':
      // 같은 내용이 두 번 올 수 있지만 덮어쓰기라 상관없다 (10.2)
      return {
        ...next,
        tasks: { ...s.tasks, [m.payload.id]: m.payload },
        equipment: withOpenTask(s.equipment, m.payload),
      }
    case 'operator_action.updated':
      return { ...next, operatorActions: { ...s.operatorActions, [m.payload.operator_action_id]: m.payload } }
    case 'equipment.vibration': {
      const { equipment_id, level, measured_at } = m.payload
      const eq = s.equipment[equipment_id]
      const vibration = { ...s.vibration, [equipment_id]: m.payload }
      if (!eq) return { ...next, vibration }
      return { ...next, vibration, equipment: { ...s.equipment, [equipment_id]: { ...eq, vibration: { level, measured_at } } } }
    }
    case 'anomaly.created':
      return { ...next, lastAnomaly: m.payload }
  }
}

export function controlReducer(s: ControlState, a: ControlAction): ControlState {
  switch (a.type) {
    case 'link':
      // 끊기면 다시 연결해 hello 를 받고 다시 읽을 때까지 synced 가 아니다
      return { ...s, link: a.status, synced: a.status === 'open' ? s.synced : false }
    case 'message':
      return applyMessage(s, a.message)
    case 'snapshot': {
      // 진행 중인 작업은 다시 읽은 것으로 바꾼다. 끊긴 동안 끝난 작업은 목록에서 빠진다 (화면 이력은 API 로 읽는다)
      const finished = Object.values(s.tasks).filter((t) => isFinished(t.status))
      return {
        ...s,
        synced: true,
        syncErrors: a.errors,
        robots: a.robots ? { ...s.robots, ...byKey(a.robots, (r) => r.robot_id) } : s.robots,
        equipment: a.equipment ? byKey(a.equipment, (e) => e.id) : s.equipment,
        tasks: a.tasks ? { ...byKey(finished, (t) => t.id), ...byKey(a.tasks, (t) => t.id) } : s.tasks,
      }
    }
  }
}
