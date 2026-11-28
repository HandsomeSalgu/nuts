// 서버를 거치는 원격 조작 전송 (운영). 화면은 브로커·로봇에 바로 붙지 않는다 (API 명세 2.1).
// 세션 시작·끝과 위치 찾기는 HTTP(API 8.6), 명령과 로봇 상태·공구 축·관절 값은 WebSocket /ws/teleop(API 10.4)이다.
// 서버가 MQTT 로 로봇에 넘긴다 (원격 조작 규격 v0.7). 멈춤 규칙은 rosbridge 때처럼 로봇 teleop_node 가 갖는다.
import { BASE, csrfToken } from '../api/http'
import { MAX_BUFFERED_BYTES, type LinkHandlers, type SocketLike, type TeleopLink } from './link'
import { SERVER_REASON, withCode } from './labels'
import {
  ARM_JOINTS,
  SPACE_JOINT,
  SPACE_POINT,
  SPACE_TCP,
  type CallResult,
  type Joints,
  type LocateResult,
  type Point3,
  type TeleopAim,
  type TeleopCommand,
  type TeleopState,
} from './protocol'

/** [px] 영상 크기로 받아들이는 최댓값 (aim 모양 검사) */
const MAX_IMAGE_SIZE = 4096
const SOCKET_OPEN = 1 // WebSocket.OPEN
const SPACE_NAME: Record<number, string> = { [SPACE_JOINT]: 'JOINT', [SPACE_TCP]: 'TCP', [SPACE_POINT]: 'POINT' }

type Json = Record<string, unknown>

/** 이 파일이 쓰는 바깥 것 (테스트가 바꿔 끼운다) */
export interface ServerDeps {
  fetch: (url: string, init: RequestInit) => Promise<Response>
  open: (url: string) => SocketLike
  /** 앱이 올라간 경로 ('' 또는 '/dev') */
  base: string
  /** WebSocket 주소의 scheme://host. 기본은 화면 주소 */
  origin: string
  csrf: () => string | undefined
}

/** 주지 않은 것만 브라우저 것으로 채운다 (테스트는 window 없이 돈다) */
const withDefaults = (d: Partial<ServerDeps>): ServerDeps => ({
  fetch: d.fetch ?? ((url, init) => fetch(url, init)),
  open: d.open ?? ((url) => new WebSocket(url)),
  base: d.base ?? BASE,
  origin: d.origin ?? `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}`,
  csrf: d.csrf ?? csrfToken,
})

const isObject = (v: unknown): v is Json => typeof v === 'object' && v !== null && !Array.isArray(v)
const text = (v: unknown) => (typeof v === 'string' ? v : '')
const isFiniteNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const isNumbers = (v: unknown): v is number[] => Array.isArray(v) && v.every(isFiniteNumber)
const isImageSize = (v: unknown): v is number => Number.isInteger(v) && (v as number) >= 1 && (v as number) <= MAX_IMAGE_SIZE
const NO_POINT: Point3 = { x: NaN, y: NaN, z: NaN }

function parse(data: unknown): Json | null {
  if (typeof data !== 'string') return null
  try {
    const value: unknown = JSON.parse(data)
    return isObject(value) ? value : null
  } catch {
    return null
  }
}

/** teleop.state 의 teleop. null 이면 세션 없음. 모양이 틀리면 null (버린다) */
export function stateOf(payload: unknown): TeleopState | null {
  if (!isObject(payload)) return null
  const t = payload.teleop
  if (t === null) return { session_id: '', last_seq: 0, holding: false, armed: false, limited: [], reached: false }
  if (!isObject(t)) return null
  const { session_id, last_seq, holding, armed, limited, reached } = t
  if (typeof session_id !== 'string' || typeof holding !== 'boolean' || typeof armed !== 'boolean') return null
  if (typeof reached !== 'boolean' || !Array.isArray(limited) || !limited.every((l) => typeof l === 'string')) return null
  return { session_id, last_seq: isFiniteNumber(last_seq) ? last_seq : 0, holding, armed, limited, reached }
}

/** teleop.aim. hit 가 null 이면 표면을 못 만남. 모양이 틀리면 null */
export function aimOf(payload: unknown): TeleopAim | null {
  if (!isObject(payload)) return null
  const { width, height, axis_u, axis_v, hit } = payload
  if (!isImageSize(width) || !isImageSize(height)) return null
  if (!isNumbers(axis_u) || !isNumbers(axis_v) || axis_u.length !== axis_v.length) return null
  const met = isObject(hit) && isFiniteNumber(hit.u) && isFiniteNumber(hit.v) && isFiniteNumber(hit.distance)
  return {
    width,
    height,
    axis_u,
    axis_v,
    hit: met,
    hit_u: met ? (hit.u as number) : 0,
    hit_v: met ? (hit.v as number) : 0,
    hit_distance: met ? (hit.distance as number) : 0,
  }
}

/** teleop.joints → 관절 이름 → 위치 [rad] */
export function jointsOf(payload: unknown): Joints {
  if (!isObject(payload)) return {}
  const { names, positions } = payload
  if (!Array.isArray(names) || !Array.isArray(positions)) return {}
  return Object.fromEntries(
    names.flatMap((n, i) => (typeof n === 'string' && isFiniteNumber(positions[i]) ? [[n, positions[i]]] : [])),
  )
}

const point3 = (v: unknown): Point3 =>
  isObject(v) && isFiniteNumber(v.x) && isFiniteNumber(v.y) && isFiniteNumber(v.z) ? { x: v.x, y: v.y, z: v.z } : NO_POINT

