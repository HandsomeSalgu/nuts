import { describe, expect, it } from 'vitest'
import type { EquipmentSummary, RobotStatus } from '../api/types'
import { createCheck, equipmentOption } from './createTask'

const equipment = (over: Partial<EquipmentSummary> = {}): EquipmentSummary => ({
  id: 'eq-lin-01',
  name: '리드 스크류 이송축',
  location: 'A 구역',
  active: true,
  vibration: null,
  open_task: null,
  ...over,
})

const robot = (connected: boolean) => ({ robot_id: 'mm-01', connected }) as RobotStatus

describe('createCheck (API 4.1)', () => {
  it('설비를 고르지 않았으면 막는다', () => {
    expect(createCheck(undefined, [robot(true)]).blocked).toBeDefined()
  })

  it('끝나지 않은 작업이 있는 설비는 막고, 그 작업을 알려 준다 (EQUIPMENT_BUSY)', () => {
    const check = createCheck(equipment({ open_task: { id: 17, status: 'HALTED' } }), [robot(true)])
    expect(check.blocked).toContain('17')
    expect(check.openTaskId).toBe(17)
  })

  it('로봇이 연결돼 있고 설비가 비어 있으면 막지도 알리지도 않는다', () => {
    expect(createCheck(equipment(), [robot(true)])).toEqual({})
  })

  it('로봇이 끊겨 있으면 막지 않고 알리기만 한다', () => {
    const check = createCheck(equipment(), [robot(false)])
    expect(check.blocked).toBeUndefined()
    expect(check.warning).toBeDefined()
  })

  it('로봇 상태를 아직 받지 못했어도 끊긴 것으로 알린다', () => {
    expect(createCheck(equipment(), [undefined]).warning).toBeDefined()
  })

  it('설비가 바쁘면 로봇 경고보다 막는 이유가 먼저다', () => {
    const check = createCheck(equipment({ open_task: { id: 3, status: 'RUNNING' } }), [robot(false)])
    expect(check.blocked).toBeDefined()
    expect(check.warning).toBeUndefined()
  })
})

describe('equipmentOption', () => {
  it('ID 와 이름을 보여 준다', () => {
    expect(equipmentOption(equipment())).toBe('eq-lin-01 · 리드 스크류 이송축')
  })

  it('작업이 진행 중이면 표시한다', () => {
    expect(equipmentOption(equipment({ open_task: { id: 3, status: 'RUNNING' } }))).toContain('작업 진행 중')
  })
})
