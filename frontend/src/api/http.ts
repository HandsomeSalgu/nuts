// 실제 백엔드 데이터 출처. 주소는 같은 출처의 /api, /ws 다 (API 2.1). 개발 서버에서는 vite proxy 로 넘긴다.
// 화면을 /dev/ 아래에 올리면(vite build --base=/dev/) 주소 앞에 /dev 가 붙는다. Caddy 가 떼고 백엔드에 넘긴다.
// 로그인은 세션 쿠키다 (API 9.1). 쿠키는 브라우저가 붙이므로 여기서는 CSRF 헤더만 챙긴다.
import type { ControlHandlers, DataSource } from './source'
import type {
  AnomalyEvent,
  AnomalyQuery,
  RobotEvent,
  RobotEventQuery,
  ControlMessage,
  CsvFile,
  EquipmentSummary,
  Intervention,
  MetricsRange,
  MetricsSummary,
  Operator,
  OperatorActionResponse,
  Page,
  ProblemDetails,
  RobotStatus,
  TaskDetail,
  TaskHistory,
  TaskQuery,
  TaskSummary,
  VibrationHistory,
  VibrationQuery,
} from './types'
import { directVideoUrl } from './video'

/** 오류 응답 (API 2.3). detail 은 화면에 그대로 보여 줘도 된다 */
export class ApiError extends Error {
  readonly problem: ProblemDetails

  constructor(problem: ProblemDetails) {
    super(problem.detail)
    this.problem = problem
  }
}

/** 로그인하지 않았거나 세션이 끝났다 (401 UNAUTHENTICATED) */
export const isUnauthenticated = (e: unknown) => e instanceof ApiError && e.problem.status === 401

/** 앱이 올라간 경로. 기본 '' , /dev/ 에 올리면 '/dev' */
export const BASE = import.meta.env.BASE_URL.replace(/\/$/, '')

/**
 * GitLab 로그인을 시작할 주소. 로그인은 시작할 때 서버 세션에 둔 값을 돌아올 때 확인한다.
 * 개발 서버가 dev 서버(경로가 있는 https 주소)로 넘길 때 프록시로 시작하면 그 세션 쿠키가 localhost 에 생기고,
 * GitLab 은 서버 주소로 돌아오므로 로그인이 GITLAB_ERROR 로 끝난다. 그래서 서버 주소에서 바로 시작한다.
 */
const PROXY_TARGET = import.meta.env.DEV ? import.meta.env.VITE_PROXY_TARGET?.replace(/\/$/, '') : undefined
const LOGIN_BASE = PROXY_TARGET && /^https?:\/\/[^/]+\/.+/.test(PROXY_TARGET) ? PROXY_TARGET : BASE

const STATE_CHANGING = new Set(['POST', 'PUT', 'PATCH', 'DELETE'])

/** 서버가 응답마다 주는 XSRF-TOKEN 쿠키 값. 상태를 바꾸는 요청에 X-XSRF-TOKEN 으로 돌려준다 (9.1) */
export function csrfToken() {
  const m = document.cookie.match(/(?:^|;\s*)XSRF-TOKEN=([^;]*)/)
  return m ? decodeURIComponent(m[1]) : undefined
}

const authLost = new Set<() => void>()

/** 오류 응답을 ApiError 로 바꾼다 (2.3). 본문이 JSON 이 아니면 상태 줄로 만든다 */
async function failure(res: Response, path: string) {
  const json = res.headers.get('Content-Type')?.includes('json')
  const error = new ApiError(
    json
      ? await res.json()
      : { title: res.statusText, status: res.status, detail: `${res.status} ${res.statusText}`, instance: path, code: '' },
  )
  // 쓰는 중에 세션이 끝나면(서버 재시작, 계정 꺼짐) 로그인 화면으로 돌아가게 알린다
  if (res.status === 401) authLost.forEach((f) => f())
  return error
}

/** 파일로 받는다 (4.10, 4.11). 이름은 서버의 Content-Disposition 을 따르고, 없으면 주소의 마지막 마디다 */
async function download(path: string): Promise<CsvFile> {
  const res = await fetch(BASE + path)
  if (!res.ok) throw await failure(res, path)
  const named = res.headers.get('Content-Disposition')?.match(/filename="?([^";]+)"?/)?.[1]
  return { filename: named ?? path.split('?')[0].split('/').pop()!, blob: await res.blob() }
}

async function request<T>(path: string, init?: { method?: string; body?: unknown }): Promise<T> {
  const method = init?.method ?? 'GET'
  const token = STATE_CHANGING.has(method) ? csrfToken() : undefined
  const res = await fetch(BASE + path, {
    method,
    headers: {
      Accept: 'application/json',
      ...(init?.body !== undefined && { 'Content-Type': 'application/json' }),
      ...(token && { 'X-XSRF-TOKEN': token }),
    },
    body: init?.body !== undefined ? JSON.stringify(init.body) : undefined,
  })
  if (!res.ok) throw await failure(res, path)
  if (res.status === 204) return undefined as T
  return res.json()
}

