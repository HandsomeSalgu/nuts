import type * as Api from './api/types'

export const fmtTime = (d: Date) => d.toLocaleTimeString('ko-KR', { hour12: false })

export function fmtDuration(ms: number) {
  const s = Math.max(0, Math.round(ms / 1000))
  const m = Math.floor(s / 60)
  return m > 0 ? `${m}분 ${s % 60}초` : `${s}초`
}

export const rad2deg = (r: number) => (r * 180) / Math.PI

// ---- API 값 목록(api/types.ts)의 표시 이름. 근거는 통신 규격 v0.2 5장 ----

export const TASK_STATUS_LABEL: Record<Api.TaskStatus, string> = {
  PENDING: '대기',
  RUNNING: '진행 중',
  HALTED: '중단',
  COMPLETED: '완료',
  ABORTED: '종료',
  DISMISSED: '오경보',
  ESCALATED: '점검 요청',
}

export const ORDER_TYPE_LABEL: Record<Api.OrderType, string> = {
  INSPECTION: '점검',
  MAINTENANCE: '정비',
  RETURN: '복귀',
}

export const ORDER_STATUS_LABEL: Record<Api.OrderStatus, string> = {
  SENT: '보냄',
  ACCEPTED: '수락',
  REJECTED: '거절',
  NO_RESPONSE: '응답 없음',
  COMPLETED: '완료',
  FAILED: '실패',
  CANCELLED: '취소',
  LOST: '유실',
}

export const STEP_TYPE_LABEL: Record<Api.StepType, string> = {
  NAVIGATE: '이동',
  DOCK: '도킹',
  CHECK_BOLT: '볼트 확인',
  CHANGE_BIT: '비트 교체',
  FASTEN: '체결',
  UNDOCK: '언도킹',
}

export const STEP_STATUS_LABEL: Record<Api.StepStatus, string> = {
  PENDING: '대기',
  RUNNING: '진행 중',
  SUCCEEDED: '성공',
  FAILED: '실패',
}

export const VERDICT_LABEL: Record<Api.InspectionVerdict, string> = {
  LOOSE: '풀림',
  NO_ISSUE: '이상 없음',
  UNDETERMINED: '판정 불가',
}

export const TORQUE_MARK_LABEL: Record<Api.TorqueMark, string> = {
  ALIGNED: '마킹 일치',
  MISALIGNED: '마킹 어긋남',
  NOT_VISIBLE: '마킹 안 보임',
}

export const ROBOT_VERDICT_LABEL: Record<Api.RobotVerdict, string> = {
  OK: '이상 없음',
  LOOSE_SUSPECTED: '풀림 의심',
  UNKNOWN: '판정 불가',
}

export const FASTEN_RESULT_LABEL: Record<Api.FastenResult, string> = { OK: '정상', NG: '불량' }

export const FAILURE_CODE_LABEL: Record<Api.FailureCode, string> = {
  NAV_FAILED: '이동 실패',
  DOCK_FAILED: '도킹 실패',
  UNDOCK_FAILED: '언도킹 실패',
  BIT_CHANGE_FAILED: '비트 교체 실패',
  INSPECT_FAILED: '볼트 확인 실패',
  FASTEN_FAILED: '체결 실패',
  NG_EQUIPMENT_RUNNING: '설비 가동 중',
  DEVICE_FAULT: '장치 고장',
  INTERNAL_ERROR: '내부 오류',
  ORDER_REJECTED: '지시 거절',
  NO_RESPONSE: '응답 없음',
  BOLT_CHECK_FAILED: '정비 뒤 확인 실패',
  STOP_REQUESTED: '운영자 중단',
  LINK_LOST: '통신 끊김',
  ROBOT_STOP: '로봇 정지',
  EQUIPMENT_FAULT: '설비 정지·재가동 실패',
  BASELINE_NOT_RECOVERED: '진동 기준선 미복귀',
}

export const ROBOT_MODE_LABEL: Record<Api.RobotMode, string> = {
  BOOT: '켜는 중',
  IDLE: '대기',
  AUTO: '작업 중',
  PAUSED: '일시정지',
  TELEOP: '원격 조작',
  FAULT: '고장',
  STOP: '정지',
}

export const ORDER_STATE_LABEL: Record<Api.OrderState, string> = {
  ACCEPTED: '수락',
  RUNNING: '실행 중',
  PAUSED: '일시정지',
  COMPLETED: '완료',
  FAILED: '실패',
  CANCELLED: '취소',
}

