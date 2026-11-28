import { describe, expect, it } from 'vitest'
import {
  DEFAULT_SCALE,
  HOME_MIN_RATIO,
  HOME_POSE,
  atHome,
  buildCommand,
  homeRatios,
  initialInput,
  keyAction,
  press,
  ratios,
  release,
  releaseAll,
  releaseMoves,
  scaleForKey,
  toggleMode,
  withScale,
  type Input,
} from './jog'
import { SPACE_JOINT, SPACE_POINT, SPACE_TCP } from './protocol'

const POINT = [0.3, -0.05, 0.1] as const

const holding = (input: Input, ...codes: string[]) =>
  codes.reduce((acc, code) => {
    const action = keyAction(acc.mode, code)
    if (!action) throw new Error(`모르는 키 ${code}`)
    return press(acc, `key:${code}`, action)
  }, input)

describe('keyAction (teleop_keyboard.py 와 같은 키)', () => {
  it('관절 조작은 윗줄 q w e r 가 관절 1~4 의 - (들어 올림), 아랫줄 a s d f 가 +', () => {
    expect(keyAction('joint', 'KeyQ')).toEqual({ kind: 'jog', index: 0, sign: -1 })
    expect(keyAction('joint', 'KeyA')).toEqual({ kind: 'jog', index: 0, sign: 1 })
    expect(keyAction('joint', 'KeyW')).toEqual({ kind: 'jog', index: 1, sign: -1 })
    expect(keyAction('joint', 'KeyF')).toEqual({ kind: 'jog', index: 3, sign: 1 })
    expect(keyAction('joint', 'KeyT')).toBeNull()
  })

  it('TCP 조작은 w/s 앞뒤, a/d 왼오른, r/f 위아래, t/g 기울기', () => {
    expect(keyAction('tcp', 'KeyW')).toEqual({ kind: 'jog', index: 0, sign: 1 })
    expect(keyAction('tcp', 'KeyA')).toEqual({ kind: 'jog', index: 1, sign: 1 })
    expect(keyAction('tcp', 'KeyF')).toEqual({ kind: 'jog', index: 2, sign: -1 })
    expect(keyAction('tcp', 'KeyG')).toEqual({ kind: 'jog', index: 3, sign: -1 })
    expect(keyAction('tcp', 'KeyQ')).toBeNull()
  })

  it('스페이스바는 어느 조작에서나 터치 이동 (질문 2)', () => {
    expect(keyAction('joint', 'Space')).toEqual({ kind: 'move' })
    expect(keyAction('tcp', 'Space')).toEqual({ kind: 'move' })
  })
})

describe('scaleForKey', () => {
  it('1~9 는 0.1~0.9, 0 은 1.0, 그 밖은 null', () => {
    expect(scaleForKey('Digit1')).toBe(0.1)
    expect(scaleForKey('Digit9')).toBe(0.9)
    expect(scaleForKey('Digit0')).toBe(1)
    expect(scaleForKey('KeyQ')).toBeNull()
  })

  it('처음 속도는 0.3 (작업대 절차 1~3, 질문 3)', () => {
    expect(initialInput.scale).toBe(DEFAULT_SCALE)
    expect(DEFAULT_SCALE).toBe(0.3)
  })
})

describe('ratios', () => {
  it('누른 관절만 속도 비율로', () => {
    expect(ratios(holding(initialInput, 'KeyW'))).toEqual([0, -0.3, 0, 0])
    expect(ratios(holding(withScale(initialInput, 0.5), 'KeyQ', 'KeyF'))).toEqual([-0.5, 0, 0, 0.5])
  })

  it('같은 관절의 반대 방향을 함께 누르면 0', () => {
    expect(ratios(holding(initialInput, 'KeyQ', 'KeyA'))).toEqual([0, 0, 0, 0])
  })

  it('화면 버튼과 키가 같은 방향이면 한 번만 센다', () => {
    const both = press(holding(initialInput, 'KeyQ'), 'btn:j0-', { kind: 'jog', index: 0, sign: -1 })
    expect(ratios(both)).toEqual([-0.3, 0, 0, 0])
  })

  it('뗀 출처만 빠진다', () => {
    const both = holding(initialInput, 'KeyQ', 'KeyW')
    expect(ratios(release(both, 'key:KeyQ'))).toEqual([0, -0.3, 0, 0])
    expect(ratios(releaseAll(both))).toEqual([0, 0, 0, 0])
  })
})

