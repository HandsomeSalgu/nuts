import { describe, expect, it, vi } from 'vitest'
import { MAX_BUFFERED_BYTES, type LinkHandlers, type LinkStatus, type SocketLike } from './link'
import { SPACE_JOINT, SPACE_POINT, SPACE_TCP, type TeleopCommand } from './protocol'
import { connectServer } from './server'

/** 브라우저 WebSocket 대신. 보낸 것을 모아 두고 받은 것을 흉내 낸다 */
class FakeSocket implements SocketLike {
  readyState = 0
  bufferedAmount = 0
  sent: Record<string, unknown>[] = []
  onopen: (() => void) | null = null
  onclose: ((e: { code: number; reason: string }) => void) | null = null
  onmessage: ((e: { data: unknown }) => void) | null = null
  onerror: (() => void) | null = null
  closed = false
  readonly url: string

  constructor(url: string) {
    this.url = url
  }

  send(data: string) {
    this.sent.push(JSON.parse(data))
  }
  close() {
    this.closed = true
    this.drop(1000, '')
  }
  open() {
    this.readyState = 1
    this.onopen?.()
  }
  drop(code = 1006, reason = '') {
    this.readyState = 3
    this.onclose?.({ code, reason })
  }
  receive(type: string, payload: unknown) {
    this.onmessage?.({ data: JSON.stringify({ v: 1, type, ts: '2026-11-17T17:00:00.000+09:00', payload }) })
  }
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/problem+json' } })

function setup(responses: Response[] = []) {
  let socket: FakeSocket | undefined
  const statuses: [LinkStatus, string | undefined][] = []
  const handlers = {
    onStatus: vi.fn((s: LinkStatus, d?: string) => {
      statuses.push([s, d])
    }),
    onState: vi.fn(),
    onAim: vi.fn(),
    onJoints: vi.fn(),
  } satisfies LinkHandlers
  const fetch = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(
    async () => responses.shift() ?? new Response(null, { status: 204 }),
  )
  const link = connectServer('mm-01', handlers, {
    fetch,
    open: (url) => (socket = new FakeSocket(url)),
    base: '/dev',
    origin: 'wss://example.com',
    csrf: () => 'token-1',
  })
  return { link, handlers, statuses, fetch, socket: socket! }
}

function hello(socket: FakeSocket) {
  socket.open()
  socket.receive('hello', { server_time: '2026-11-17T17:00:00.000+09:00' })
}

const command = (over: Partial<TeleopCommand>): TeleopCommand => ({
  session_id: 'web-1',
  seq: 7,
  space: SPACE_JOINT,
  joint: [0.5, 0, -1, 0],
  tcp: [0, 0, 0, 0],
  point: [0, 0, 0],
  speed: 0,
  spindle: 0,
  ...over,
})

describe('connectServer 연결', () => {
  it('앱 경로 아래 /ws/teleop 에 로봇 ID 로 붙고, hello 를 받아야 open 이다', () => {
    const { socket, statuses } = setup()
    expect(socket.url).toBe('wss://example.com/dev/ws/teleop?robot_id=mm-01')
    socket.open()
    expect(statuses.map(([s]) => s)).toEqual(['connecting'])
    socket.receive('hello', {})
    expect(statuses.map(([s]) => s)).toEqual(['connecting', 'open'])
  })

  it('hello 전에 닫히면 로그인 확인을, 뒤에 닫히면 code 를 알린다', () => {
    const before = setup()
    before.socket.drop(1006, '')
    expect(before.statuses[before.statuses.length - 1]).toEqual(['closed', '서버가 연결을 받지 않음 (로그인 확인)'])
    const after = setup()
    hello(after.socket)
    after.socket.drop(1011, '')
    expect(after.statuses[after.statuses.length - 1]).toEqual(['closed', 'code 1011'])
  })

  it('주소가 틀려 바로 실패하면 closed 를 알리고 호출은 거절한다', async () => {
    const statuses: LinkStatus[] = []
    const link = connectServer(
      'mm-01',
      { onStatus: (s) => statuses.push(s), onState: vi.fn(), onAim: vi.fn(), onJoints: vi.fn() },
      {
        open: () => {
          throw new Error('bad url')
        },
        origin: 'ws://x',
        base: '',
        fetch: vi.fn(),
        csrf: () => undefined,
      },
    )
    expect(statuses).toEqual(['connecting', 'closed'])
    await expect(link.start('web-1')).rejects.toThrow('서버 연결 전')
  })
})

describe('connectServer 명령 (teleop.command, 10.4)', () => {
  it('hello 전과 연결이 닫힌 뒤에는 보내지 않는다', () => {
    const { link, socket } = setup()
    socket.open()
    link.send(command({}))
    expect(socket.sent).toEqual([])
    socket.receive('hello', {})
    socket.readyState = 3
    link.send(command({}))
    expect(socket.sent).toEqual([])
  })

  it('관절 명령은 이름 → 비율로, seq 는 빼고 보낸다', () => {
    const { link, socket } = setup()
    hello(socket)
    link.send(command({}))
    expect(socket.sent).toHaveLength(1)
    const m = socket.sent[0]
    expect(m.v).toBe(1)
    expect(m.type).toBe('teleop.command')
    expect(typeof m.ts).toBe('string')
    expect(m.payload).toEqual({
      session_id: 'web-1',
      space: 'JOINT',
      spindle: 0,
      joint: { shoulder_pan: 0.5, shoulder_lift: 0, elbow_flex: -1, wrist_flex: 0 },
    })
  })

  it('TCP 와 터치 이동(POINT) 은 그 칸만 보낸다', () => {
    const { link, socket } = setup()
    hello(socket)
    link.send(command({ space: SPACE_TCP, tcp: [1, -0.5, 0, 0.2] }))
    link.send(command({ space: SPACE_POINT, point: [0.182, 0.021, 0.004], speed: 0.3 }))
    expect(socket.sent.map((m) => m.payload)).toEqual([
      { session_id: 'web-1', space: 'TCP', spindle: 0, tcp: { x: 1, y: -0.5, z: 0, pitch: 0.2 } },
      { session_id: 'web-1', space: 'POINT', spindle: 0, point: { x: 0.182, y: 0.021, z: 0.004 }, speed: 0.3 },
    ])
  })

  it('보내지 못한 데이터가 쌓여 있으면 명령을 버린다', () => {
    const { link, socket } = setup()
    hello(socket)
    socket.bufferedAmount = MAX_BUFFERED_BYTES + 1
    link.send(command({}))
    expect(socket.sent).toEqual([])
  })
})

describe('connectServer 받는 것', () => {
  it('teleop.state: 세션이 있으면 그대로, teleop 이 null 이면 빈 세션, 모양이 틀리면 버린다', () => {
    const { socket, handlers } = setup()
    hello(socket)
    socket.receive('teleop.state', {
      robot_id: 'mm-01',
      mode: 'TELEOP',
      teleop: { session_id: 'web-1', last_seq: 12, holding: false, armed: true, limited: ['elbow_flex'], reached: false },
    })
    socket.receive('teleop.state', { robot_id: 'mm-01', mode: 'IDLE', teleop: null })
    socket.receive('teleop.state', { robot_id: 'mm-01', mode: 'TELEOP', teleop: { session_id: 'web-1' } })
    expect(handlers.onState.mock.calls.map(([s]) => s)).toEqual([
      { session_id: 'web-1', last_seq: 12, holding: false, armed: true, limited: ['elbow_flex'], reached: false },
      { session_id: '', last_seq: 0, holding: false, armed: false, limited: [], reached: false },
    ])
  })

  it('teleop.aim: hit 가 null 이면 표면을 못 만난 것, 영상 크기가 틀리면 버린다', () => {
    const { socket, handlers } = setup()
    hello(socket)
    socket.receive('teleop.aim', { width: 640, height: 480, axis_u: [320, 321], axis_v: [250, 251], hit: { u: 322, v: 255, distance: 0.042 } })
    socket.receive('teleop.aim', { width: 640, height: 480, axis_u: [], axis_v: [], hit: null })
    socket.receive('teleop.aim', { width: 0, height: 480, axis_u: [], axis_v: [], hit: null })
    expect(handlers.onAim.mock.calls.map(([a]) => a)).toEqual([
      { width: 640, height: 480, axis_u: [320, 321], axis_v: [250, 251], hit: true, hit_u: 322, hit_v: 255, hit_distance: 0.042 },
      { width: 640, height: 480, axis_u: [], axis_v: [], hit: false, hit_u: 0, hit_v: 0, hit_distance: 0 },
    ])
  })

  it('teleop.joints: 이름 → 위치, 숫자가 아닌 칸은 뺀다', () => {
    const { socket, handlers } = setup()
    hello(socket)
    socket.receive('teleop.joints', { names: ['shoulder_pan', 'wrist_roll', 'x'], positions: [0.1, 12.5, 'bad'], velocities: [0, 0, 0] })
    expect(handlers.onJoints).toHaveBeenCalledWith({ shoulder_pan: 0.1, wrist_roll: 12.5 })
  })
})

describe('connectServer 세션 (8.6)', () => {
  it('시작: 세션 ID 를 CSRF 헤더와 함께 POST 하고 201 이면 받아들인 것', async () => {
    const { link, fetch } = setup([json(201, { session_id: 'web-1' })])
    await expect(link.start('web-1')).resolves.toEqual({ accepted: true, reason: '' })
    const [url, init] = fetch.mock.calls[0]
    expect(url).toBe('/dev/api/robots/mm-01/teleop')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ session_id: 'web-1' })
    expect((init.headers as Record<string, string>)['X-XSRF-TOKEN']).toBe('token-1')
  })

