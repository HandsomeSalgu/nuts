// 진동 그래프용 계산 (API 6.5, 10.2 equipment.vibration). 화면 없이 테스트할 수 있게 순수 함수로 둔다.
import type { Iso, VibrationLevel, VibrationPoint } from '../api/types'

const KST_MS = 9 * 60 * 60 * 1000

/** ms → KST 오프셋이 붙은 ISO-8601. 6.5 from·to 에 쓴다 (API 2.2) */
export const kstIso = (ms: number): Iso => new Date(ms + KST_MS).toISOString().replace('Z', '+09:00')

export const timeOf = (p: VibrationPoint) => Date.parse(p.measured_at)

const keyOf = (p: VibrationPoint) => `${p.sensor_id}|${timeOf(p)}`

/**
 * 가진 점에 새 점을 더한다. 같은 (센서, 측정 시각)은 새 것으로 바꾸고, fromMs 보다 이른 점은 버린다.
 * 결과는 측정 시각 순이고, 같은 시각이면 센서 이름 순이다.
 */
export function mergePoints(existing: VibrationPoint[], incoming: VibrationPoint[], fromMs: number): VibrationPoint[] {
  const byKey = new Map<string, VibrationPoint>()
  for (const p of existing) byKey.set(keyOf(p), p)
  for (const p of incoming) byKey.set(keyOf(p), p)
  return [...byKey.values()]
    .filter((p) => timeOf(p) >= fromMs)
    .sort((a, b) => timeOf(a) - timeOf(b) || a.sensor_id.localeCompare(b.sensor_id))
}

/** 가장 늦은 측정 시각(ms). 점이 없으면 null */
export const lastTime = (points: VibrationPoint[]) => (points.length ? Math.max(...points.map(timeOf)) : null)

/** 센서 목록 (이름 순) */
export const sensorsOf = (points: VibrationPoint[]) => [...new Set(points.map((p) => p.sensor_id))].sort()

const RANK: Record<VibrationLevel, number> = { NORMAL: 0, WARNING: 1, CRITICAL: 2 }

export interface LevelSpan {
  from: number
  to: number
  level: Exclude<VibrationLevel, 'NORMAL'>
}

/**
 * 주의·경고 구간. 같은 시각의 센서들 중 가장 심한 단계로 보고, 단계가 바뀌는 시각에서 나눈다.
 * 구간 끝은 다음으로 단계가 바뀐 측정 시각이다 (아직 안 바뀌었으면 마지막 측정 시각).
 * 기준선이 없는(level null) 시각은 판정이 없으므로 구간을 끊는다.
 */
export function levelSpans(points: VibrationPoint[]): LevelSpan[] {
  const worst = new Map<number, VibrationLevel | null>()
  for (const p of points) {
    const t = timeOf(p)
    const prev = worst.get(t)
    if (prev === undefined) worst.set(t, p.level)
    else if (p.level && (!prev || RANK[p.level] > RANK[prev])) worst.set(t, p.level)
  }
  const spans: LevelSpan[] = []
  let open: LevelSpan | null = null
  for (const [t, level] of [...worst.entries()].sort((a, b) => a[0] - b[0])) {
    if (open && level === open.level) {
      open.to = t
      continue
    }
    if (open) {
      open.to = t
      spans.push(open)
      open = null
    }
    if (level === 'WARNING' || level === 'CRITICAL') open = { from: t, to: t, level }
  }
  if (open) spans.push(open)
  return spans
}

/** 그래프에 그리는 값 (6.5 features 키) */
export type VibrationMetric = 'anomaly_score' | 'acc_rms_total'

/** 같은 센서의 점이 이보다 멀면 측정이 없던 것으로 보고 선을 끊는다. 정상은 센서마다 10초에 1개 저장된다 (6.4) */
export const GAP_MS = 30_000

/** 그래프의 한 줄: 같은 측정 시각의 센서 값 */
export interface ChartRow {
  t: number
  /** 실제 값. 그 시각에 점이 없는 센서는 키가 없다 */
  values: Record<string, number | null>
  levels: Record<string, VibrationLevel | null>
  /** 선을 긋는 값. 다른 센서만 있는 시각은 앞뒤 점 사이를 이어 그리고(GAP_MS 안), 아니면 null 로 끊는다 */
  draw: Record<string, number | null>
}

/**
 * 점을 그래프 줄로 바꾼다. 센서마다 저장 간격이 달라(정상 솎기) 시각이 어긋나도 선이 이어지게 하고,
 * 같은 센서의 점이 GAP_MS 넘게 떨어지면 그 사이에 빈 줄을 넣어 그 센서의 선만 끊는다.
 */
export function chartRows(points: VibrationPoint[], sensors: string[], metric: VibrationMetric): ChartRow[] {
  const byTime = new Map<number, ChartRow>()
  for (const p of points) {
    const t = timeOf(p)
    const row = byTime.get(t) ?? { t, values: {}, levels: {}, draw: {} }
    row.values[p.sensor_id] = p.features[metric]
    row.levels[p.sensor_id] = p.level
    byTime.set(t, row)
  }
  const measured = [...byTime.values()].sort((a, b) => a.t - b.t)

  const rows: ChartRow[] = []
  const lastSeen: Record<string, number> = {}
  for (const row of measured) {
    const gapStarts = sensors.filter((s) => s in row.values && s in lastSeen && row.t - lastSeen[s] > GAP_MS).map((s) => lastSeen[s])
    if (gapStarts.length) rows.push({ t: Math.min(...gapStarts) + 1, values: {}, levels: {}, draw: {} })
    rows.push(row)
    for (const s of Object.keys(row.values)) lastSeen[s] = row.t
  }

  for (const s of sensors) {
    const next: (ChartRow | null)[] = new Array(rows.length).fill(null)
    for (let i = rows.length - 2; i >= 0; i--) next[i] = s in rows[i + 1].values ? rows[i + 1] : next[i + 1]
    let prev: ChartRow | null = null
    for (let i = 0; i < rows.length; i++) {
      const row = rows[i]
      if (s in row.values) {
        row.draw[s] = row.values[s]
        prev = row
        continue
      }
      const after = next[i]
      const a = prev?.values[s]
      const b = after?.values[s]
      row.draw[s] =
        prev && after && typeof a === 'number' && typeof b === 'number' && after.t - prev.t <= GAP_MS
          ? a + ((b - a) * (row.t - prev.t)) / (after.t - prev.t)
          : null
    }
  }
  return rows
}

/** y 축 끝을 읽기 쉬운 값(1·2·2.5·5·10 × 10ⁿ)으로 올린다. 0 이하면 1 */
export function niceCeil(x: number): number {
  if (!(x > 0)) return 1
  const mag = 10 ** Math.floor(Math.log10(x))
  for (const m of [1, 2, 2.5, 5, 10]) if (x <= m * mag + 1e-9) return +(m * mag).toPrecision(12)
  return 10 * mag
}

/** 가장 늦은 점의 임계값. 서버가 주지 않으면(명세 변경안 반영 전) null */
export function latestThreshold(points: VibrationPoint[]): number | null {
  for (let i = points.length - 1; i >= 0; i--) {
    const v = points[i].features.threshold
    if (typeof v === 'number') return v
  }
  return null
}