/** 목록 쿼리 (4.3, 4.10, 6.5, 7.2, 8.3). 배열은 쉼표로 잇는다. URLSearchParams 가 시각의 + 를 %2B 로 바꿔 준다 */
function listQuery(q: TaskQuery | AnomalyQuery | VibrationQuery | RobotEventQuery | MetricsRange = {}) {
  const params = new URLSearchParams()
  for (const [k, v] of Object.entries(q)) {
    if (v === undefined) continue
    params.set(k, Array.isArray(v) ? v.join(',') : String(v))
  }
  const s = params.toString()
  return s ? `?${s}` : ''
}

const RETRY_MS = [1_000, 2_000, 5_000, 10_000]

/**
 * /ws/control (API 10장). hello 를 받으면 open, 끊기면 점점 늘린 간격으로 다시 연결한다.
 * 연결 요청도 세션 쿠키로 인증하므로 로그인한 뒤에 연다. 브라우저는 401 을 알려 주지 않아 끊김으로만 보인다.
 */
function connect({ onMessage, onStatus }: ControlHandlers) {
  let ws: WebSocket | undefined
  let retry = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  let closed = false

  const open = () => {
    onStatus('connecting')
    const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws'
    ws = new WebSocket(`${scheme}://${window.location.host}${BASE}/ws/control`)
    ws.onmessage = (e) => {
      let m: ControlMessage
      try {
        m = JSON.parse(e.data)
      } catch {
        return
      }
      if (m.type === 'hello') {
        retry = 0
        onStatus('open')
      }
      onMessage(m)
    }
    ws.onclose = () => {
      if (closed) return
      onStatus('closed')
      timer = setTimeout(open, RETRY_MS[Math.min(retry++, RETRY_MS.length - 1)])
    }
  }

  open()
  return () => {
    closed = true
    clearTimeout(timer)
    ws?.close()
  }
}

export const httpSource: DataSource = {
  name: 'api',
  me: () => request<Operator>('/api/auth/me'),
  loginUrl: `${LOGIN_BASE}/api/auth/oauth2/authorization/gitlab`,
  devLogin: (username) => request<Operator>('/api/auth/dev-login', { method: 'POST', body: { gitlab_username: username } }),
  logout: () => request<void>('/api/auth/logout', { method: 'POST' }),
  onUnauthenticated: (f) => {
    authLost.add(f)
    return () => authLost.delete(f)
  },
  getRobot: (id) => request<RobotStatus>(`/api/robots/${encodeURIComponent(id)}`),
  listRobotEvents: (id, q) => request<Page<RobotEvent>>(`/api/robots/${encodeURIComponent(id)}/events${listQuery(q)}`),
  // 같은 출처라 세션 쿠키가 붙는다 (8.4). /dev/ 에 올리면 BASE 가 앞에 붙는다
  videoUrl: (id, camera) => directVideoUrl(camera) ?? `${BASE}/api/robots/${encodeURIComponent(id)}/video?camera=${camera}`,
  listEquipment: () => request<{ items: EquipmentSummary[] }>('/api/equipment').then((r) => r.items),
  getVibration: (id, q) =>
    request<VibrationHistory>(`/api/equipment/${encodeURIComponent(id)}/vibration${listQuery(q)}`),
  getMetricsSummary: (range) => request<MetricsSummary>(`/api/metrics/summary${listQuery(range)}`),
  downloadMetricsCsv: (kind, range) => download(`/api/metrics/${kind}.csv${listQuery(range)}`),
  createTask: (body) => request<TaskDetail>('/api/tasks', { method: 'POST', body }),
  listTasks: (q) => request<Page<TaskSummary>>(`/api/tasks${listQuery(q)}`),
  getTask: (id) => request<TaskDetail>(`/api/tasks/${id}`),
  listInterventions: (id) => request<Intervention[]>(`/api/tasks/${id}/interventions`),
  getTaskHistory: (id) => request<TaskHistory>(`/api/tasks/${id}/history`),
  listAnomalyEvents: (q) => request<Page<AnomalyEvent>>(`/api/anomaly-events${listQuery(q)}`),
  reviewTask: (id, body) => request<TaskDetail>(`/api/tasks/${id}/review`, { method: 'POST', body }),
  stopTask: (id) => request<OperatorActionResponse>(`/api/tasks/${id}/stop`, { method: 'POST' }),
  resumeTask: (id) => request<OperatorActionResponse>(`/api/tasks/${id}/resume`, { method: 'POST' }),
  abortTask: (id) => request<TaskDetail>(`/api/tasks/${id}/abort`, { method: 'POST' }),
  resolveInspection: (id, body) =>
    request<TaskDetail>(`/api/tasks/${id}/inspection/resolve`, { method: 'POST', body }),
  connect,
}
