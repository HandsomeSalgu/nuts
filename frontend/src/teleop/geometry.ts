// 화면 좌표 ↔ 손목 영상 화소. 화소 좌표는 TeleopLocate·TeleopAim 의 u, v 와 같다:
// 왼쪽 위 화소의 중심이 (0, 0) 이고, 화소 i 는 연속 좌표 i ~ i+1 을 덮는다.
import { ARM_JOINTS, type Joints } from './protocol'

export interface Size {
  width: number
  height: number
}

const clamp = (value: number, max: number) => Math.min(Math.max(value, 0), max)

/**
 * 영상 상자 안 위치 [CSS px] → 화소. 영상은 상자를 꽉 채운다 (가로세로 비가 같다).
 * 가장자리 반 화소는 영상 안(0 ~ 크기-1)으로 자른다. 상자 밖이거나 상자 크기가 0 이면 null.
 */
export function toPixel(x: number, y: number, box: Size, image: Size): { u: number; v: number } | null {
  if (!(box.width > 0 && box.height > 0)) return null
  if (x < 0 || y < 0 || x >= box.width || y >= box.height) return null
  return {
    u: clamp((x * image.width) / box.width - 0.5, image.width - 1),
    v: clamp((y * image.height) / box.height - 0.5, image.height - 1),
  }
}

/** 화소 → 캔버스 좌표 (캔버스 해상도를 영상 크기로 둔다) */
export const toCanvas = (u: number, v: number) => ({ x: u + 0.5, y: v + 0.5 })

/** [rad] 누른 곳 표시를 지우는 기준. touch_target 의 "팔 움직임" 기준과 같다 (질문 4) */
export const MOVED_THRESHOLD = 0.01

/**
 * 누를 때(at)보다 관절 1~4 중 하나라도 threshold 넘게 움직였으면 true. 값이 없어도 true.
 * 주축(wrist_roll)은 공구 축 둘레로만 돌아 영상의 점 위치를 바꾸지 않으므로 보지 않는다.
 */
export function armMoved(at: Joints, now: Joints, threshold = MOVED_THRESHOLD): boolean {
  return ARM_JOINTS.some((joint) => {
    const a = at[joint]
    const b = now[joint]
    return a === undefined || b === undefined || !(Math.abs(b - a) <= threshold)
  })
}
