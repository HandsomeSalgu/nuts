// 백엔드 API 응답 타입. 기준은 Docs/spec/api.md (v1.2)와 통신 규격 v0.2 5장 값 목록이다.
// 필드 이름은 응답 그대로 snake_case, 시각은 KST 오프셋이 붙은 ISO-8601 문자열이다 (API 2.2).
// 명세와 다르면 여기를 임의로 고치지 말고 명세부터 확인한다.

/** ISO-8601 + KST 오프셋. 예: 2026-10-21T10:40:42.950+09:00 */
export type Iso = string

// ---- 값 목록 (통신 규격 5장) ----

/** 작업 상태 (5.5) */
export type TaskStatus = 'PENDING' | 'RUNNING' | 'HALTED' | 'COMPLETED' | 'ABORTED' | 'DISMISSED' | 'ESCALATED'

/** 진행 중인 작업 (API 10.1 연결 직후 다시 읽는 범위) */
export const OPEN_TASK_STATUSES: TaskStatus[] = ['PENDING', 'RUNNING', 'HALTED']
export const isFinished = (s: TaskStatus) => !OPEN_TASK_STATUSES.includes(s)

/** 지시 종류 (5.1) */
export type OrderType = 'INSPECTION' | 'MAINTENANCE' | 'RETURN'

/** 지시 진행 (API 4.2 orders[].status) */
/** LOST: 수락한 지시가 로봇 state 에 없어(로봇 재시작 등) 재개·종료 때 끝난 것으로 정리했다 (-98) */
export type OrderStatus = 'SENT' | 'ACCEPTED' | 'REJECTED' | 'NO_RESPONSE' | 'COMPLETED' | 'FAILED' | 'CANCELLED' | 'LOST'

/** 단계 (5.2) */
export type StepType = 'NAVIGATE' | 'DOCK' | 'CHECK_BOLT' | 'CHANGE_BIT' | 'FASTEN' | 'UNDOCK'

/** 단계 진행 (API 4.2 steps[].status). 그 단계를 마지막으로 보낸 지시의 진행이다 */
export type StepStatus = 'PENDING' | 'RUNNING' | 'SUCCEEDED' | 'FAILED'

export type StepOutcome = 'SUCCEEDED' | 'FAILED'

/** 서버 판정 (task-state.md 4장) */
export type InspectionVerdict = 'LOOSE' | 'NO_ISSUE' | 'UNDETERMINED'

/** 현장 확인 값 (5.7) */
export type TorqueMark = 'ALIGNED' | 'MISALIGNED' | 'NOT_VISIBLE'
export type RobotVerdict = 'OK' | 'LOOSE_SUSPECTED' | 'UNKNOWN'
export type FastenResult = 'OK' | 'NG'

/**
 * 실패 코드·멈춘 이유 (5.8).
 * ROBOT_STOP(R-1), EQUIPMENT_FAULT·BASELINE_NOT_RECOVERED(-153)는 명세에만 있고 백엔드 구현 전이다.
 */
export type FailureCode =
  | 'NAV_FAILED'
  | 'DOCK_FAILED'
  | 'UNDOCK_FAILED'
  | 'BIT_CHANGE_FAILED'
  | 'INSPECT_FAILED'
  | 'FASTEN_FAILED'
  | 'NG_EQUIPMENT_RUNNING'
  | 'DEVICE_FAULT'
  | 'INTERNAL_ERROR'
  | 'ORDER_REJECTED'
  | 'NO_RESPONSE'
  | 'BOLT_CHECK_FAILED'
  | 'STOP_REQUESTED'
  | 'LINK_LOST'
  | 'ROBOT_STOP'
  | 'EQUIPMENT_FAULT'
  | 'BASELINE_NOT_RECOVERED'

/** 로봇 모드 (5.3). 로봇이 값을 늘릴 수 있어 백엔드는 문자열로 넘긴다. 모르는 값은 그대로 보여 준다 */
export type RobotMode = 'BOOT' | 'IDLE' | 'AUTO' | 'PAUSED' | 'TELEOP' | 'FAULT' | 'STOP'

/** 로봇 지시 실행 상태 (5.4). RobotMode와 같은 이유로 문자열로 온다 */
export type OrderState = 'ACCEPTED' | 'RUNNING' | 'PAUSED' | 'COMPLETED' | 'FAILED' | 'CANCELLED'

// ---- 공통 (API 2장) ----

/** 오류 응답 (RFC 9457, API 2.3) */
export interface ProblemDetails {
  title: string
  status: number
  /** 화면에 그대로 보여 줘도 되는 설명 */
  detail: string
  instance: string
  code: string
}

