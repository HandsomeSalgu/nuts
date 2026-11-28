// rosbridge(WebSocket JSON, rosbridge v2 프로토콜)로 로봇 ROS 에 바로 붙는 전송 (개발·작업대용, -117 질문 5·7).
// 운영 화면은 서버를 거친다 (API 명세 2.1, server.ts). 이 파일은 VITE_TELEOP_SOURCE=rosbridge 빌드에만 들어간다.
// 로봇 쪽: robot_moveit_config teleop_real.launch.py 의 rosbridge(9090)·web_video_server(8080),
// 터치 이동은 touch:=true 로 띄운 touch_target(/teleop/locate, /teleop/aim).
import { VIDEO_STREAM_TYPE, type VideoStreamType, webVideoStreamUrl } from '../api/video'
import { MAX_BUFFERED_BYTES, type LinkHandlers, type SocketLike, type TeleopLink } from './link'
import type { CallResult, Joints, LocateResult, Point3, TeleopAim, TeleopCommand, TeleopState } from './protocol'

/** [ms] 서비스 응답을 기다리는 시간 (teleop_keyboard.py CALL_TIMEOUT 과 같음) */
export const CALL_TIMEOUT_MS = 5000
/** [ms] /joint_states 를 이보다 자주 받지 않는다 (실물은 100 Hz 로 낸다) */
export const JOINTS_THROTTLE_MS = 50
/** 손목 색 영상 (teleop_real.launch.py IMAGE_TOPIC, 640×480) */
export const WRIST_IMAGE_TOPIC = '/wrist/color/image_raw'
/** 머리 카메라 영상 (차체 고정 C920, teleop_real.launch.py head_camera:=true, 640×480, -194) */
export const HEAD_IMAGE_TOPIC = '/head_camera/image_raw'
export { MAX_BUFFERED_BYTES, type SocketLike }
/** [px] 영상 크기로 받아들이는 최댓값 (aim 모양 검사) */
const MAX_IMAGE_SIZE = 4096

const COMMAND_TOPIC = '/teleop/command'
const STATE_TOPIC = '/teleop/state'
const AIM_TOPIC = '/teleop/aim'
const JOINTS_TOPIC = '/joint_states'
const SOCKET_OPEN = 1 // WebSocket.OPEN

type Json = Record<string, unknown>

interface Pending {
  resolve: (values: unknown) => void
  reject: (error: Error) => void
  timer: ReturnType<typeof setTimeout>
}

const isObject = (v: unknown): v is Json => typeof v === 'object' && v !== null && !Array.isArray(v)
const text = (v: unknown) => (typeof v === 'string' ? v : '')
const num = (v: unknown) => (typeof v === 'number' ? v : NaN)

function parse(data: unknown): Json | null {
  if (typeof data !== 'string') return null
  try {
    const value: unknown = JSON.parse(data)
    return isObject(value) ? value : null
  } catch {
    return null
  }
}

function jointsOf(msg: Json): Joints {
  const { name, position } = msg
  if (!Array.isArray(name) || !Array.isArray(position)) return {}
  return Object.fromEntries(
    name.flatMap((n, i) => (typeof n === 'string' && typeof position[i] === 'number' ? [[n, position[i]]] : [])),
  )
}

const isFiniteNumber = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v)
const isNumbers = (v: unknown): v is number[] => Array.isArray(v) && v.every(isFiniteNumber)
const isImageSize = (v: unknown): v is number => Number.isInteger(v) && (v as number) >= 1 && (v as number) <= MAX_IMAGE_SIZE

/** /teleop/state. 모양이 틀리면 null (화면이 깨지지 않게 버린다) */
function stateOf(msg: Json): TeleopState | null {
  const { session_id, last_seq, holding, armed, limited, reached } = msg
  if (typeof session_id !== 'string' || typeof holding !== 'boolean' || typeof armed !== 'boolean') return null
  if (typeof reached !== 'boolean' || !Array.isArray(limited) || !limited.every((l) => typeof l === 'string')) return null
  return { session_id, last_seq: isFiniteNumber(last_seq) ? last_seq : 0, holding, armed, limited, reached }
}

/** /teleop/aim. 모양이 틀리면 null. 표면을 못 만나면 거리(NaN → null)는 0 으로 둔다 */
function aimOf(msg: Json): TeleopAim | null {
  const { width, height, axis_u, axis_v, hit, hit_u, hit_v, hit_distance } = msg
  if (!isImageSize(width) || !isImageSize(height)) return null
  if (!isNumbers(axis_u) || !isNumbers(axis_v) || axis_u.length !== axis_v.length) return null
  const met = hit === true && isFiniteNumber(hit_u) && isFiniteNumber(hit_v) && isFiniteNumber(hit_distance)
  return {
    width,
    height,
    axis_u,
    axis_v,
    hit: met,
    hit_u: met ? hit_u : 0,
    hit_v: met ? hit_v : 0,
    hit_distance: met ? hit_distance : 0,
  }
}

const point3 = (v: unknown): Point3 => (isObject(v) ? { x: num(v.x), y: num(v.y), z: num(v.z) } : { x: NaN, y: NaN, z: NaN })

const callResult = (v: unknown): CallResult =>
  isObject(v) ? { accepted: v.accepted === true, reason: text(v.reason) } : { accepted: false, reason: '' }