  it('시작 거절: 로봇이 거절하면 로봇 사유, 서버가 막으면 서버 code', async () => {
    const { link } = setup([
      json(409, { status: 409, detail: '로봇이 거절함', code: 'TELEOP_REJECTED', reason: 'ARM_POWER_FAILED' }),
      json(409, { status: 409, detail: '다른 세션', code: 'TELEOP_ACTIVE' }),
      json(504, { status: 504, detail: '응답 없음', code: 'ROBOT_NO_RESPONSE' }),
    ])
    await expect(link.start('web-1')).resolves.toEqual({ accepted: false, reason: 'ARM_POWER_FAILED' })
    await expect(link.start('web-1')).resolves.toEqual({ accepted: false, reason: 'TELEOP_ACTIVE' })
    await expect(link.start('web-1')).resolves.toEqual({ accepted: false, reason: 'ROBOT_NO_RESPONSE' })
  })

  it('로그인이 끊기면(401) 결과가 아니라 실패로 알린다', async () => {
    const { link } = setup([json(401, { status: 401, detail: '로그인이 필요합니다', code: 'UNAUTHENTICATED' })])
    await expect(link.start('web-1')).rejects.toThrow('로그인이 필요합니다')
  })

  it('끝: DELETE 204 면 받아들인 것', async () => {
    const { link, fetch } = setup([new Response(null, { status: 204 })])
    await expect(link.end('web-1')).resolves.toEqual({ accepted: true, reason: '' })
    expect(fetch.mock.calls[0][0]).toBe('/dev/api/robots/mm-01/teleop')
    expect(fetch.mock.calls[0][1].method).toBe('DELETE')
  })
})