// ---- 로그인 (API 9.1) ----

export type Role = 'OPERATOR' | 'ADMIN'

/** 로그인한 운영자 (GET /api/auth/me) */
export interface Operator {
  id: number
  gitlab_username: string
  display_name: string | null
  role: Role
}

/** GitLab 로그인 실패 때 서버가 ?error= 로 붙이는 이유 (9.1) */
export type LoginError = 'NOT_REGISTERED' | 'ACCOUNT_DISABLED' | 'GITLAB_ERROR'

/** 목록 응답 (API 2.4) */
export interface Page<T> {
  items: T[]
  page: number
  size: number
  total: number
}

// ---- 작업 (API 4장) ----

/** 사람 결과 확인 (4.8). COMPLETED 작업에서 확인했을 때만 있다 */
export interface Review {
  passed: boolean
  note: string | null
  /** 인증(-95) 전에는 늘 null */
  reviewed_by: string | null
  reviewed_at: Iso
}

/** 점검 요청 처리 (5.2). ESCALATED 작업에서만 있고, 처리 전이면 open 만 true 다 */
export interface Inspection {
  open: boolean
  resolved_by: string | null
  resolved_at: Iso | null
  note: string | null
}

export interface TaskBolt {
  bolt_id: string
  /** false = 로봇이 체결 볼트 표에 없는 볼트를 보고했다 */
  registered: boolean
  bit_id: string | null
  torque_mark: TorqueMark | null
  robot_verdict: RobotVerdict | null
  evidence_url: string | null
  inspected_at: Iso | null
  fasten_result: FastenResult | null
  revolutions: number | null
  stop_reason: string | null
  fastened_at: Iso | null
  /** 정비 뒤 확인 결과. 점검 때 결과(robot_verdict)를 덮지 않는다 */
  recheck_verdict: RobotVerdict | null
}

export interface TaskOrder {
  /** ord-{작업 ID}-{순번} */
  order_id: string
  order_type: OrderType
  first_step_seq: number
  last_step_seq: number
  status: OrderStatus
  reject_reason: string | null
  failure_code: FailureCode | null
  sent_at: Iso | null
  accepted_at: Iso | null
  finished_at: Iso | null
}

/** 로봇이 단계를 한 번 실행한 기록. 결과 보고 전에는 결과 필드가 null 이다 */
export interface StepAttempt {
  attempt: number
  order_id: string
  outcome: StepOutcome | null
  retries: number | null
  failure_code: FailureCode | null
  detail: string | null
  bit_id: string | null
  halt_reason: FailureCode | null
  started_at: Iso
  finished_at: Iso | null
  received_at: Iso | null
  halted_at: Iso | null
}

export interface TaskStep {
  seq: number
  step: StepType
  order_type: OrderType
  /** 로봇에 보낸 값 그대로라 키가 camelCase 다 */
  params: Record<string, unknown>
  status: StepStatus
  attempt: number
  attempts: StepAttempt[]
}

/** 작업 목록 항목 (4.3), WebSocket task.updated 의 payload */
export interface TaskSummary {
  id: number
  robot_id: string
  equipment_id: string
  anomaly_event_id: number | null
  status: TaskStatus
  /** 아직 성공하지 않은 첫 단계. 모두 성공했으면 null */
  current_step: StepType | null
  inspection_verdict: InspectionVerdict | null
  halt_reason: FailureCode | null
  created_at: Iso
  started_at: Iso | null
  finished_at: Iso | null
  review: Review | null
  inspection: Inspection | null
}

/** 작업 상세 (4.2). 목록 항목과 달리 current_step 이 없다 */
export interface TaskDetail extends Omit<TaskSummary, 'current_step'> {
  bolts: TaskBolt[]
  orders: TaskOrder[]
  steps: TaskStep[]
}

export interface StatusEntry {
  at: Iso
  kind: 'STATUS'
  from_status: TaskStatus | null
  to_status: TaskStatus
  /** HALTED 로 바뀐 이유. 다른 변화는 null */
  reason: FailureCode | null
}

/** 운영자 조작 항목 (4.4, -98) */
export interface OperatorEntry {
  at: Iso
  kind: 'OPERATOR'
  action: OperatorAction
  /** OPERATOR: 운영자 요청, SERVER: 멈춘 작업인데 로봇이 움직여 서버가 보낸 pause (4.5) */
  source: OperatorActionSource
  /** 지금까지의 로봇 응답 */
  result: OperatorActionResult
  /** SERVER 면 늘 null */
  user: string | null
}

