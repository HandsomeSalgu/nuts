import { describe, expect, it } from 'vitest'
import { MOVED_THRESHOLD, armMoved, toCanvas, toPixel } from './geometry'

const IMAGE = { width: 640, height: 480 }

describe('toPixel', () => {
  it('영상이 실제 크기로 보이면 화소 중심이 정수 (왼쪽 위 화소 중심이 0)', () => {
    expect(toPixel(0.5, 0.5, IMAGE, IMAGE)).toEqual({ u: 0, v: 0 })
    expect(toPixel(320.5, 240.5, IMAGE, IMAGE)).toEqual({ u: 320, v: 240 })
  })

  it('줄여 보이면 비율대로 늘린다', () => {
    const box = { width: 480, height: 360 }
    expect(toPixel(240, 180, box, IMAGE)).toEqual({ u: 319.5, v: 239.5 })
  })

  it('가장자리 반 화소는 영상 안으로 자른다', () => {
    expect(toPixel(0, 0, IMAGE, IMAGE)).toEqual({ u: 0, v: 0 })
    expect(toPixel(639.9, 479.9, IMAGE, IMAGE)).toEqual({ u: 639, v: 479 })
  })

  it('상자 밖이거나 상자 크기가 0 이면 null', () => {
    expect(toPixel(-1, 10, IMAGE, IMAGE)).toBeNull()
    expect(toPixel(10, 480, IMAGE, IMAGE)).toBeNull()
    expect(toPixel(640, 10, IMAGE, IMAGE)).toBeNull()
    expect(toPixel(10, 10, { width: 0, height: 0 }, IMAGE)).toBeNull()
  })

  it('toCanvas 는 toPixel 의 반대 (캔버스 해상도 = 영상 크기)', () => {
    const p = toPixel(123.25, 45.75, IMAGE, IMAGE)!
    expect(toCanvas(p.u, p.v)).toEqual({ x: 123.25, y: 45.75 })
  })
})

describe('armMoved (질문 4: 누른 곳 표시를 지우는 기준)', () => {
  const at = { shoulder_pan: 0.2, shoulder_lift: -0.8, elbow_flex: 1.0, wrist_flex: 0.0, wrist_roll: 3.0 }

  it('관절 1~4 가 모두 기준 안이면 false', () => {
    expect(MOVED_THRESHOLD).toBe(0.01)
    expect(armMoved(at, { ...at, elbow_flex: 1.0 + 0.009 })).toBe(false)
  })

  it('하나라도 기준을 넘으면 true', () => {
    expect(armMoved(at, { ...at, shoulder_pan: 0.2 - 0.011 })).toBe(true)
  })

  it('주축(wrist_roll)은 공구 축 둘레로만 돌아 보지 않는다', () => {
    expect(armMoved(at, { ...at, wrist_roll: 0 })).toBe(false)
  })

  it('값이 없으면 움직였다고 본다', () => {
    const rest: Record<string, number> = { ...at }
    delete rest.wrist_flex
    expect(armMoved(at, rest)).toBe(true)
    expect(armMoved({}, at)).toBe(true)
  })
})
