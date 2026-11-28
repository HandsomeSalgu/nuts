import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { LinkHandlers, LinkStatus } from './link'
import type { TeleopCommand } from './protocol'
import {
  CALL_TIMEOUT_MS,
  HEAD_IMAGE_TOPIC,
  MAX_BUFFERED_BYTES,
  connectRosbridge,
  videoStreamUrl,
  type SocketLike,
} from './rosbridge'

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
    this.drop()
  }
  open() {
    this.readyState = 1
    this.onopen?.()
  }
  drop(code = 1006, reason = '') {
    this.readyState = 3
    this.onclose?.({ code, reason })
  }
  receive(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) })
  }
  ops(op: string) {
    return this.sent.filter((m) => m.op === op)
  }
}

function setup() {
  let socket: FakeSocket | undefined
  const statuses: LinkStatus[] = []
  const handlers = {
    onStatus: vi.fn((s: LinkStatus) => {
      statuses.push(s)
    }),
    onState: vi.fn(),
    onAim: vi.fn(),
    onJoints: vi.fn(),
  } satisfies LinkHandlers
  const link = connectRosbridge('ws://pi:9090', handlers, (url) => (socket = new FakeSocket(url)))
  return { link, handlers, statuses, socket: socket! }
}

const COMMAND: TeleopCommand = {
  session_id: 'web-1',
  seq: 1,
  space: 0,
  joint: [0, 0, 0, 0],
  tcp: [0, 0, 0, 0],
  point: [0, 0, 0],
  speed: 0,
  spindle: 0,
}

