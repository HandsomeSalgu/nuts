// 누르고 있는 입력 → 보낼 명령 (화면 없이 테스트한다). 키는 teleop_keyboard.py 와 같다 (-117 질문 1).
// 누르고 있는 동안만 움직인다. 뗀 순간은 keyup·pointerup 이 알려 준다 (터미널과 달리 브라우저는 안다).
// 끊김 처리·속도 상한·범위 제한 같은 안전 규칙은 로봇 teleop_node 가 건다. 이 파일은 입력만 만든다.
// 함수는 받은 값을 고치지 않고 새 값을 돌려준다.
import { ARM_JOINTS, SPACE_JOINT, SPACE_POINT, SPACE_TCP, type Joints, type TeleopCommand } from './protocol'

export type Mode = 'joint' | 'tcp'
export type Sign = 1 | -1
/** jog: 관절(TCP 면 축) index 를 sign 방향으로. move: 고른 점으로 이동 (터치 이동). home: 시작 자세로 (-185) */
export type Action = { kind: 'jog'; index: number; sign: Sign } | { kind: 'move' } | { kind: 'home' }

export interface Input {
  mode: Mode
  /** 속도 비율 (0, 1]. 조그와 터치 이동이 같이 쓴다 (질문 3) */
  scale: number
  /** 입력 출처(키 code, 화면 버튼) → 누르고 있는 동작 */
  held: ReadonlyMap<string, Action>
}

/** 처음 속도 비율. 작업대 절차가 1~3 으로 시작하라고 한다 (질문 3. teleop_keyboard 는 0.5) */
export const DEFAULT_SCALE = 0.3

// KeyboardEvent.code (자판 위치). 한글 입력 상태에서도 같은 값이 온다
// 윗줄(QWER)이 - 방향 = 팔을 들어 올림, 아랫줄(ASDF)이 + 방향 = 숙임 (11/16 조작자 요청, keyboard_jog.KEYS 와 같다)
const JOINT_KEYS: Readonly<Record<string, readonly [number, Sign]>> = {
  KeyQ: [0, -1], // shoulder_pan
  KeyA: [0, 1],
  KeyW: [1, -1], // shoulder_lift
  KeyS: [1, 1],
  KeyE: [2, -1], // elbow_flex
  KeyD: [2, 1],
  KeyR: [3, -1], // wrist_flex
  KeyF: [3, 1],
}
// 공구 접근 방향 기준 (mm_teleop README 질문 11·13)
const TCP_KEYS: Readonly<Record<string, readonly [number, Sign]>> = {
  KeyW: [0, 1], // 앞 (공구가 향한 쪽)
  KeyS: [0, -1],
  KeyA: [1, 1], // 왼쪽
  KeyD: [1, -1],
  KeyR: [2, 1], // 위
  KeyF: [2, -1],
  KeyT: [3, 1], // 공구를 위로 기울임 (TCP 는 제자리)
  KeyG: [3, -1],
}
/** 누르고 있는 동안 고른 점으로 간다 (질문 2) */
export const MOVE_KEY = 'Space'
/** 관절 ↔ TCP 조작 */
export const MODE_KEY = 'KeyM'
/** 누르고 있는 동안 관절 1~4 를 시작 자세 쪽으로 (teleop_keyboard 의 h) */
export const HOME_KEY = 'KeyH'

/**
 * ACT v2 시연 공통 시작 자세 [rad] (ARM_JOINTS 순서). mm_teleop keyboard_jog.py HOME_POSE 와 같은 값으로 둔다.
 * 11/17 차체 위에서 조종으로 잡고 /joint_states 로 읽은 자세 (이전 11/16 자세 B: -0.0077, -1.66, 0.9189, 1.3131)
 */
export const HOME_POSE: readonly number[] = [-0.0123, -1.2548, 0.925, 1.3039]
/** [rad] 이만큼 안이면 그 관절은 도착 (keyboard_jog HOME_TOLERANCE) */
export const HOME_TOLERANCE = 0.01
/** [rad] 이 거리 안에서는 남은 거리에 비례해 줄인다 */
export const HOME_SLOW_ZONE = 0.2
/** 줄이더라도 이보다 느리게는 보내지 않는다 */
export const HOME_MIN_RATIO = 0.05

export const initialInput: Input = { mode: 'joint', scale: DEFAULT_SCALE, held: new Map() }

/** 지금 조작에서 이 키가 하는 일. 없으면 null */
export function keyAction(mode: Mode, code: string): Action | null {
  if (code === MOVE_KEY) return { kind: 'move' }
  if (code === HOME_KEY) return { kind: 'home' }
  const entry = (mode === 'tcp' ? TCP_KEYS : JOINT_KEYS)[code]
  return entry ? { kind: 'jog', index: entry[0], sign: entry[1] } : null
}

/** 숫자 키 → 속도 비율 (1~9 는 0.1~0.9, 0 은 1.0). 아니면 null */
export function scaleForKey(code: string): number | null {
  const m = /^Digit(\d)$/.exec(code)
  if (!m) return null
  const n = Number(m[1])
  return n === 0 ? 1 : n / 10
}