/** 타임라인 (4.4) */
export interface TaskHistory {
  task_id: number
  entries: (StatusEntry | OperatorEntry)[]
}

/** 작업 목록 쿼리 (4.3). status 는 쉼표로 이어 보낸다 */
export interface TaskQuery {
  status?: TaskStatus[]
  equipment_id?: string
  from?: Iso
  to?: Iso
  review?: 'PENDING' | 'DONE'
  inspection?: 'OPEN' | 'RESOLVED'
  page?: number
  size?: number
}

// ---- 중단·재개·종료 (API 4.5~4.7, -98) ----

export type OperatorAction = 'STOP' | 'RESUME' | 'ABORT'
export type OperatorActionResult = 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'NO_ACK' | 'NOT_SENT'
export type OperatorActionSource = 'OPERATOR' | 'SERVER'

/** 4.5, 4.6 응답 (202) */
export interface OperatorActionResponse {
  operator_action_id: number
  task_id: number
  action: OperatorAction
  result: OperatorActionResult
  requested_at: Iso
  task_status: TaskStatus
}

// ---- 설비 (API 6장, BE 제안 -100) ----

/** 진동 판정 단계 (6.1, 게이트웨이 제안). CRITICAL 은 연속 3번 넘어 이상 상태 */
export type VibrationLevel = 'NORMAL' | 'WARNING' | 'CRITICAL'

export interface EquipmentSummary {
  id: string
  name: string
  location: string | null
  active: boolean
  /** 서버 메모리의 최신 판정. 받은 적이 없으면 null. level 은 기준선이 없으면 null (6.1, A-4) */
  vibration: { level: VibrationLevel | null; measured_at: Iso } | null
  /** 끝나지 않은 작업 */
  open_task: { id: number; status: TaskStatus } | null
}

export interface EquipmentTarget {
  target_id: string
  target_type: string
  description: string | null
}

export interface EquipmentDetail extends EquipmentSummary {
  targets: EquipmentTarget[]
}

/** 진동 기록의 점 하나에 담긴 값 (6.5). 그래프에 그리는 키만 온다 */
export interface VibrationFeatures {
  /** 세 축을 합친 가속도 RMS (m/s²). 없으면 null */
  acc_rms_total: number | null
  /** 기준선 대비 이상 점수. 기준선이 없으면 null */
  anomaly_score: number | null
  /**
   * 판정에 쓴 임계값. **명세 변경안(-114)이라 서버 반영 전에는 오지 않는다.**
   * 기준선이 속도·방향별이라 점마다 다를 수 있다
   */
  threshold?: number | null
}

/** 진동 기록의 점 하나 (6.5 samples 항목). 센서 하나의 등속 구간 하나다 */
export interface VibrationPoint {
  /** S_A(모터 브래킷), S_B(필로우 블록 B) */
  sensor_id: string
  measured_at: Iso
  source: MeasurementSource
  /** 그 시점 판정. 기준선이 없으면 null */
  level: VibrationLevel | null
  /** 운전 조건. shaft_rps 는 회전/초 */
  operating: { shaft_rps: number; direction: string }
  features: VibrationFeatures
}

/** 진동 기록 (6.5). 점은 센서별로 묶이고 센서 안에서는 측정 시각 순이다 */
export interface VibrationHistory {
  equipment_id: string
  /** 실제로 조회한 범위 */
  from: Iso
  to: Iso
  samples: VibrationPoint[]
}

/** 진동 기록 쿼리 (6.5). 범위 기본은 최근 10분, 최대 1시간. 오프셋이 있는 ISO-8601 */
export interface VibrationQuery {
  from?: Iso
  to?: Iso
  /** 비우면 모든 센서 */
  sensor_id?: string
  /** 센서당 최대 점 수. 기본 600, 1~3600 */
  max_points?: number
}

/** 10.2 equipment.vibration. 앞의 세 값은 6.1 vibration 과 같다 */
export interface EquipmentVibration {
  equipment_id: string
  level: VibrationLevel | null
  measured_at: Iso
  /**
   * 이번에 받은 진동 요약 묶음(보통 S_A·S_B), 정상 구간 솎기 전 값.
   * **명세 변경안(-114)이라 서버 반영 전에는 오지 않는다.** 없으면 화면이 6.5 로 이어서 읽는다
   */
  samples?: VibrationPoint[]
}

// ---- 로봇 (API 8장) ----

export interface Pose {
  /** m */
  x: number
  /** m */
  y: number
  /** rad */
  theta: number
}

