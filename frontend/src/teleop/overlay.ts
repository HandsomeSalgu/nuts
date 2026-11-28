// 손목 영상 위에 그리기: 공구 축과 십자(/teleop/aim), 누른 곳 (-117 질문 4).
// 캔버스 해상도는 영상 크기(화소)로 두고 CSS 로 영상과 같은 크기로 늘린다.
import type { Selection } from './controller'
import { armMoved, toCanvas, type Size } from './geometry'
import type { Joints, TeleopAim } from './protocol'

// 영상 위라 테마와 관계없이 잘 보이는 색
const AXIS = '#22d3ee'
const HIT = '#facc15'
const GO = '#4ade80'
const NO_GO = '#f87171'
const PENDING = '#e5e7eb'

function cross(g: CanvasRenderingContext2D, x: number, y: number, r: number) {
  g.beginPath()
  g.moveTo(x - r, y)
  g.lineTo(x + r, y)
  g.moveTo(x, y - r)
  g.lineTo(x, y + r)
  g.stroke()
}

function drawAim(g: CanvasRenderingContext2D, aim: TeleopAim) {
  g.strokeStyle = AXIS
  g.lineWidth = 2
  g.beginPath()
  aim.axis_u.forEach((u, i) => {
    const p = toCanvas(u, aim.axis_v[i])
    if (i === 0) g.moveTo(p.x, p.y)
    else g.lineTo(p.x, p.y)
  })
  g.stroke()
  if (!aim.hit) return
  const p = toCanvas(aim.hit_u, aim.hit_v)
  g.strokeStyle = HIT
  cross(g, p.x, p.y, 14)
  g.fillStyle = HIT
  g.font = '600 15px sans-serif'
  g.fillText(`${Math.round(aim.hit_distance * 1000)} mm`, p.x + 10, p.y - 10)
}

function drawSelection(g: CanvasRenderingContext2D, selection: Selection) {
  const r = selection.result
  const color = r === null ? PENDING : r.ok && r.reachable ? GO : NO_GO
  const p = toCanvas(selection.u, selection.v)
  g.strokeStyle = color
  g.lineWidth = 2
  g.setLineDash(r === null ? [4, 4] : [])
  g.beginPath()
  g.arc(p.x, p.y, 10, 0, 2 * Math.PI)
  g.stroke()
  g.setLineDash([])
  cross(g, p.x, p.y, 4)
}

/**
 * 다시 그린다. 누른 곳은 팔이 움직이기 전까지만 그린다 (움직이면 영상이 바뀌어 어긋난다).
 * 그 뒤에는 공구 축 십자가 누른 물체 위에 오는지로 확인한다.
 */
export function drawOverlay(
  canvas: HTMLCanvasElement,
  size: Size,
  aim: TeleopAim | null,
  selection: Selection | null,
  joints: Joints,
) {
  const g = canvas.getContext('2d')
  if (!g) return
  g.clearRect(0, 0, size.width, size.height)
  if (aim && aim.axis_u.length > 0) drawAim(g, aim)
  if (selection && !armMoved(selection.joints, joints)) drawSelection(g, selection)
}