describe('connectServer 위치 찾기 (8.6, 규격 4.6)', () => {
  it('로봇 답을 그대로 옮기고, 점·목표가 null 이면 갈 수 없는 값(NaN)으로 둔다', async () => {
    const { link, fetch } = setup([
      json(200, {
        ok: true,
        reason: '',
        point: { x: 0.182, y: 0.021, z: 0.004 },
        distance: 0.231,
        reachable: true,
        unreachable: '',
        goal: { x: 0.182, y: 0.021, z: 0.034 },
      }),
      json(200, { ok: false, reason: 'NO_DEPTH', point: null, distance: null, reachable: false, unreachable: '', goal: null }),
    ])
    await expect(link.locate(320, 240)).resolves.toEqual({
      ok: true,
      reason: '',
      point: { x: 0.182, y: 0.021, z: 0.004 },
      distance: 0.231,
      reachable: true,
      unreachable: '',
      goal: { x: 0.182, y: 0.021, z: 0.034 },
    })
    expect(fetch.mock.calls[0][0]).toBe('/dev/api/robots/mm-01/teleop/locate')
    expect(JSON.parse(fetch.mock.calls[0][1].body as string)).toEqual({ u: 320, v: 240 })
    const missed = await link.locate(10, 10)
    expect(missed.ok).toBe(false)
    expect(missed.distance).toBeNull()
    expect(Number.isNaN(missed.point.x) && Number.isNaN(missed.goal.z)).toBe(true)
  })

  it('답이 없으면(504) 이유를 붙여 실패한다', async () => {
    const { link } = setup([json(504, { status: 504, detail: '응답 없음', code: 'ROBOT_NO_RESPONSE' })])
    await expect(link.locate(1, 1)).rejects.toThrow('로봇이 제때 답하지 않음 (ROBOT_NO_RESPONSE)')
  })
})