export interface Battery {
  pack: string
  percent: number
}

export interface RobotError {
  code: string
  level: 'WARNING' | 'FATAL'
  message: string
}

/** 로봇 현재 상태 (8.1), WebSocket robot.status 의 payload. 연결된 적이 없으면 connected 외에는 null */
export interface RobotStatus {
  robot_id: string
  connected: boolean
  last_seen_at: Iso | null
  mode: RobotMode | null
  /** order_id 로 서버가 찾은 작업 */
  task_id: number | null
  order_id: string | null
  order_state: OrderState | null
  step_seq: number | null
  step: StepType | null
  pose: Pose | null
  bit_id: string | null
  battery: Battery[] | null
  errors: RobotError[] | null
}

// ---- 관제 실시간 연결 (API 10장) ----

/** 바깥 형식 (10.2) */
export interface ControlEnvelope<T extends string, P> {
  v: 1
  type: T
  ts: Iso
  payload: P
}

export type TelemetryKind = 'joints' | 'base' | 'bit'

export interface RobotTelemetry {
  robot_id: string
  kind: TelemetryKind
  /** 로봇이 보낸 JSON 그대로 (camelCase). 필드는 HW(-15)가 정한다 */
  data: Record<string, unknown>
}

export interface RobotLink {
  robot_id: string
  connected: boolean
  last_seen_at: Iso | null
}

export interface OperatorActionUpdated {
  operator_action_id: number
  task_id: number
  action: OperatorAction
  source: OperatorActionSource
  result: OperatorActionResult
  reject_reason: string | null
}

/**
 * 서버 → 관제 화면 메시지 (10.2). robot.stop(R-1)은 형식이 정해지면 더한다.
 * 같은 종류는 가장 최근 값만 쓰고, task.updated 는 같은 내용이 두 번 올 수 있다.
 */
export type ControlMessage =
  | ControlEnvelope<'hello', { server_time: Iso }>
  | ControlEnvelope<'robot.status', RobotStatus>
  | ControlEnvelope<'robot.telemetry', RobotTelemetry>
  | ControlEnvelope<'robot.link', RobotLink>
  | ControlEnvelope<'task.updated', TaskSummary>
  | ControlEnvelope<'operator_action.updated', OperatorActionUpdated>
  | ControlEnvelope<'equipment.vibration', EquipmentVibration>
  | ControlEnvelope<'anomaly.created', AnomalyEvent>

// ---- 이상 이벤트 (API 7장, -100·-102) ----

/** 받았을 때 처리 결과 (7.1) */
export type AnomalyDisposition = 'TASK_CREATED' | 'EQUIPMENT_BUSY' | 'NO_TASK' | 'SUPPRESSED'

/** 데이터 출처: 실측, 모의, 시뮬레이션 */
export type MeasurementSource = 'REAL' | 'MOCK' | 'SIM'

/** 판정 근거 (7.1 detail). 게이트웨이가 보낸 JSON 그대로라 모든 필드를 선택으로 둔다. 형식 확정은 AI(-89) */
export interface AnomalyDetail {
  anomaly_score?: number
  threshold?: number
  consecutive?: number
  dominant_sensor?: string
  /** 1보다 크면 모터 쪽 */
  change_ratio_ab?: number | null
  baseline_id?: string
  operating?: { shaft_rps?: number; direction?: string }
  [key: string]: unknown
}

/** 이상 이벤트 (7.2 목록 항목, 10.2 anomaly.created) */
export interface AnomalyEvent {
  id: number
  external_id: string
  equipment_id: string
  detected_at: Iso
  level: VibrationLevel
  source: MeasurementSource
  detail: AnomalyDetail | null
  received_at: Iso
  disposition: AnomalyDisposition
  /** 이상 구간이 끝난 시각. 아직이면 null */
  cleared_at: Iso | null
  /** 이 이벤트로 만든 작업. 없으면 null */
  task_id: number | null
}

/** 이상 이벤트 목록 쿼리 (7.2). from·to 는 감지 시각 기준, 오프셋이 있는 ISO-8601 */
export interface AnomalyQuery {
  equipment_id?: string
  from?: Iso
  to?: Iso
  page?: number
  size?: number
}

// ---- 로봇 연결·정지 기록 (API 8.3) ----

/** 기록 종류. LINK_LOST 는 서버가 통신 단절로 작업을 멈추는 것을 구현하면 남는다 (통신 규격 6.3, 구현 전) */
export type RobotEventType = 'CONNECTED' | 'DISCONNECTED' | 'LINK_LOST' | 'STOP_ENTERED' | 'STOP_CLEARED' | 'FAULT'