export function press(input: Input, source: string, action: Action): Input {
  if (input.held.has(source)) return input
  return { ...input, held: new Map(input.held).set(source, action) }
}

export function release(input: Input, source: string): Input {
  if (!input.held.has(source)) return input
  const held = new Map(input.held)
  held.delete(source)
  return { ...input, held }
}

export function releaseAll(input: Input): Input {
  return input.held.size === 0 ? input : { ...input, held: new Map() }
}

/** 터치 이동만 뗀다. 고른 점이 바뀌면 다시 눌러야 간다 */
export function releaseMoves(input: Input): Input {
  const held = new Map([...input.held].filter(([, a]) => a.kind !== 'move'))
  return held.size === input.held.size ? input : { ...input, held }
}

/** 관절 ↔ TCP. 누르던 것은 모두 뗀 것으로 본다 (keyboard_jog 와 같음) */
export function toggleMode(input: Input): Input {
  return { ...input, mode: input.mode === 'joint' ? 'tcp' : 'joint', held: new Map() }
}

export function withScale(input: Input, scale: number): Input {
  return { ...input, scale }
}

const isMoving = (input: Input) => [...input.held.values()].some((a) => a.kind === 'move')
const isJogging = (input: Input) => [...input.held.values()].some((a) => a.kind === 'jog')
const isHoming = (input: Input) => [...input.held.values()].some((a) => a.kind === 'home')

/**
 * 시작 자세 쪽으로 가는 관절 비율 4개 (keyboard_jog.home_ratios 와 같은 규칙).
 * 남은 거리가 HOME_SLOW_ZONE 보다 멀면 scale, 가까우면 거리에 비례해 줄인다 (HOME_MIN_RATIO 아래로는 안 줄임).
 * HOME_TOLERANCE 안이거나 측정값이 없는 관절은 0. 속도 상한·범위 같은 안전 규칙은 로봇 teleop_node 가 건다
 */
export function homeRatios(scale: number, joints: Joints, home: readonly number[] = HOME_POSE): number[] {
  return ARM_JOINTS.map((name, i) => {
    const now = joints[name]
    if (typeof now !== 'number' || !Number.isFinite(now)) return 0
    const error = home[i] - now
    if (Math.abs(error) <= HOME_TOLERANCE) return 0
    const size = Math.max(scale * Math.min(1, Math.abs(error) / HOME_SLOW_ZONE), HOME_MIN_RATIO)
    return error > 0 ? size : -size
  })
}

/** 시작 자세에 도착했나 (네 관절 모두 HOME_TOLERANCE 안). 측정값이 없으면 false */
export function atHome(joints: Joints, home: readonly number[] = HOME_POSE): boolean {
  return ARM_JOINTS.every((name, i) => {
    const now = joints[name]
    return typeof now === 'number' && Number.isFinite(now) && Math.abs(home[i] - now) <= HOME_TOLERANCE
  })
}

/** 보낼 비율 4개. 같은 번호의 반대 방향을 함께 누르면 0, 같은 방향을 여러 곳에서 눌러도 한 번 */
export function ratios(input: Input): number[] {
  const out = [0, 0, 0, 0]
  for (const index of [0, 1, 2, 3]) {
    const signs = new Set(
      [...input.held.values()].flatMap((a) => (a.kind === 'jog' && a.index === index ? [a.sign] : [])),
    )
    if (signs.size === 1) out[index] = [...signs][0] * input.scale
  }
  return out
}

/**
 * 이번 주기에 보낼 명령. 아무것도 안 누르면 지금 조작 공간의 0 명령이다 (세션 유지와 재무장).
 * 터치 이동은 갈 점(point, [m])이 있을 때만이고, 조그와 함께 누르면 어느 쪽인지 모르니 0 이다.
 * 시작 자세(home)는 측정 관절(joints)로 관절 비율을 만든다. TCP 조작 중이어도 관절 명령으로 보내고,
 * 다른 조작과 함께 누르면 0 이다.
 */
export function buildCommand(
  input: Input,
  sessionId: string,
  seq: number,
  point: readonly number[] | null,
  joints: Joints = {},
): TeleopCommand {
  const zero: TeleopCommand = {
    session_id: sessionId,
    seq,
    space: input.mode === 'tcp' ? SPACE_TCP : SPACE_JOINT,
    joint: [0, 0, 0, 0],
    tcp: [0, 0, 0, 0],
    point: [0, 0, 0],
    speed: 0,
    spindle: 0,
  }
  if (isHoming(input)) {
    if (isJogging(input) || isMoving(input)) return zero
    return { ...zero, space: SPACE_JOINT, joint: homeRatios(input.scale, joints) }
  }
  if (isMoving(input)) {
    if (isJogging(input) || !point) return zero
    return { ...zero, space: SPACE_POINT, point: [...point], speed: input.scale }
  }
  return input.mode === 'tcp' ? { ...zero, tcp: ratios(input) } : { ...zero, joint: ratios(input) }
}