describe('상태를 고치지 않는다', () => {
  it('press·release·toggleMode 는 새 값을 돌려준다', () => {
    const held = holding(initialInput, 'KeyQ')
    expect(initialInput.held.size).toBe(0)
    release(held, 'key:KeyQ')
    expect(held.held.size).toBe(1)
    toggleMode(held)
    expect(held.mode).toBe('joint')
  })

  it('이미 누른 출처를 다시 누르면 같은 값', () => {
    const held = holding(initialInput, 'KeyQ')
    expect(press(held, 'key:KeyQ', { kind: 'jog', index: 0, sign: 1 })).toBe(held)
  })
})

describe('toggleMode', () => {
  it('관절 ↔ TCP 를 바꾸고 누르던 것은 모두 뗀 것으로 본다', () => {
    const tcp = toggleMode(holding(initialInput, 'KeyQ', 'Space'))
    expect(tcp.mode).toBe('tcp')
    expect(tcp.held.size).toBe(0)
    expect(toggleMode(tcp).mode).toBe('joint')
  })
})

describe('releaseMoves', () => {
  it('터치 이동만 떼고 조그는 남긴다', () => {
    const input = releaseMoves(holding(initialInput, 'KeyQ', 'Space'))
    expect([...input.held.keys()]).toEqual(['key:KeyQ'])
  })
})

describe('buildCommand', () => {
  it('아무것도 안 누르면 지금 조작 공간의 0 명령 (세션 유지와 재무장)', () => {
    const cmd = buildCommand(initialInput, 'web-1', 7, POINT)
    expect(cmd).toEqual({
      session_id: 'web-1',
      seq: 7,
      space: SPACE_JOINT,
      joint: [0, 0, 0, 0],
      tcp: [0, 0, 0, 0],
      point: [0, 0, 0],
      speed: 0,
      spindle: 0,
    })
    expect(buildCommand(toggleMode(initialInput), 'web-1', 8, null).space).toBe(SPACE_TCP)
  })

  it('관절 조작은 joint 칸에, TCP 조작은 tcp 칸에', () => {
    const joint = buildCommand(holding(initialInput, 'KeyE'), 's', 1, null)
    expect(joint.space).toBe(SPACE_JOINT)
    expect(joint.joint).toEqual([0, 0, -0.3, 0])
    expect(joint.tcp).toEqual([0, 0, 0, 0])
    const tcp = buildCommand(holding(toggleMode(initialInput), 'KeyT'), 's', 2, null)
    expect(tcp.space).toBe(SPACE_TCP)
    expect(tcp.tcp).toEqual([0, 0, 0, 0.3])
    expect(tcp.joint).toEqual([0, 0, 0, 0])
  })

  it('터치 이동은 고른 점과 속도 비율 (질문 3)', () => {
    const cmd = buildCommand(holding(withScale(initialInput, 0.5), 'Space'), 's', 3, POINT)
    expect(cmd.space).toBe(SPACE_POINT)
    expect(cmd.point).toEqual([...POINT])
    expect(cmd.speed).toBe(0.5)
    expect(cmd.joint).toEqual([0, 0, 0, 0])
    expect(cmd.tcp).toEqual([0, 0, 0, 0])
  })

  it('갈 점이 없으면 터치 이동을 눌러도 0 명령', () => {
    const cmd = buildCommand(holding(initialInput, 'Space'), 's', 4, null)
    expect(cmd.space).toBe(SPACE_JOINT)
    expect(cmd.speed).toBe(0)
  })

  it('터치 이동과 조그를 함께 누르면 어느 쪽인지 모르니 0 명령', () => {
    const cmd = buildCommand(holding(initialInput, 'Space', 'KeyQ'), 's', 5, POINT)
    expect(cmd.space).toBe(SPACE_JOINT)
    expect(cmd.joint).toEqual([0, 0, 0, 0])
    expect(cmd.speed).toBe(0)
  })

  it('보낸 배열이 입력 상태와 이어지지 않는다', () => {
    const point: number[] = [...POINT]
    const cmd = buildCommand(holding(initialInput, 'Space'), 's', 6, point)
    point[0] = 9
    expect(cmd.point[0]).toBe(POINT[0])
  })
})