describe('connectRosbridge', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('열리면 명령 토픽을 알리고 상태·aim·관절을 구독한다', () => {
    const { socket, statuses } = setup()
    expect(socket.url).toBe('ws://pi:9090')
    expect(statuses).toEqual(['connecting'])
    socket.open()
    expect(statuses).toEqual(['connecting', 'open'])
    expect(socket.ops('advertise')).toEqual([
      expect.objectContaining({ topic: '/teleop/command', type: 'mm_interfaces/msg/TeleopCommand' }),
    ])
    const subs = Object.fromEntries(socket.ops('subscribe').map((m) => [m.topic, m]))
    expect(subs['/teleop/state']).toMatchObject({ type: 'mm_interfaces/msg/TeleopState' })
    expect(subs['/teleop/aim']).toMatchObject({ type: 'mm_interfaces/msg/TeleopAim' })
    expect(subs['/joint_states']).toMatchObject({ type: 'sensor_msgs/msg/JointState', throttle_rate: 50 })
  })

  it('명령은 열려 있을 때만 publish 로 보낸다', () => {
    const { link, socket } = setup()
    link.send(COMMAND)
    expect(socket.ops('publish')).toEqual([])
    socket.open()
    link.send(COMMAND)
    expect(socket.ops('publish')).toEqual([{ op: 'publish', topic: '/teleop/command', msg: COMMAND }])
  })

  it('구독한 토픽을 알맞은 처리기로 넘긴다', () => {
    const { socket, handlers } = setup()
    socket.open()
    const state = { session_id: 'web-1', last_seq: 3, holding: false, armed: true, limited: [], reached: false }
    socket.receive({ op: 'publish', topic: '/teleop/state', msg: state })
    expect(handlers.onState).toHaveBeenCalledWith(state)
    const aim = { width: 640, height: 480, axis_u: [1], axis_v: [2], hit: false, hit_u: 0, hit_v: 0, hit_distance: 0 }
    socket.receive({ op: 'publish', topic: '/teleop/aim', msg: aim })
    expect(handlers.onAim).toHaveBeenCalledWith(aim)
    socket.receive({
      op: 'publish',
      topic: '/joint_states',
      msg: { name: ['shoulder_pan', 'wrist_roll'], position: [0.25, 3.5] },
    })
    expect(handlers.onJoints).toHaveBeenCalledWith({ shoulder_pan: 0.25, wrist_roll: 3.5 })
  })

  it('JSON 이 아닌 메시지와 모르는 토픽은 버린다', () => {
    const { socket, handlers } = setup()
    socket.open()
    socket.onmessage?.({ data: 'not json' })
    socket.receive({ op: 'publish', topic: '/other', msg: {} })
    expect(handlers.onState).not.toHaveBeenCalled()
    expect(handlers.onAim).not.toHaveBeenCalled()
  })

  it('start·end 는 서비스를 부르고 응답 id 로 짝을 맞춘다', async () => {
    const { link, socket } = setup()
    socket.open()
    const start = link.start('web-1')
    const end = link.end('web-1')
    const [startCall, endCall] = socket.ops('call_service')
    expect(startCall).toMatchObject({
      service: '/teleop/start',
      type: 'mm_interfaces/srv/TeleopStart',
      args: { session_id: 'web-1' },
    })
    expect(endCall).toMatchObject({ service: '/teleop/end', type: 'mm_interfaces/srv/TeleopEnd' })
    socket.receive({ op: 'service_response', id: endCall.id, result: true, values: { accepted: false, reason: 'NOT_TELEOP' } })
    socket.receive({ op: 'service_response', id: startCall.id, result: true, values: { accepted: true, reason: '' } })
    await expect(start).resolves.toEqual({ accepted: true, reason: '' })
    await expect(end).resolves.toEqual({ accepted: false, reason: 'NOT_TELEOP' })
  })

  it('locate 는 화소를 보내고 결과를 옮긴다 (거리 NaN 은 rosbridge 가 null 로 보낸다)', async () => {
    const { link, socket } = setup()
    socket.open()
    const found = link.locate(320, 240)
    const call = socket.ops('call_service')[0]
    expect(call).toMatchObject({ service: '/teleop/locate', type: 'mm_interfaces/srv/TeleopLocate', args: { u: 320, v: 240 } })
    socket.receive({
      op: 'service_response',
      id: call.id,
      result: true,
      values: {
        ok: false,
        reason: 'NO_DEPTH',
        point: { x: 0, y: 0, z: 0 },
        distance: null,
        reachable: false,
        unreachable: '',
        goal: { x: 0, y: 0, z: 0 },
      },
    })
    await expect(found).resolves.toMatchObject({ ok: false, reason: 'NO_DEPTH', distance: null })
  })

  it('서비스가 실패를 알리면 거절한다', async () => {
    const { link, socket } = setup()
    socket.open()
    const start = link.start('web-1')
    const call = socket.ops('call_service')[0]
    socket.receive({ op: 'service_response', id: call.id, result: false, values: 'Service /teleop/start does not exist' })
    await expect(start).rejects.toThrow('does not exist')
  })

  it('응답이 없으면 시간 제한 뒤 거절한다', async () => {
    const { link, socket } = setup()
    socket.open()
    const start = link.start('web-1')
    vi.advanceTimersByTime(CALL_TIMEOUT_MS + 1)
    await expect(start).rejects.toThrow('응답 없음')
  })

  it('열리기 전에 부르면 바로 거절한다', async () => {
    const { link } = setup()
    await expect(link.locate(1, 2)).rejects.toThrow('연결')
  })

  it('끊기면 상태를 알리고 기다리던 호출을 거절한다', async () => {
    const { link, socket, statuses } = setup()
    socket.open()
    const start = link.start('web-1')
    socket.drop(1006)
    await expect(start).rejects.toThrow('끊김')
    expect(statuses[statuses.length - 1]).toBe('closed')
    link.send(COMMAND)
    expect(socket.ops('publish')).toEqual([])
  })

  it('모양이 틀린 상태·aim 은 버린다 (화면이 깨지지 않게)', () => {
    const { socket, handlers } = setup()
    socket.open()
    socket.receive({ op: 'publish', topic: '/teleop/state', msg: { session_id: 'x', holding: 'yes' } })
    socket.receive({ op: 'publish', topic: '/teleop/state', msg: { session_id: 'x', holding: false, armed: true, reached: false, limited: 'tcp_min_z' } })
    socket.receive({ op: 'publish', topic: '/teleop/aim', msg: { width: 640, height: 480, axis_u: [1, 2], axis_v: [1] } })
    socket.receive({ op: 'publish', topic: '/teleop/aim', msg: { width: 0, height: 480, axis_u: [], axis_v: [] } })
    socket.receive({ op: 'publish', topic: '/teleop/aim', msg: { width: 640, height: 480, axis_u: [null], axis_v: [1] } })
    expect(handlers.onState).not.toHaveBeenCalled()
    expect(handlers.onAim).not.toHaveBeenCalled()
  })

  it('표면을 못 만난 aim 의 거리(null)는 0 으로 둔다', () => {
    const { socket, handlers } = setup()
    socket.open()
    socket.receive({
      op: 'publish',
      topic: '/teleop/aim',
      msg: { width: 640, height: 480, axis_u: [1], axis_v: [2], hit: false, hit_u: 0, hit_v: 0, hit_distance: null },
    })
    expect(handlers.onAim).toHaveBeenCalledWith(expect.objectContaining({ hit: false, hit_distance: 0 }))
  })

  it('보내기가 밀려 쌓이면 새 명령을 쌓지 않는다 (늦게 도착한 명령으로 움직이지 않게)', () => {
    const { link, socket } = setup()
    socket.open()
    socket.bufferedAmount = MAX_BUFFERED_BYTES + 1
    link.send(COMMAND)
    expect(socket.ops('publish')).toEqual([])
    socket.bufferedAmount = 0
    link.send(COMMAND)
    expect(socket.ops('publish')).toHaveLength(1)
  })

  it('주소가 틀려 WebSocket 을 못 만들면 끊김을 알리고 호출은 거절한다', async () => {
    const statuses: [LinkStatus, string | undefined][] = []
    const link = connectRosbridge(
      'localhost:9090',
      { onStatus: (s, d) => statuses.push([s, d]), onState: vi.fn(), onAim: vi.fn(), onJoints: vi.fn() },
      () => {
        throw new SyntaxError('invalid url')
      },
    )
    expect(statuses).toEqual([
      ['connecting', undefined],
      ['closed', 'invalid url'],
    ])
    await expect(link.start('web-1')).rejects.toThrow('연결')
    link.send(COMMAND)
    link.close()
  })

  it('close 는 소켓을 닫는다', () => {
    const { link, socket } = setup()
    socket.open()
    link.close()
    expect(socket.closed).toBe(true)
  })
})

describe('videoStreamUrl', () => {
  it('web_video_server 의 MJPEG 주소 (손목 색 영상)', () => {
    expect(videoStreamUrl('http://pi:8080/')).toBe('http://pi:8080/stream?topic=/wrist/color/image_raw&type=mjpeg&quality=70')
  })
  it('머리 카메라 토픽도 같은 주소 형식', () => {
    expect(videoStreamUrl('http://pi:8080', HEAD_IMAGE_TOPIC)).toBe(
      'http://pi:8080/stream?topic=/head_camera/image_raw&type=mjpeg&quality=70',
    )
  })
  it('ros_compressed 는 카메라 노드의 JPEG 를 그대로 받고 품질 인자를 붙이지 않는다', () => {
    expect(videoStreamUrl('http://pi:8080/', HEAD_IMAGE_TOPIC, 'ros_compressed')).toBe(
      'http://pi:8080/stream?topic=/head_camera/image_raw&type=ros_compressed',
    )
  })
})
