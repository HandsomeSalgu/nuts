// 원격 조작 화면의 상태와 명령 보내기 (React 없이 테스트한다). 화면은 useSyncExternalStore 로 스냅숏을 읽는다.
// 세션이 열려 있는 동안 20 Hz 로 명령을 보낸다. 누르지 않을 때도 0 명령을 보내 세션을 유지하고 무장한다
// (teleop_keyboard.py 와 같음). 이 화면이 멈추거나 끊기면 명령이 끊겨 로봇 teleop_node 가 0.25 s 안에 멈추고
// 5 s 뒤 세션을 끝낸다. 멈춤 규칙은 로봇이 갖는다. 이 파일은 입력과 보내기만 한다.
import {
  buildCommand,
  initialInput,
  keyAction,
  MODE_KEY,
  press,
  release,
  releaseAll,
  releaseMoves,
  scaleForKey,
  toggleMode,
  withScale,
  type Action,
  type Input,
} from './jog'
import { END_REASON, START_REASON, withCode } from './labels'
import type { Connect, LinkStatus, TeleopLink } from './link'
import type { Joints, LocateResult, TeleopAim, TeleopState } from './protocol'

/** [ms] 명령 주기 20 Hz (명세 4.2, T-5) */
export const SEND_PERIOD_MS = 50

/** 영상에서 누른 곳 */
export interface Selection {
  u: number
  v: number
  /** 누를 때 관절 값. 팔이 움직이면 영상의 표시를 지운다 (질문 4) */
  joints: Joints
  /** 위치 찾기 결과. 찾는 중이면 null */
  result: LocateResult | null
  /** 위치 찾기 호출이 실패한 이유 */
  error: string
}

export interface Snapshot {
  link: LinkStatus
  /** 이 화면이 연 세션. 없으면 null */
  session: string | null
  /** 시작·끝 호출 중 */
  busy: boolean
  /** 사람에게 알릴 마지막 일 (거부 사유 등) */
  notice: string
  input: Input
  robot: TeleopState | null
  aim: TeleopAim | null
  joints: Joints
  selection: Selection | null
}

const INITIAL: Snapshot = {
  link: 'closed',
  session: null,
  busy: false,
  notice: '',
  input: initialInput,
  robot: null,
  aim: null,
  joints: {},
  selection: null,
}

const NOT_CONNECTED = '먼저 연결하세요'
const ROBOT_STOPS = '로봇은 명령이 끊겨 멈추고 5 s 뒤 세션을 끝냅니다'

const reasonOf = (e: unknown) => (e instanceof Error ? e.message : String(e))
const META_KEYS = ['MetaLeft', 'MetaRight']

/** 갈 점 [m]. 찾았고, 갈 수 있고, 값이 유한할 때만. 아니면 null (이동을 눌러도 0 명령) */
export function movablePoint(result: LocateResult | null | undefined): number[] | null {
  if (!result?.ok || !result.reachable) return null
  const p = [result.point.x, result.point.y, result.point.z]
  return p.every(Number.isFinite) ? p : null
}

export class TeleopController {
  private snapshot: Snapshot = INITIAL
  private readonly listeners = new Set<() => void>()
  private link: TeleopLink | null = null
  /** 연결마다 하나. 지난 연결의 알림은 버린다 */
  private generation = 0
  /** 누를 때마다 하나. 늦게 온 앞선 위치 찾기 결과는 버린다 */
  private picks = 0
  private timer: ReturnType<typeof setInterval> | null = null
  private seq = 0
  private readonly newSessionId: () => string

  constructor(newSessionId: () => string = () => `web-${Date.now()}`) {
    this.newSessionId = newSessionId
  }

  subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }

  getSnapshot = () => this.snapshot

  connect(open: Connect) {
    this.disconnect()
    const mine = ++this.generation
    const live = () => mine === this.generation
    const link = open({
      onStatus: (status, detail) => live() && this.onStatus(status, detail),
      onState: (robot) => live() && this.update({ robot }),
      onAim: (aim) => live() && this.update({ aim }),
      // 일부 관절만 온 메시지도 있으니 받은 것만 바꾼다
      onJoints: (joints) => live() && this.update({ joints: { ...this.snapshot.joints, ...joints } }),
    })
    // 주소가 틀려 바로 실패하면 open 안에서 이미 closed 를 알렸다
    if (live() && this.snapshot.link !== 'closed') this.link = link
  }

  /** 세션을 끝내고(응답은 기다리지 않음) 연결을 닫는다 */
  disconnect() {
    const link = this.link
    if (!link) return
    const session = this.snapshot.session
    this.generation++
    this.picks++
    this.link = null
    this.stopSending()
    if (session) {
      // 마지막 0 명령으로 끊김 판정(0.25 s)을 기다리지 않고 멈춘다. 끝내기가 닿지 않아도 로봇이 5 s 뒤 세션을 끝낸다
      link.send(this.zeroCommand(session))
      link.end(session).catch(() => undefined)
    }
    link.close()
    this.update({ ...this.cleared(), link: 'closed' })
  }

  /** 화면이 내려갈 때. 구독은 화면(useSyncExternalStore)이 스스로 푼다 */
  dispose() {
    this.disconnect()
  }

  async start() {
    const link = this.link
    if (!link || this.snapshot.link !== 'open') {
      this.update({ notice: NOT_CONNECTED })
      return
    }
    if (this.snapshot.session || this.snapshot.busy) return
    const id = this.newSessionId()
    this.update({ busy: true, notice: '' })
    try {
      const result = await link.start(id)
      if (link !== this.link) {
        // 그사이 연결이 바뀌었다. 로봇이 받아들였으면 그 연결에서 끝낸다
        if (result.accepted) link.end(id).catch(() => undefined)
        return
      }
      if (!result.accepted) {
        this.update({ busy: false, notice: `시작 거부: ${withCode(START_REASON, result.reason)}` })
        return
      }
      this.seq = 0
      // 시작 전에 누르던 것은 뗀 것으로 본다. 로봇도 0 명령을 받아야 움직인다
      this.update({ busy: false, session: id, input: releaseAll(this.snapshot.input) })
      this.stopSending()
      this.timer = setInterval(this.tick, SEND_PERIOD_MS)
    } catch (e) {
      if (link === this.link) this.update({ busy: false, notice: `시작 실패: ${reasonOf(e)}` })
    }
  }

  async end() {
    const link = this.link
    const session = this.snapshot.session
    if (!link || !session) return
    this.stopSending()
    link.send(this.zeroCommand(session))
    this.update({ session: null, busy: true, input: releaseAll(this.snapshot.input) })
    try {
      const result = await link.end(session)
      // 그사이 연결이 바뀌었으면 새 연결의 상태를 건드리지 않는다
      if (link !== this.link) return
      this.update({ busy: false, notice: result.accepted ? '' : `끝내기: ${withCode(END_REASON, result.reason)}` })
    } catch (e) {
      if (link === this.link) this.update({ busy: false, notice: `끝내기 실패: ${reasonOf(e)}. ${ROBOT_STOPS}` })
    }
  }

  /**
   * 처리한 키면 true (화면이 기본 동작을 막는다). 키 반복은 새로 누른 것으로 보지 않는다.
   * 수정 키(Ctrl·Alt·Cmd)와 함께 누르면 조작으로 보지 않고 모두 뗀다. macOS 는 Cmd 를 누른 채 뗀 키의 keyup 을 보내지 않는다
   */
  keyDown(code: string, repeat: boolean, modified = false): boolean {
    if (modified) {
      this.releaseAll()
      return false
    }
    const scale = scaleForKey(code)
    const action = keyAction(this.snapshot.input.mode, code)
    const known = code === MODE_KEY || scale !== null || action !== null
    if (!known || repeat) return known
    if (code === MODE_KEY) this.toggleMode()
    else if (scale !== null) this.setScale(scale)
    else if (action) this.hold(`key:${code}`, action)
    return true
  }

  keyUp(code: string) {
    if (META_KEYS.includes(code)) this.releaseAll()
    else this.letGo(`key:${code}`)
  }

  /** 화면 버튼을 누름 (source 는 버튼마다 다르게) */
  hold(source: string, action: Action) {
    this.setInput(press(this.snapshot.input, source, action))
  }

  letGo(source: string) {
    this.setInput(release(this.snapshot.input, source))
  }

  /** 창이 포커스를 잃거나 가려질 때 */
  releaseAll() {
    this.setInput(releaseAll(this.snapshot.input))
  }

  toggleMode() {
    this.setInput(toggleMode(this.snapshot.input))
  }

  setScale(scale: number) {
    this.setInput(withScale(this.snapshot.input, scale))
  }

  /**
   * 영상 화소 (u, v) 로 위치를 찾는다. 이동 중이던 것은 뗀다. 결과가 온 때에도 다시 뗀다:
   * 찾는 중에 누른 이동으로 결과를 보기 전에 가지 않게 한다 (새 점으로 가려면 결과를 보고 다시 누른다)
   */
  async select(u: number, v: number) {
    const link = this.link
    if (!link || this.snapshot.link !== 'open') {
      this.update({ notice: NOT_CONNECTED })
      return
    }
    const mine = ++this.picks
    const pending: Selection = { u, v, joints: this.snapshot.joints, result: null, error: '' }
    this.update({ input: releaseMoves(this.snapshot.input), selection: pending })
    try {
      const result = await link.locate(u, v)
      if (mine === this.picks) this.update({ selection: { ...pending, result }, input: releaseMoves(this.snapshot.input) })
    } catch (e) {
      if (mine === this.picks) this.update({ selection: { ...pending, error: reasonOf(e) } })
    }
  }

  clearSelection() {
    this.picks++
    this.update({ selection: null, input: releaseMoves(this.snapshot.input) })
  }

  private tick = () => {
    const link = this.link
    const session = this.snapshot.session
    if (!link || !session) return
    this.seq += 1
    link.send(buildCommand(this.snapshot.input, session, this.seq, this.target(), this.snapshot.joints))
  }

  private target(): number[] | null {
    return movablePoint(this.snapshot.selection?.result)
  }

  private zeroCommand(session: string) {
    this.seq += 1
    return buildCommand(releaseAll(this.snapshot.input), session, this.seq, null)
  }

  private onStatus(status: LinkStatus, detail?: string) {
    if (status !== 'closed') {
      this.update({ link: status })
      return
    }
    const hadSession = this.snapshot.session !== null
    this.link = null
    this.picks++
    this.stopSending()
    const why = detail ? ` (${detail})` : ''
    this.update({
      ...this.cleared(),
      link: 'closed',
      notice: hadSession ? `연결이 끊겼습니다${why}. ${ROBOT_STOPS}` : `연결이 끊겼습니다${why}`,
    })
  }

  /** 연결이 끝나면 지우는 것. 고른 점도 지운다 (다시 붙는 로봇이 같은지 모른다) */
  private cleared(): Partial<Snapshot> {
    return {
      session: null,
      busy: false,
      input: releaseAll(this.snapshot.input),
      robot: null,
      aim: null,
      joints: {},
      selection: null,
    }
  }

  private stopSending() {
    if (this.timer !== null) clearInterval(this.timer)
    this.timer = null
  }

  private setInput(input: Input) {
    if (input !== this.snapshot.input) this.update({ input })
  }

  private update(change: Partial<Snapshot>) {
    this.snapshot = { ...this.snapshot, ...change }
    this.listeners.forEach((listener) => listener())
  }
}