describe('시작 자세 (H, keyboard_jog.home_ratios 와 같은 규칙)', () => {
  const at = (pose: readonly number[]) =>
    Object.fromEntries(['shoulder_pan', 'shoulder_lift', 'elbow_flex', 'wrist_flex'].map((n, i) => [n, pose[i]]))

  it('H 는 관절/TCP 조작 어느 쪽에서도 home', () => {
    expect(keyAction('joint', 'KeyH')).toEqual({ kind: 'home' })
    expect(keyAction('tcp', 'KeyH')).toEqual({ kind: 'home' })
  })

  it('멀면 속도 비율 그대로, 시작 자세 쪽 방향으로', () => {
    const far = at([HOME_POSE[0] + 0.5, HOME_POSE[1] - 0.5, HOME_POSE[2], HOME_POSE[3] + 0.3])
    expect(homeRatios(0.3, far)).toEqual([-0.3, 0.3, 0, -0.3])
  })

  it('가까우면 줄이되 최소 비율 아래로는 안 줄이고, 도착한 관절은 0', () => {
    const near = at([HOME_POSE[0] + 0.1, HOME_POSE[1] + 0.02, HOME_POSE[2] + 0.005, HOME_POSE[3]])
    const r = homeRatios(0.3, near)
    expect(r[0]).toBeCloseTo(-0.15)
    expect(r[1]).toBe(-HOME_MIN_RATIO)
    expect(r.slice(2)).toEqual([0, 0])
    expect(atHome(near)).toBe(false)
    expect(atHome(at(HOME_POSE))).toBe(true)
  })

  it('측정값이 없는 관절은 0, 하나라도 없으면 도착 아님', () => {
    expect(homeRatios(0.3, {})).toEqual([0, 0, 0, 0])
    expect(atHome({})).toBe(false)
  })

  it('누르고 있으면 TCP 조작 중이어도 관절 명령, 다른 조작과 함께면 0', () => {
    const far = at([HOME_POSE[0] + 0.5, HOME_POSE[1], HOME_POSE[2], HOME_POSE[3]])
    const cmd = buildCommand(holding(toggleMode(initialInput), 'KeyH'), 's', 1, null, far)
    expect(cmd.space).toBe(SPACE_JOINT)
    expect(cmd.joint).toEqual([-DEFAULT_SCALE, 0, 0, 0])
    const both = buildCommand(holding(initialInput, 'KeyH', 'KeyQ'), 's', 2, null, far)
    expect(both.joint).toEqual([0, 0, 0, 0])
    const withMove = buildCommand(holding(initialInput, 'KeyH', 'Space'), 's', 3, POINT, far)
    expect(withMove.space).toBe(SPACE_JOINT)
    expect(withMove.joint).toEqual([0, 0, 0, 0])
  })

  it('keyboard_jog.py HOME_POSE 와 같은 값', () => {
    expect(HOME_POSE).toEqual([-0.0123, -1.2548, 0.925, 1.3039])
  })
})
