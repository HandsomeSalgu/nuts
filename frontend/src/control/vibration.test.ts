import { describe, expect, it } from 'vitest'
import type { VibrationLevel, VibrationPoint } from '../api/types'
import { chartRows, kstIso, lastTime, latestThreshold, levelSpans, mergePoints, niceCeil, sensorsOf } from './vibration'

const T0 = Date.parse('2026-11-12T10:00:00.000+09:00')
const sec = (s: number) => T0 + s * 1000

function point(sensor: string, s: number, level: VibrationLevel | null = 'NORMAL', score = 1, threshold?: number): VibrationPoint {
  return {
    sensor_id: sensor,
    measured_at: kstIso(sec(s)),
    source: 'MOCK',
    level,
    operating: { shaft_rps: 2, direction: '+' },
    features: { acc_rms_total: 0.4, anomaly_score: score, ...(threshold !== undefined && { threshold }) },
  }
}

describe('kstIso', () => {
  it('KST 오프셋을 붙인다 (API 2.2)', () => {
    expect(kstIso(Date.parse('2026-11-12T01:00:00.000Z'))).toBe('2026-11-12T10:00:00.000+09:00')
  })
})

describe('mergePoints', () => {
  it('같은 센서·시각은 새 값으로 바꾸고 시각 순으로 둔다', () => {
    const merged = mergePoints([point('S_A', 10, 'NORMAL', 1), point('S_B', 0)], [point('S_A', 10, 'WARNING', 4), point('S_A', 5)], sec(0))
    expect(merged.map((p) => `${p.sensor_id}@${(Date.parse(p.measured_at) - T0) / 1000}`)).toEqual(['S_B@0', 'S_A@5', 'S_A@10'])
    expect(merged[2].level).toBe('WARNING')
  })

  it('다른 오프셋으로 적은 같은 시각도 같은 점으로 본다', () => {
    const utc = { ...point('S_A', 10), measured_at: new Date(sec(10)).toISOString() }
    expect(mergePoints([point('S_A', 10)], [utc], sec(0))).toHaveLength(1)
  })

  it('범위 시작보다 이른 점은 버린다', () => {
    expect(mergePoints([point('S_A', 0), point('S_A', 20)], [], sec(10)).map((p) => p.measured_at)).toEqual([kstIso(sec(20))])
  })
})

describe('lastTime, sensorsOf', () => {
  it('가장 늦은 시각과 센서 목록', () => {
    const points = [point('S_B', 5), point('S_A', 30), point('S_A', 10)]
    expect(lastTime(points)).toBe(sec(30))
    expect(lastTime([])).toBeNull()
    expect(sensorsOf(points)).toEqual(['S_A', 'S_B'])
  })
})

describe('levelSpans', () => {
  it('같은 시각은 가장 심한 단계로 보고, 다음 정상 시각에서 끝낸다', () => {
    const points = [
      point('S_A', 0),
      point('S_B', 0),
      point('S_A', 7, 'WARNING'),
      point('S_B', 7),
      point('S_A', 14, 'WARNING'),
      point('S_B', 14),
      point('S_A', 21),
      point('S_B', 21),
    ]
    expect(levelSpans(points)).toEqual([{ from: sec(7), to: sec(21), level: 'WARNING' }])
  })

  it('주의에서 경고로 바뀌면 나눈다', () => {
    const points = [point('S_A', 0, 'WARNING'), point('S_A', 7, 'WARNING'), point('S_A', 14, 'CRITICAL'), point('S_A', 21, 'CRITICAL'), point('S_A', 28)]
    expect(levelSpans(points)).toEqual([
      { from: sec(0), to: sec(14), level: 'WARNING' },
      { from: sec(14), to: sec(28), level: 'CRITICAL' },
    ])
  })

  it('아직 끝나지 않은 구간은 마지막 측정 시각까지', () => {
    expect(levelSpans([point('S_A', 0), point('S_A', 7, 'CRITICAL'), point('S_A', 14, 'CRITICAL')])).toEqual([
      { from: sec(7), to: sec(14), level: 'CRITICAL' },
    ])
  })

  it('기준선이 없는(level null) 시각에서 끊는다', () => {
    expect(levelSpans([point('S_A', 0, 'WARNING'), point('S_A', 7, null)])).toEqual([{ from: sec(0), to: sec(7), level: 'WARNING' }])
  })
})

describe('chartRows', () => {
  const at = (s: number) => sec(s)

  it('같은 시각의 센서 값을 한 줄로 묶는다', () => {
    const rows = chartRows([point('S_A', 0, 'NORMAL', 1), point('S_B', 0, 'WARNING', 4)], ['S_A', 'S_B'], 'anomaly_score')
    expect(rows).toEqual([
      { t: at(0), values: { S_A: 1, S_B: 4 }, levels: { S_A: 'NORMAL', S_B: 'WARNING' }, draw: { S_A: 1, S_B: 4 } },
    ])
  })

  it('한 센서만 있는 시각은 다른 센서를 앞뒤 사이로 이어 그린다 (실제 값은 없다)', () => {
    const rows = chartRows(
      [point('S_A', 0, 'NORMAL', 1), point('S_B', 0, 'NORMAL', 1), point('S_B', 7, 'WARNING', 4), point('S_A', 10, 'NORMAL', 2), point('S_B', 10, 'NORMAL', 1)],
      ['S_A', 'S_B'],
      'anomaly_score',
    )
    const mid = rows.find((r) => r.t === at(7))!
    expect('S_A' in mid.values).toBe(false)
    expect(mid.draw.S_A).toBeCloseTo(1.7)
    expect(mid.draw.S_B).toBe(4)
  })

  it('같은 센서의 점이 30초 넘게 떨어지면 그 센서만 끊는다', () => {
    const rows = chartRows(
      [point('S_A', 0), point('S_B', 0), point('S_B', 20), point('S_B', 40), point('S_A', 40)],
      ['S_A', 'S_B'],
      'anomaly_score',
    )
    const gap = rows.find((r) => Object.keys(r.values).length === 0)!
    expect(gap.t).toBe(at(0) + 1)
    expect(gap.draw.S_A).toBeNull()
    expect(gap.draw.S_B).not.toBeNull()
    expect(rows.find((r) => r.t === at(20))!.draw.S_A).toBeNull()
  })

  it('고른 값을 쓰고, 없는 값(null)은 그대로 둔다', () => {
    const noBaseline = { ...point('S_A', 0, null), features: { acc_rms_total: 0.5, anomaly_score: null } }
    expect(chartRows([noBaseline], ['S_A'], 'acc_rms_total')[0].values.S_A).toBe(0.5)
    expect(chartRows([noBaseline], ['S_A'], 'anomaly_score')[0].draw.S_A).toBeNull()
  })
})

describe('niceCeil', () => {
  it('읽기 쉬운 값으로 올린다', () => {
    expect([8.9, 3.45, 2.1, 1, 0.62, 0.031].map(niceCeil)).toEqual([10, 5, 2.5, 1, 1, 0.05])
    expect(niceCeil(0)).toBe(1)
  })
})

describe('latestThreshold', () => {
  it('가장 늦은 점의 임계값, 없으면 null (명세 변경안 반영 전)', () => {
    expect(latestThreshold([point('S_A', 0, 'NORMAL', 1, 2.5), point('S_A', 7, 'NORMAL', 1, 3)])).toBe(3)
    expect(latestThreshold([point('S_A', 0, 'NORMAL', 1, 2.5), point('S_A', 7)])).toBe(2.5)
    expect(latestThreshold([point('S_A', 0)])).toBeNull()
  })
})