/** 연결·정지 기록 종류 (API 8.3). 모르는 값은 그대로 보여 준다 */
export const ROBOT_EVENT_LABEL: Record<Api.RobotEventType, string> = {
  CONNECTED: '연결됨',
  DISCONNECTED: '연결 끊김',
  LINK_LOST: '통신 끊김으로 작업 멈춤',
  STOP_ENTERED: '정지 진입',
  STOP_CLEARED: '정지 해제',
  FAULT: '고장',
}

/** 서버 밖 개입 종류 (API 4.9). 모르는 값은 그대로 보여 준다 */
export const INTERVENTION_TYPE_LABEL: Record<Api.InterventionType, string> = {
  ROBOT_MOVED: '로봇을 손으로 옮김',
  TOOL_FITTED: '비트·공구를 끼워 줌',
  EQUIPMENT_OPERATED: '설비를 손으로 조작함',
  FASTENER_TOUCHED: '너트·볼트를 손으로 만짐',
  OTHER: '기타',
}

/** 비트 (통신 규격 5.6). 원본은 HW 비트 표라 모르는 값은 ID 그대로 보여 준다 */
export const BIT_LABEL: Record<string, string> = {
  HEX3: '육각 3mm',
  SKT7: '7mm 소켓',
  PH2: '십자 2번',
  SKT8: '8mm 소켓',
}

// ---- 운영자 조작 (API 4.4~4.7, -98) ----

export const OPERATOR_ACTION_LABEL: Record<Api.OperatorAction, string> = {
  STOP: '중단',
  RESUME: '재개',
  ABORT: '종료',
}

/** 로봇이 즉시 명령에 어떻게 답했는지 (4.5~4.7) */
export const OPERATOR_RESULT_LABEL: Record<Api.OperatorActionResult, string> = {
  PENDING: '로봇 응답 대기',
  ACCEPTED: '로봇 수락',
  REJECTED: '로봇 거부',
  NO_ACK: '로봇 응답 없음',
  NOT_SENT: '보낼 명령 없음',
}

// ---- 설비·이상 이벤트 (API 6장, 7장) ----

export const VIBRATION_LEVEL_LABEL: Record<Api.VibrationLevel, string> = {
  NORMAL: '정상',
  WARNING: '주의',
  CRITICAL: '경고',
}

/** 진동 단계에 따른 카드·패널 왼쪽 띠 (-114). 주의는 주황, 경고는 빨강, 그 밖은 없음 */
export const vibrationCallout = (level: Api.VibrationLevel | null | undefined) =>
  level === 'CRITICAL' ? 'callout-danger' : level === 'WARNING' ? 'callout-warn' : ''

export const ANOMALY_DISPOSITION_LABEL: Record<Api.AnomalyDisposition, string> = {
  TASK_CREATED: '작업 생성',
  EQUIPMENT_BUSY: '설비 작업 중이라 생략',
  NO_TASK: '작업 만들지 않음',
  SUPPRESSED: '같은 이상 구간이라 생략',
}

export const MEASUREMENT_SOURCE_LABEL: Record<Api.MeasurementSource, string> = {
  REAL: '실측',
  MOCK: '모의',
  SIM: '시뮬레이션',
}

/** GitLab 로그인 실패 이유 (API 9.1). 모르는 값은 그대로 보여 준다 */
export const LOGIN_ERROR_LABEL: Record<Api.LoginError, string> = {
  NOT_REGISTERED: '등록되지 않은 GitLab 계정입니다. 관리자에게 계정 등록을 요청하세요.',
  ACCOUNT_DISABLED: '사용이 중지된 계정입니다. 관리자에게 문의하세요.',
  GITLAB_ERROR: 'GitLab 로그인을 마치지 못했습니다. 다시 시도하세요.',
}

/** 값 목록에 없는 값(로봇이 늘린 mode 등)은 원래 값을 그대로 보여 준다 */
export const labelOf = (labels: Record<string, string>, value: string | null | undefined) =>
  value == null ? '-' : (labels[value] ?? value)

/** API 시각(ISO-8601 + KST)을 화면 시각으로. 없으면 '-' */
export const fmtIso = (iso: string | null | undefined) => (iso ? fmtTime(new Date(iso)) : '-')

/** 오늘이면 시각만, 아니면 날짜를 붙인다 (예: 11/05 11시 11분 9초). 며칠에 걸친 목록용 */
export function fmtIsoDay(iso: string | null | undefined) {
  if (!iso) return '-'
  const d = new Date(iso)
  const today = new Date().toDateString() === d.toDateString()
  return today ? fmtTime(d) : `${d.getMonth() + 1}/${String(d.getDate()).padStart(2, '0')} ${fmtTime(d)}`
}

/** 두 API 시각 사이. 끝이 없으면 지금까지 */
export const isoDuration = (from: string, to?: string | null) =>
  fmtDuration((to ? Date.parse(to) : Date.now()) - Date.parse(from))