/** 8.6 위치 찾기 응답. 점·목표가 null 이면 NaN (갈 점으로 쓰지 않는다) */
export function locateOf(body: unknown): LocateResult {
  const r = isObject(body) ? body : {}
  return {
    ok: r.ok === true,
    reason: text(r.reason),
    point: point3(r.point),
    distance: isFiniteNumber(r.distance) ? r.distance : null,
    reachable: r.reachable === true,
    unreachable: text(r.unreachable),
    goal: point3(r.goal),
  }
}

/** TeleopCommand(화면 공용 모양) → teleop.command payload (10.4, 규격 4.2). seq 는 서버가 매긴다 */
export function commandPayload(command: TeleopCommand): Json {
  const space = SPACE_NAME[command.space] ?? 'JOINT'
  const payload: Json = { session_id: command.session_id, space, spindle: command.spindle }
  if (space === 'JOINT') payload.joint = Object.fromEntries(ARM_JOINTS.map((name, i) => [name, command.joint[i] ?? 0]))
  else if (space === 'TCP') {
    const [x = 0, y = 0, z = 0, pitch = 0] = command.tcp
    payload.tcp = { x, y, z, pitch }
  } else {
    const [x = 0, y = 0, z = 0] = command.point
    payload.point = { x, y, z }
    payload.speed = command.speed
  }
  return payload
}

/** 오류 응답(2.3)의 code. 409 TELEOP_REJECTED 면 로봇 사유(reason) */
async function problemCode(res: Response): Promise<{ code: string; reason: string; detail: string }> {
  let body: unknown = null
  try {
    body = await res.json()
  } catch {
    // JSON 이 아니면 상태 줄만
  }
  const b = isObject(body) ? body : {}
  return { code: text(b.code), reason: text(b.reason), detail: text(b.detail) || `${res.status} ${res.statusText}` }
}

/**
 * 서버에 붙는다. hello 를 받으면 open. 끊겨도 다시 붙지 않는다 (rosbridge 와 같다).
 * 끊기면 서버가 그 세션을 끝낸다 (10.4). 다시 조작하려면 연결하고 세션을 새로 연다.
 */
export function connectServer(robotId: string, handlers: LinkHandlers, overrides: Partial<ServerDeps> = {}): TeleopLink {
  const deps = withDefaults(overrides)
  const robotPath = `${deps.base}/api/robots/${encodeURIComponent(robotId)}`
  let opened = false

  const http = (path: string, method: string, body?: unknown) => {
    const token = method === 'GET' ? undefined : deps.csrf()
    return deps.fetch(robotPath + path, {
      method,
      headers: {
        Accept: 'application/json',
        ...(body !== undefined && { 'Content-Type': 'application/json' }),
        ...(token && { 'X-XSRF-TOKEN': token }),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  }

  /** 시작·끝: 받아들임(2xx), 거절(409·504·404·400 의 code) 은 결과로, 로그인·권한·서버 오류는 예외로 */
  const call = async (path: string, method: string, body?: unknown): Promise<CallResult> => {
    const res = await http(path, method, body)
    if (res.ok) return { accepted: true, reason: '' }
    const p = await problemCode(res)
    if ([400, 404, 409, 504].includes(res.status)) {
      return { accepted: false, reason: p.code === 'TELEOP_REJECTED' && p.reason ? p.reason : p.code || String(res.status) }
    }
    throw new Error(p.detail)
  }

  handlers.onStatus('connecting')
  let socket: SocketLike
  try {
    socket = deps.open(`${deps.origin}${deps.base}/ws/teleop?robot_id=${encodeURIComponent(robotId)}`)
  } catch (e) {
    handlers.onStatus('closed', e instanceof Error ? e.message : String(e))
    const refuse = () => Promise.reject(new Error('서버 연결 전'))
    return { start: refuse, end: refuse, locate: refuse, send: () => {}, close: () => {} }
  }

  // 받은 메시지는 믿지 않는다. 모양이 틀리면 버린다
  socket.onmessage = (event) => {
    const m = parse(event.data)
    if (!m) return
    if (m.type === 'hello') {
      opened = true
      handlers.onStatus('open')
    } else if (m.type === 'teleop.state') {
      const state = stateOf(m.payload)
      if (state) handlers.onState(state)
    } else if (m.type === 'teleop.aim') {
      const aim = aimOf(m.payload)
      if (aim) handlers.onAim(aim)
    } else if (m.type === 'teleop.joints') handlers.onJoints(jointsOf(m.payload))
  }
  socket.onclose = (event) => {
    // hello 전에 닫히면 로그인(세션 쿠키)·출처를 서버가 거절했을 수 있다 (10.1)
    const why = event.reason || (opened ? `code ${event.code}` : '서버가 연결을 받지 않음 (로그인 확인)')
    handlers.onStatus('closed', why)
  }
  // 오류 뒤에는 onclose 가 온다. 거기서 알린다
  socket.onerror = () => {}
  socket.onopen = () => {}

  return {
    start: (sessionId) => call('/teleop', 'POST', { session_id: sessionId }),
    end: () => call('/teleop', 'DELETE'),
    locate: async (u, v) => {
      const res = await http('/teleop/locate', 'POST', { u, v })
      if (res.ok) return locateOf(await res.json())
      const p = await problemCode(res)
      throw new Error(p.code ? withCode(SERVER_REASON, p.code) : p.detail)
    },
    send: (command) => {
      // 망이 막혀 쌓인 명령이 손을 뗀 뒤 도착하지 않게 버린다 (rosbridge 와 같은 기준)
      if (!opened || socket.readyState !== SOCKET_OPEN || socket.bufferedAmount > MAX_BUFFERED_BYTES) return
      socket.send(JSON.stringify({ v: 1, type: 'teleop.command', ts: new Date().toISOString(), payload: commandPayload(command) }))
    },
    close: () => socket.close(),
  }
}
