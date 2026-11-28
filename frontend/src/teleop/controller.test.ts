import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { SEND_PERIOD_MS, TeleopController, movablePoint } from './controller'
import type { LinkHandlers, TeleopLink } from './link'
import type { CallResult, LocateResult, TeleopCommand } from './protocol'

const JOINTS = { shoulder_pan: 0.2, shoulder_lift: -0.8, elbow_flex: 1.0, wrist_flex: 0.0, wrist_roll: 0 }

const found = (over: Partial<LocateResult> = {}): LocateResult => ({
  ok: true,
  reason: '',
  point: { x: 0.3, y: -0.05, z: 0.1 },
  distance: 0.2,
  reachable: true,
  unreachable: '',
  goal: { x: 0.27, y: -0.04, z: 0.1 },
  ...over,
})

/** 로봇 쪽 대신. 서비스 응답은 테스트가 정한다 */
function fakeLink() {
  let handlers: LinkHandlers | undefined
  const sent: TeleopCommand[] = []
  const link = {
    start: vi.fn<(id: string) => Promise<CallResult>>(async () => ({ accepted: true, reason: '' })),
    end: vi.fn<(id: string) => Promise<CallResult>>(async () => ({ accepted: true, reason: '' })),
    locate: vi.fn<(u: number, v: number) => Promise<LocateResult>>(async () => found()),
    send: vi.fn((c: TeleopCommand) => {
      sent.push(c)
    }),
    close: vi.fn(),
  } satisfies TeleopLink
  const connect = (h: LinkHandlers) => {
    handlers = h
    h.onStatus('connecting')
    return link
  }
  return { link, sent, connect, handlers: () => handlers! }
}

async function opened() {
  const fake = fakeLink()
  const ctl = new TeleopController(() => 'web-1')
  ctl.connect(fake.connect)
  fake.handlers().onStatus('open')
  fake.handlers().onJoints(JOINTS)
  return { ctl, ...fake }
}

async function started() {
  const env = await opened()
  await env.ctl.start()
  return env
}

const tick = (n = 1) => vi.advanceTimersByTime(SEND_PERIOD_MS * n)
const last = (sent: TeleopCommand[]) => sent[sent.length - 1]