function locateResult(v: unknown): LocateResult {
  const r = isObject(v) ? v : {}
  return {
    ok: r.ok === true,
    reason: text(r.reason),
    point: point3(r.point),
    // NaN 은 rosbridge 가 null 로 보낸다
    distance: typeof r.distance === 'number' ? r.distance : null,
    reachable: r.reachable === true,
    unreachable: text(r.unreachable),
    goal: point3(r.goal),
  }
}

/**
 * rosbridge 에 붙는다. 열리면 명령 토픽을 알리고 상태·aim·관절을 구독한다.
 * 끊겨도 다시 붙지 않는다. 다시 붙는 것은 사람이 정한다 (세션도 새로 열어야 한다).
 */
export function connectRosbridge(
  url: string,
  handlers: LinkHandlers,
  open: (url: string) => SocketLike = (u) => new WebSocket(u),
): TeleopLink {
  const pending = new Map<string, Pending>()
  let calls = 0
  handlers.onStatus('connecting')
  let socket: SocketLike
  try {
    socket = open(url)
  } catch (e) {
    // 주소가 틀리면(ws:// 없음, https 화면의 ws://) WebSocket 이 바로 예외를 낸다
    handlers.onStatus('closed', e instanceof Error ? e.message : String(e))
    const refuse = () => Promise.reject(new Error('rosbridge 연결 전'))
    return { start: refuse, end: refuse, locate: refuse, send: () => {}, close: () => {} }
  }
  const write = (message: Json) => socket.send(JSON.stringify(message))

  const failAll = (why: string) => {
    for (const p of pending.values()) {
      clearTimeout(p.timer)
      p.reject(new Error(why))
    }
    pending.clear()
  }

  // 받은 메시지는 믿지 않는다. 모양이 틀리면 버린다
  const route = (topic: unknown, msg: unknown) => {
    if (!isObject(msg)) return
    if (topic === STATE_TOPIC) {
      const state = stateOf(msg)
      if (state) handlers.onState(state)
    } else if (topic === AIM_TOPIC) {
      const aim = aimOf(msg)
      if (aim) handlers.onAim(aim)
    } else if (topic === JOINTS_TOPIC) handlers.onJoints(jointsOf(msg))
  }

  const answer = (m: Json) => {
    const id = text(m.id)
    const p = pending.get(id)
    if (!p) return
    pending.delete(id)
    clearTimeout(p.timer)
    if (m.result === false) p.reject(new Error(text(m.values) || '서비스 호출 실패'))
    else p.resolve(m.values)
  }

  const call = (service: string, type: string, args: Json) =>
    new Promise<unknown>((resolve, reject) => {
      if (socket.readyState !== SOCKET_OPEN) {
        reject(new Error('rosbridge 연결 전'))
        return
      }
      const id = `call:${service}:${++calls}`
      const timer = setTimeout(() => {
        pending.delete(id)
        reject(new Error(`${service} 응답 없음 (${CALL_TIMEOUT_MS / 1000} s)`))
      }, CALL_TIMEOUT_MS)
      pending.set(id, { resolve, reject, timer })
      write({ op: 'call_service', id, service, type, args })
    })

  socket.onopen = () => {
    write({ op: 'advertise', topic: COMMAND_TOPIC, type: 'mm_interfaces/msg/TeleopCommand', queue_size: 1 })
    write({ op: 'subscribe', topic: STATE_TOPIC, type: 'mm_interfaces/msg/TeleopState' })
    write({ op: 'subscribe', topic: AIM_TOPIC, type: 'mm_interfaces/msg/TeleopAim', queue_length: 1 })
    write({
      op: 'subscribe',
      topic: JOINTS_TOPIC,
      type: 'sensor_msgs/msg/JointState',
      throttle_rate: JOINTS_THROTTLE_MS,
      queue_length: 1,
    })
    handlers.onStatus('open')
  }
  socket.onclose = (event) => {
    failAll('rosbridge 연결 끊김')
    handlers.onStatus('closed', event.reason || `code ${event.code}`)
  }
  socket.onmessage = (event) => {
    const m = parse(event.data)
    if (m?.op === 'publish') route(m.topic, m.msg)
    else if (m?.op === 'service_response') answer(m)
  }
  // 오류 뒤에는 onclose 가 온다. 거기서 알린다
  socket.onerror = () => {}

  return {
    start: async (sessionId) =>
      callResult(await call('/teleop/start', 'mm_interfaces/srv/TeleopStart', { session_id: sessionId })),
    end: async (sessionId) =>
      callResult(await call('/teleop/end', 'mm_interfaces/srv/TeleopEnd', { session_id: sessionId })),
    locate: async (u, v) => locateResult(await call('/teleop/locate', 'mm_interfaces/srv/TeleopLocate', { u, v })),
    send: (command: TeleopCommand) => {
      if (socket.readyState !== SOCKET_OPEN || socket.bufferedAmount > MAX_BUFFERED_BYTES) return
      write({ op: 'publish', topic: COMMAND_TOPIC, msg: { ...command } })
    },
    close: () => socket.close(),
  }
}

/** web_video_server 영상 주소 (형식은 VITE_ROBOT_VIDEO_TYPE, 기본 mjpeg) */
export function videoStreamUrl(base: string, topic = WRIST_IMAGE_TOPIC, type: VideoStreamType = VIDEO_STREAM_TYPE): string {
  return webVideoStreamUrl(base, topic, type, '&quality=70')
}
