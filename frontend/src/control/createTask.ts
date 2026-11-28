// 작업 직접 생성(API 4.1) 버튼의 판단. 서버가 막을 것을 화면에서 먼저 알려 주고, 눌러도 되는지 정한다.
import type { EquipmentSummary, RobotStatus } from '../api/types'

export interface CreateCheck {
  /** 만들 수 없는 이유. 있으면 버튼을 끈다 */
  blocked?: string
  /** 그 설비의 끝나지 않은 작업. 있으면 그 작업으로 가는 링크를 보여 준다 */
  openTaskId?: number
  /** 만들 수는 있지만 확인할 때 알릴 것 */
  warning?: string
}

/**
 * 고른 설비로 작업을 만들어도 되는지.
 * - 같은 설비에 끝나지 않은 작업이 있으면 서버가 409 EQUIPMENT_BUSY 로 막는다 (4.1)
 * - 로봇이 끊겨 있어도 서버는 만든다. 다만 점검 지시에 응답이 없어 작업이 멈추므로 미리 알린다
 */
export function createCheck(equipment: EquipmentSummary | undefined, robots: (RobotStatus | undefined)[]): CreateCheck {
  if (!equipment) return { blocked: '설비를 골라 주세요' }
  if (equipment.open_task) {
    return { blocked: `이 설비에 끝나지 않은 작업 ${equipment.open_task.id}이(가) 있습니다`, openTaskId: equipment.open_task.id }
  }
  if (!robots.some((r) => r?.connected)) {
    return { warning: '로봇 연결이 끊겨 있습니다. 지시에 응답이 없으면 작업이 바로 멈출 수 있습니다.' }
  }
  return {}
}

/** 설비 선택 칸에 보일 이름 */
export const equipmentOption = (e: EquipmentSummary) => `${e.id} · ${e.name}${e.open_task ? ' (작업 진행 중)' : ''}`
