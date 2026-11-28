// 화면이 데이터를 가져오는 곳. 실제 백엔드(api/http.ts)와 mock(mock/fakeServer.ts)이 같은 모양을 낸다.
import type {
  AnomalyEvent,
  AnomalyQuery,
  ControlMessage,
  CsvFile,
  EquipmentSummary,
  Intervention,
  MetricsCsvKind,
  MetricsRange,
  MetricsSummary,
  Operator,
  OperatorActionResponse,
  Page,
  RobotEvent,
  RobotEventQuery,
  RobotStatus,
  TaskDetail,
  TaskHistory,
  TaskQuery,
  TaskSummary,
  VibrationHistory,
  VibrationQuery,
} from './types'
import type { CameraName } from './video'

/** 관제 실시간 연결 상태. open 은 hello 를 받은 뒤다 (API 10.1) */
export type LinkStatus = 'connecting' | 'open' | 'closed'

export interface ControlHandlers {
  onMessage: (m: ControlMessage) => void
  onStatus: (s: LinkStatus) => void
}

export interface DataSource {
  /** 화면 표시용 이름 */
  name: 'api' | 'mock'
  /** 로그인한 운영자 (9.1). 로그인 전이면 status 401 인 ApiError 로 끝난다 */
  me(): Promise<Operator>
  /** GitLab 로그인을 시작하는 주소. fetch 가 아니라 페이지를 이동한다. 없으면 GitLab 로그인을 쓸 수 없다 */
  loginUrl: string | null
  /** 개발용 로그인 (9.1, 서버 AUTH_DEV_LOGIN=true 일 때만). 등록된 활성 계정만 받는다 */
  devLogin(gitlabUsername: string): Promise<Operator>
  logout(): Promise<void>
  /** 쓰는 중에 401 이 나면 부른다 (세션 끝남). 돌려준 함수로 그만 듣는다 */
  onUnauthenticated(listener: () => void): () => void
  getRobot(robotId: string): Promise<RobotStatus>
  /** 연결·정지 기록 (8.3). 일어난 시각이 늦은 것부터 */
  listRobotEvents(robotId: string, query?: RobotEventQuery): Promise<Page<RobotEvent>>
  /**
   * 로봇 카메라 영상(MJPEG) 주소 (8.4). <img src> 로 바로 띄운다. 영상이 없는 출처(mock)면 null.
   * 주소를 열 때마다 서버가 로봇 영상 연결 하나를 연다 (서버 전체 동시 4개까지)
   */
  videoUrl(robotId: string, camera: CameraName): string | null
  /** 설비 목록과 현재 상태 (6.1) */
  listEquipment(): Promise<EquipmentSummary[]>
  /** 진동 기록 (6.5). 화면을 처음 열 때와 범위를 바꿀 때 부른다. 실시간 갱신은 equipment.vibration */
  getVibration(equipmentId: string, query?: VibrationQuery): Promise<VibrationHistory>
  /**
   * 작업 직접 생성 (4.1, 시연·시험용). 원인 이벤트 없이 만들 때는 anomaly_event_id 를 비운다.
   * 같은 설비에 끝나지 않은 작업이 있으면 409 EQUIPMENT_BUSY, 등록되지 않은 설비면 404 EQUIPMENT_NOT_FOUND
   */
  createTask(body: { equipment_id: string; anomaly_event_id?: number }): Promise<TaskDetail>
  listTasks(query?: TaskQuery): Promise<Page<TaskSummary>>
  getTask(taskId: number): Promise<TaskDetail>
  getTaskHistory(taskId: number): Promise<TaskHistory>
  /** 서버 밖 개입 기록 (4.9). 남긴 순서대로. 화면은 보기만 한다 (입력 칸을 두지 않기로 했다, 4.9) */
  listInterventions(taskId: number): Promise<Intervention[]>
  /** 이상 이벤트 목록 (7.2). 감지 시각이 늦은 것부터 */
  listAnomalyEvents(query?: AnomalyQuery): Promise<Page<AnomalyEvent>>
  /** 검증 요약 (4.12). 부를 때마다 서버가 작업 기록으로 다시 계산한다 */
  getMetricsSummary(range: MetricsRange): Promise<MetricsSummary>
  /** 검증 회차 표·단계 표 CSV (4.10, 4.11). 오류를 화면에 보이려고 주소를 여는 대신 받아서 넘긴다 */
  downloadMetricsCsv(kind: MetricsCsvKind, range: MetricsRange): Promise<CsvFile>
  /** 사람 결과 확인 (4.8) */
  reviewTask(taskId: number, body: { passed: boolean; note?: string }): Promise<TaskDetail>
  /** 점검 요청 처리 (5.2) */
  resolveInspection(taskId: number, body: { note?: string }): Promise<TaskDetail>
  /**
   * 중단 요청 (4.5). RUNNING 작업만. 작업은 바로 HALTED 가 되고, 로봇 응답은 operator_action.updated 로 온다
   */
  stopTask(taskId: number): Promise<OperatorActionResponse>
  /**
   * 재개 요청 (4.6). HALTED 작업만. 로봇 응답은 operator_action.updated, 작업 상태는 task.updated 로 온다
   */
  resumeTask(taskId: number): Promise<OperatorActionResponse>
  /** 종료 (4.7). 시작 전(PENDING)이나 멈춘(HALTED) 작업만. 보통 ABORTED 로 끝난다 */
  abortTask(taskId: number): Promise<TaskDetail>
  /** 관제 실시간 연결. 끊기면 다시 연결한다. 돌려준 함수로 닫는다 */
  connect(handlers: ControlHandlers): () => void
}

/** 등록된 로봇. 로봇 등록(-95) 전까지 백엔드는 설정의 로봇 하나만 안다 (API 8.1) */
export const ROBOT_IDS = ['mm-01']
