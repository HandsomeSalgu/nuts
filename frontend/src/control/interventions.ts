// 서버 밖 개입 기록(API 4.9)을 화면에 보일 글로 바꾼다. 화면은 보기만 한다 (입력은 4.9 대로 화면에 두지 않는다).
import type { Intervention, TaskStep } from '../api/types'
import { INTERVENTION_TYPE_LABEL, STEP_TYPE_LABEL, labelOf } from '../labels'

/** 개입이 일어난 때: 작업 시작 전, 단계 안(단계 번호와 이름), 작업 끝난 뒤. 모르는 값은 그대로 보여 준다 */
export function interventionWhen(i: Pick<Intervention, 'phase' | 'step_seq'>, steps: Pick<TaskStep, 'seq' | 'step'>[]) {
  if (i.phase === 'BEFORE') return '작업 시작 전'
  if (i.phase === 'AFTER') return '작업 끝난 뒤'
  if (i.phase !== 'STEP') return i.phase
  if (i.step_seq == null) return '단계 안'
  const step = steps.find((s) => s.seq === i.step_seq)
  return step ? `단계 ${i.step_seq} ${STEP_TYPE_LABEL[step.step]}` : `단계 ${i.step_seq}`
}

/** 무엇을 했는지 (4.9 type) */
export const interventionWhat = (i: Pick<Intervention, 'type'>) => labelOf(INTERVENTION_TYPE_LABEL, i.type)