describe('TeleopController', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  describe('연결과 세션', () => {
    it('연결 상태를 따른다', async () => {
      const { ctl, handlers } = await opened()
      expect(ctl.getSnapshot().link).toBe('open')
      handlers().onStatus('closed')
      expect(ctl.getSnapshot().link).toBe('closed')
    })

    it('연결 전에는 시작하지 않는다', async () => {
      const fake = fakeLink()
      const ctl = new TeleopController(() => 'web-1')
      await ctl.start()
      expect(fake.link.start).not.toHaveBeenCalled()
      expect(ctl.getSnapshot().notice).toContain('연결')
    })

    it('시작을 받아들이면 20 Hz 로 0 명령을 보낸다 (세션 유지와 재무장)', async () => {
      const { ctl, link, sent } = await started()
      expect(link.start).toHaveBeenCalledWith('web-1')
      expect(ctl.getSnapshot().session).toBe('web-1')
      tick(3)
      expect(sent.map((c) => c.seq)).toEqual([1, 2, 3])
      expect(sent.every((c) => c.session_id === 'web-1' && c.joint.every((v) => v === 0))).toBe(true)
    })

    it('거부하면 사유를 보이고 보내지 않는다', async () => {
      const { ctl, link, sent } = await opened()
      link.start.mockResolvedValueOnce({ accepted: false, reason: 'NOT_IDLE' })
      await ctl.start()
      tick(3)
      expect(sent).toEqual([])
      expect(ctl.getSnapshot().session).toBeNull()
      expect(ctl.getSnapshot().notice).toContain('NOT_IDLE')
    })

    it('호출이 실패해도 사유를 보인다', async () => {
      const { ctl, link } = await opened()
      link.start.mockRejectedValueOnce(new Error('응답 없음'))
      await ctl.start()
      expect(ctl.getSnapshot().session).toBeNull()
      expect(ctl.getSnapshot().notice).toContain('응답 없음')
    })

    it('끝내면 보내기를 멈추고 세션을 끝낸다', async () => {
      const { ctl, link, sent } = await started()
      tick()
      await ctl.end()
      const count = sent.length
      tick(5)
      expect(sent.length).toBe(count)
      expect(link.end).toHaveBeenCalledWith('web-1')
      expect(ctl.getSnapshot().session).toBeNull()
    })

    it('연결이 끊기면 보내기를 멈추고 누르던 것을 모두 뗀다', async () => {
      const { ctl, handlers, sent } = await started()
      ctl.keyDown('KeyQ', false)
      handlers().onStatus('closed')
      const count = sent.length
      tick(5)
      expect(sent.length).toBe(count)
      const snap = ctl.getSnapshot()
      expect(snap.session).toBeNull()
      expect(snap.input.held.size).toBe(0)
      expect(snap.notice).toContain('끊겼')
    })

    it('dispose 는 세션을 끝내고 연결을 닫는다', async () => {
      const { ctl, link, sent } = await started()
      ctl.dispose()
      const count = sent.length
      tick(5)
      expect(sent.length).toBe(count)
      expect(link.end).toHaveBeenCalledWith('web-1')
      expect(link.close).toHaveBeenCalled()
    })
  })

  describe('누르고 있는 동안만 움직인다', () => {
    it('키를 누르면 그 관절, 떼면 다음 주기에 0', async () => {
      const { ctl, sent } = await started()
      expect(ctl.keyDown('KeyW', false)).toBe(true)
      tick()
      expect(last(sent).joint).toEqual([0, -0.3, 0, 0])
      ctl.keyUp('KeyW')
      tick()
      expect(last(sent).joint).toEqual([0, 0, 0, 0])
    })

    it('키 반복은 새로 누른 것으로 보지 않는다 (먼저 누른 뒤 포커스가 온 경우)', async () => {
      const { ctl, sent } = await started()
      expect(ctl.keyDown('KeyW', true)).toBe(true)
      tick()
      expect(last(sent).joint).toEqual([0, 0, 0, 0])
    })

    it('모르는 키는 처리하지 않는다', async () => {
      const { ctl } = await started()
      expect(ctl.keyDown('KeyZ', false)).toBe(false)
    })

    it('창이 포커스를 잃으면(releaseAll) 모두 뗀다', async () => {
      const { ctl, sent } = await started()
      ctl.keyDown('KeyQ', false)
      ctl.hold('btn:j1+', { kind: 'jog', index: 1, sign: 1 })
      ctl.releaseAll()
      tick()
      expect(last(sent).joint).toEqual([0, 0, 0, 0])
    })

    it('화면 버튼은 누른 버튼만 뗀다', async () => {
      const { ctl, sent } = await started()
      ctl.hold('btn:j0+', { kind: 'jog', index: 0, sign: 1 })
      ctl.keyDown('KeyF', false)
      ctl.letGo('btn:j0+')
      tick()
      expect(last(sent).joint).toEqual([0, 0, 0, 0.3])
    })

    it('m 은 관절 ↔ TCP, 숫자는 속도 비율', async () => {
      const { ctl, sent } = await started()
      ctl.keyDown('KeyM', false)
      ctl.keyDown('Digit5', false)
      ctl.keyDown('KeyW', false)
      tick()
      expect(last(sent).space).toBe(1)
      expect(last(sent).tcp).toEqual([0.5, 0, 0, 0])
    })
  })

  describe('터치 이동', () => {
    it('누른 화소로 위치를 찾고, 그때 관절 값을 기억한다', async () => {
      const { ctl, link } = await opened()
      const pending = ctl.select(320, 240)
      expect(ctl.getSnapshot().selection).toMatchObject({ u: 320, v: 240, joints: JOINTS, result: null })
      await pending
      expect(link.locate).toHaveBeenCalledWith(320, 240)
      expect(ctl.getSnapshot().selection?.result).toEqual(found())
    })

    it('갈 수 있는 점이면 스페이스바를 누르는 동안 점 이동 명령', async () => {
      const { ctl, sent } = await started()
      await ctl.select(320, 240)
      ctl.keyDown('Space', false)
      tick()
      expect(last(sent)).toMatchObject({ space: 2, point: [0.3, -0.05, 0.1], speed: 0.3 })
      ctl.keyUp('Space')
      tick()
      expect(last(sent)).toMatchObject({ space: 0, speed: 0 })
    })

    it('못 가는 점이나 못 찾은 점이면 눌러도 0 명령', async () => {
      const { ctl, link, sent } = await started()
      link.locate.mockResolvedValueOnce(found({ reachable: false, unreachable: 'OUT_OF_REACH' }))
      await ctl.select(1, 2)
      ctl.keyDown('Space', false)
      tick()
      expect(last(sent).space).toBe(0)
      ctl.keyUp('Space')
      link.locate.mockResolvedValueOnce(found({ ok: false, reason: 'NO_DEPTH' }))
      await ctl.select(3, 4)
      ctl.keyDown('Space', false)
      tick()
      expect(last(sent).space).toBe(0)
    })

    it('새로 누르면 이동 중이던 것을 떼고, 결과가 오기 전에는 가지 않는다', async () => {
      const { ctl, link, sent } = await started()
      await ctl.select(320, 240)
      ctl.keyDown('Space', false)
      let answer: (r: LocateResult) => void = () => {}
      link.locate.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
      const pending = ctl.select(100, 100)
      tick()
      expect(last(sent).space).toBe(0)
      answer(found({ point: { x: 0.25, y: 0.1, z: 0.05 } }))
      await pending
      tick()
      expect(last(sent).space).toBe(0)
      ctl.keyUp('Space')
      ctl.keyDown('Space', false)
      tick()
      expect(last(sent)).toMatchObject({ space: 2, point: [0.25, 0.1, 0.05] })
    })

    it('늦게 온 앞선 결과는 버린다', async () => {
      const { ctl, link } = await opened()
      let first: (r: LocateResult) => void = () => {}
      link.locate.mockReturnValueOnce(new Promise((resolve) => (first = resolve)))
      const a = ctl.select(1, 1)
      const b = ctl.select(2, 2)
      await b
      first(found({ point: { x: 9, y: 9, z: 9 } }))
      await a
      expect(ctl.getSnapshot().selection).toMatchObject({ u: 2, v: 2, result: found() })
    })

    it('위치 찾기 호출이 실패하면 사유를 남긴다', async () => {
      const { ctl, link } = await opened()
      link.locate.mockRejectedValueOnce(new Error('응답 없음'))
      await ctl.select(1, 1)
      expect(ctl.getSnapshot().selection).toMatchObject({ result: null, error: expect.stringContaining('응답 없음') })
    })

    it('연결 전에는 찾지 않는다', async () => {
      const fake = fakeLink()
      const ctl = new TeleopController(() => 'web-1')
      await ctl.select(1, 1)
      expect(fake.link.locate).not.toHaveBeenCalled()
      expect(ctl.getSnapshot().selection).toBeNull()
    })

    it('clearSelection 은 고른 점을 지운다', async () => {
      const { ctl } = await opened()
      await ctl.select(1, 1)
      ctl.clearSelection()
      expect(ctl.getSnapshot().selection).toBeNull()
    })
  })

  describe('리뷰 보완', () => {
    it('수정 키(Cmd·Ctrl·Alt)와 함께 누르면 조작으로 보지 않고 모두 뗀다 (macOS 는 Cmd 중 keyup 이 없다)', async () => {
      const { ctl, sent } = await started()
      ctl.keyDown('KeyW', false)
      expect(ctl.keyDown('MetaLeft', false, true)).toBe(false)
      tick()
      expect(last(sent).joint).toEqual([0, 0, 0, 0])
      ctl.keyDown('KeyQ', false)
      ctl.keyUp('MetaRight')
      tick()
      expect(last(sent).joint).toEqual([0, 0, 0, 0])
    })

    it('연결이 바로 실패하면(주소 오류) 연결 없음으로 남는다', () => {
      const ctl = new TeleopController(() => 'web-1')
      const close = vi.fn()
      ctl.connect((h) => {
        h.onStatus('connecting')
        h.onStatus('closed', 'SyntaxError')
        return { start: vi.fn(), end: vi.fn(), locate: vi.fn(), send: vi.fn(), close }
      })
      expect(ctl.getSnapshot().link).toBe('closed')
      expect(ctl.getSnapshot().notice).toContain('SyntaxError')
      ctl.disconnect()
      expect(close).not.toHaveBeenCalled()
    })

    it('끝내는 중 다시 연결해 시작해도 보내기 타이머는 하나', async () => {
      const first = await started()
      let finish: (r: CallResult) => void = () => {}
      first.link.end.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)))
      const ending = first.ctl.end()
      const second = fakeLink()
      first.ctl.connect(second.connect)
      second.handlers().onStatus('open')
      await first.ctl.start()
      finish({ accepted: true, reason: '' })
      await ending
      await first.ctl.start()
      tick(3)
      expect(second.sent.map((c) => c.seq)).toEqual([1, 2, 3])
    })

    it('세션을 끝낼 때와 연결을 끊을 때 마지막으로 0 명령을 보낸다', async () => {
      const a = await started()
      a.ctl.keyDown('KeyQ', false)
      tick()
      await a.ctl.end()
      expect(last(a.sent)).toMatchObject({ joint: [0, 0, 0, 0], speed: 0 })
      const b = await started()
      b.ctl.keyDown('KeyQ', false)
      tick()
      b.ctl.disconnect()
      expect(last(b.sent)).toMatchObject({ joint: [0, 0, 0, 0], speed: 0 })
      expect(b.link.end).toHaveBeenCalled()
    })

    it('연결이 바뀌는 사이 받아들인 시작은 그 연결에서 끝낸다', async () => {
      const first = await opened()
      let accept: (r: CallResult) => void = () => {}
      first.link.start.mockReturnValueOnce(new Promise((resolve) => (accept = resolve)))
      const starting = first.ctl.start()
      const second = fakeLink()
      first.ctl.connect(second.connect)
      accept({ accepted: true, reason: '' })
      await starting
      expect(first.link.end).toHaveBeenCalledWith('web-1')
      expect(first.ctl.getSnapshot().session).toBeNull()
    })

    it('끊으면 고른 점을 지우고, 늦게 온 위치 찾기 결과도 버린다', async () => {
      const { ctl, link } = await opened()
      let fail: (e: Error) => void = () => {}
      link.locate.mockReturnValueOnce(new Promise((_, reject) => (fail = reject)))
      const pending = ctl.select(5, 5)
      ctl.disconnect()
      fail(new Error('rosbridge 연결 끊김'))
      await pending
      expect(ctl.getSnapshot().selection).toBeNull()
    })

    it('찾는 중에 누른 이동은 결과가 와도 가지 않는다 (결과를 보고 다시 누른다)', async () => {
      const { ctl, link, sent } = await started()
      let answer: (r: LocateResult) => void = () => {}
      link.locate.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)))
      const pending = ctl.select(320, 240)
      ctl.keyDown('Space', false)
      answer(found())
      await pending
      tick()
      expect(last(sent).space).toBe(0)
      ctl.keyUp('Space')
      ctl.keyDown('Space', false)
      tick()
      expect(last(sent).space).toBe(2)
    })

    it('점 값이 유한하지 않으면 가지 않는다', async () => {
      const { ctl, link, sent } = await started()
      link.locate.mockResolvedValueOnce(found({ point: { x: NaN, y: 0, z: 0.1 } }))
      await ctl.select(1, 1)
      ctl.keyDown('Space', false)
      tick()
      expect(last(sent).space).toBe(0)
      expect(movablePoint(ctl.getSnapshot().selection?.result)).toBeNull()
    })

    it('관절 값은 받은 것만 바꾼다 (일부만 온 메시지)', async () => {
      const { ctl, handlers } = await opened()
      handlers().onJoints({ wrist_roll: 1.5 })
      expect(ctl.getSnapshot().joints).toEqual({ ...JOINTS, wrist_roll: 1.5 })
    })
  })

  describe('스냅숏 (useSyncExternalStore)', () => {
    it('바뀌지 않으면 같은 객체, 바뀌면 새 객체를 주고 구독자에게 알린다', async () => {
      const { ctl, handlers } = await opened()
      const listener = vi.fn()
      const stop = ctl.subscribe(listener)
      const before = ctl.getSnapshot()
      expect(ctl.getSnapshot()).toBe(before)
      handlers().onState({ session_id: 'x', last_seq: 1, holding: true, armed: false, limited: [], reached: false })
      expect(listener).toHaveBeenCalled()
      expect(ctl.getSnapshot()).not.toBe(before)
      expect(ctl.getSnapshot().robot?.holding).toBe(true)
      stop()
      handlers().onAim({ width: 640, height: 480, axis_u: [], axis_v: [], hit: false, hit_u: 0, hit_v: 0, hit_distance: 0 })
      expect(listener).toHaveBeenCalledTimes(1)
    })
  })
})