/** 연결·정지 기록 한 줄 (8.3 목록 항목). 작업과 상관없이 남는다 */
export interface RobotEvent {
  id: number
  /** 서버가 종류를 늘릴 수 있어 모르는 값도 받는다 */
  type: RobotEventType | (string & {})
  /** 그때 로봇이 맡고 있던 작업. 없으면 null */
  task_id: number | null
  /** 로봇이 보낸 시각. Last Will 이거나 시각이 없으면 서버가 받은 시각 */
  occurred_at: Iso
  /** 서버가 받은 시각 */
  received_at: Iso
  /** 종류마다 다르다: 연결 값, 정지를 건 쪽, 고장 내용 (500자까지) */
  detail: string | null
}

/** 연결·정지 기록 쿼리 (8.3). from·to 는 일어난 시각 기준, 오프셋이 있는 ISO-8601 */
export interface RobotEventQuery {
  from?: Iso
  to?: Iso
  page?: number
  size?: number
}

// ---- 검증 지표 (API 4.10~4.12, NFR-01) ----

/** 측정 시작·끝 (4.10 공통). 생성 시각이 from 이상 to 미만인 작업이 회차다 */
export interface MetricsRange {
  from: Iso
  to: Iso
}

/** 단계 묶음 (4.11): 이동(NAVIGATE·DOCK·UNDOCK), 교체(CHANGE_BIT), 작업(FASTEN), 점검(CHECK_BOLT) */
export type MetricsStepGroup = 'MOVE' | 'CHANGE' | 'WORK' | 'CHECK'

/** 실측 시도의 결과 (4.12 groups[].measured). 비율과 초는 소수 셋째 자리까지다 */
export interface MetricsMeasured {
  attempts: number
  /** 결과를 받았거나 서버가 멈춘 것으로 기록한 시도 */
  ended: number
  succeeded: number
  /** succeeded / ended */
  success_rate: number | null
  /** 성공한 시도 중 로봇이 시작·끝 시각을 보고한 것. 없으면 null */
  avg_seconds: number | null
  max_seconds: number | null
  retries: number
}

export interface MetricsGroup {
  group: MetricsStepGroup
  /** 화면에 보일 이름 (이동·교체·작업·점검) */
  name: string
  attempts: number
  stub_attempts: number
  /** stub 시도뿐이면 null */
  measured: MetricsMeasured | null
}

/** 검증 요약 (4.12) */
export interface MetricsSummary {
  from: Iso
  to: Iso
  /** 회차 수 = 기간에 만든 작업 수 */
  trials: number
  verdicts: { success: number; partial: number; failure: number; pending: number }
  /** 성공 / 회차. 부분성공은 넣지 않는다. 회차가 없으면 null */
  success_rate: number | null
  /** 로봇 자동 재시도 합 */
  retries: number
  /** 늘 4개 */
  groups: MetricsGroup[]
}

/** 회차 표(4.10) / 단계 표(4.11) */
export type MetricsCsvKind = 'trials' | 'steps'

/** 내려받은 CSV. 이름은 서버가 정한다 (`trials_20261106-1400_20261106-1800.csv`) */
export interface CsvFile {
  filename: string
  blob: Blob
}

// ---- 서버 밖 개입 기록 (API 4.9, NFR-01 ②) ----

/** 개입이 일어난 때: 작업 시작 전, 단계 안, 작업 끝난 뒤 */
export type InterventionPhase = 'BEFORE' | 'STEP' | 'AFTER'

export type InterventionType = 'ROBOT_MOVED' | 'TOOL_FITTED' | 'EQUIPMENT_OPERATED' | 'FASTENER_TOUCHED' | 'OTHER'

/** 서버가 모르는 사람 개입을 작업이 끝난 뒤 사람이 남긴 기록 (4.9). 검증 판정(4.10~4.12)에 쓴다 */
export interface Intervention {
  id: number
  task_id: number
  /** 서버가 값을 늘릴 수 있어 모르는 값도 받는다 */
  phase: InterventionPhase | (string & {})
  /** phase 가 STEP 일 때만 있다. 작업 안의 단계 번호 (4.2 단계의 seq) */
  step_seq: number | null
  type: InterventionType | (string & {})
  note: string | null
  /** 기록을 남긴 시각. 개입이 일어난 시각이 아니다 */
  recorded_at: Iso
  /** 기록을 남긴 운영자의 gitlab_username. 예전 기록은 null */
  recorded_by: string | null
}
