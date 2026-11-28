// mock 진동 요약. 게이트웨이처럼 등속 구간마다 센서 S_A·S_B 샘플을 하나씩 만들고(6.4),
// 서버처럼 정상 단계는 센서마다 10초에 1개만 저장해 진동 기록(6.5)으로 돌려준다.
// 값은 시각에서 정해지므로 새로 고쳐도 같은 그래프가 나온다. 약 8분마다 이상 구간이 한 번 온다.
import type { EquipmentSummary, EquipmentVibration, VibrationHistory, VibrationLevel, VibrationPoint } from '../api/types'
import { EQUIPMENT_ID, kstIso } from './fixtures'

/** 등속 구간 하나의 길이. 실제는 운전 속도에 따라 5~10초 (6.4) */
export const SEGMENT_MS = 7_000
const THRESHOLD = 3.0
/** 이 점수 이상이 연속 3번이면 CRITICAL (6.4 level) */
const CONSECUTIVE_FOR_CRITICAL = 3
/** 정상 샘플은 센서마다 이 간격으로만 저장한다 (6.4, C-1) */
const NORMAL_KEEP_MS = 10_000
/** 6.5 최대 범위보다 조금 길게 둔다 */
const KEEP_MS = 65 * 60_000
const SENSORS = ['S_A', 'S_B'] as const
type Sensor = (typeof SENSORS)[number]
/** 이상 구간: EPISODE_EVERY 구간마다 EPISODE_LEN 구간 */
const EPISODE_EVERY = 70
const EPISODE_LEN = 12
/** 주의만 한 번 찍고 돌아오는 구간 (연속 3번이 안 됨) */
const BLIP_EVERY = 23

interface Stored {
  t: number
  point: VibrationPoint
}

/** 0~1 사이 고정 잡음 */
const noise = (i: number, salt: number) => {
  const x = Math.sin(i * 12.9898 + salt * 78.233) * 43758.5453
  return x - Math.floor(x)
}

/** 구간 번호 i 의 센서 점수와 가속도 RMS */
function measure(i: number, sensor: Sensor) {
  const salt = sensor === 'S_A' ? 1 : 2
  const base = 1.0 + 0.5 * noise(i, salt)
  const p = i % EPISODE_EVERY
  // 앞 4구간 동안 오르고 끝 3구간 동안 내려온다
  const envelope = p < EPISODE_LEN ? Math.min(1, (p + 1) / 4, (EPISODE_LEN - p) / 3) : 0
  const blip = i % BLIP_EVERY === 0 && envelope === 0 && sensor === 'S_A' ? 2.3 : 0
  // 모터 쪽(S_A)이 크게 오른다 (change_ratio_ab > 1)
  const score = base + blip + envelope * (sensor === 'S_A' ? 7.5 : 2.4)
  const acc = 0.38 + 0.05 * noise(i, salt + 10) + 0.07 * (score - 1)
  return { score: +score.toFixed(3), acc: +acc.toFixed(4) }
}

const stored: Stored[] = []
/** 센서마다 임계값을 연속으로 넘은 횟수 */
const consecutive: Record<Sensor, number> = { S_A: 0, S_B: 0 }
const lastNormalKept: Record<Sensor, number> = { S_A: -Infinity, S_B: -Infinity }
/** 마지막으로 만든 구간 번호 */
let lastSegment = Math.floor((Date.now() - KEEP_MS) / SEGMENT_MS)
let latest: { level: VibrationLevel | null; measured_at: string } | null = null
/** 명세 변경안(-114) 필드(threshold, 메시지 samples)를 낼지. 기본은 지금 명세대로 내지 않는다 */
let extension = false

function sample(i: number, sensor: Sensor): VibrationPoint {
  const { score, acc } = measure(i, sensor)
  consecutive[sensor] = score >= THRESHOLD ? consecutive[sensor] + 1 : 0
  const level: VibrationLevel =
    consecutive[sensor] === 0 ? 'NORMAL' : consecutive[sensor] >= CONSECUTIVE_FOR_CRITICAL ? 'CRITICAL' : 'WARNING'
  return {
    sensor_id: sensor,
    measured_at: kstIso(i * SEGMENT_MS),
    source: 'MOCK',
    level,
    operating: { shaft_rps: 2.0, direction: i % 2 === 0 ? '+' : '-' },
    features: { acc_rms_total: acc, anomaly_score: score, threshold: THRESHOLD },
  }
}

/** 서버처럼 저장한다: 정상은 센서마다 10초에 1개, 주의·경고는 모두 */
function keep(point: VibrationPoint) {
  const t = Date.parse(point.measured_at)
  const sensor = point.sensor_id as Sensor
  if (point.level === 'NORMAL') {
    if (t - lastNormalKept[sensor] < NORMAL_KEEP_MS) return
    lastNormalKept[sensor] = t
  }
  stored.push({ t, point })
}

const LEVEL_RANK: Record<VibrationLevel, number> = { NORMAL: 0, WARNING: 1, CRITICAL: 2 }
const worst = (points: VibrationPoint[]) =>
  points.reduce<VibrationLevel | null>((w, p) => (p.level && (!w || LEVEL_RANK[p.level] > LEVEL_RANK[w]) ? p.level : w), null)

/** 변경안을 끈 동안은 지금 명세 모양으로 낸다 (threshold 없음) */
function present(point: VibrationPoint): VibrationPoint {
  if (extension) return point
  const { acc_rms_total, anomaly_score } = point.features
  return { ...point, features: { acc_rms_total, anomaly_score } }
}

/**
 * now 까지 끝난 구간을 만들고, 마지막 구간의 equipment.vibration 메시지를 돌려준다.
 * 새 구간이 없으면 null. 연결이 없던 동안의 구간도 만들어 두므로 다시 읽으면 빈틈이 없다.
 */
export function advanceVibration(now = Date.now()): EquipmentVibration | null {
  const upTo = Math.floor(now / SEGMENT_MS)
  let batch: VibrationPoint[] = []
  for (let i = lastSegment + 1; i <= upTo; i++) {
    batch = SENSORS.map((s) => sample(i, s))
    batch.forEach(keep)
  }
  if (upTo <= lastSegment) return null
  lastSegment = upTo
  while (stored.length && stored[0].t < now - KEEP_MS) stored.shift()
  latest = { level: worst(batch), measured_at: batch[0].measured_at }
  return {
    equipment_id: EQUIPMENT_ID,
    ...latest,
    ...(extension && { samples: batch.map(present) }),
  }
}

/** 6.1 vibration. 받은 적이 없으면 null */
export function latestVibration(): EquipmentSummary['vibration'] {
  advanceVibration()
  return latest
}

/**
 * 6.5 진동 기록. 센서·측정 시각 순이고, 센서마다 점이 maxPoints 보다 많으면
 * 범위를 같은 간격으로 나눠 구간마다 마지막 점 1개를 남긴다 (백엔드 VibrationService.thin 과 같은 규칙)
 */
export function vibrationHistory(from: number, to: number, sensorId: string | undefined, maxPoints: number): VibrationHistory {
  advanceVibration()
  const span = Math.max(1, to - from)
  const samples = SENSORS.filter((s) => !sensorId || s === sensorId).flatMap((sensor) => {
    const points = stored.filter((x) => x.point.sensor_id === sensor && x.t >= from && x.t <= to)
    if (points.length <= maxPoints) return points.map((x) => present(x.point))
    const kept: Stored[] = []
    let bucket = -1
    for (const x of points) {
      const b = Math.min(maxPoints - 1, Math.floor(((x.t - from) * maxPoints) / span))
      if (b === bucket) kept[kept.length - 1] = x
      else {
        kept.push(x)
        bucket = b
      }
    }
    return kept.map((x) => present(x.point))
  })
  return { equipment_id: EQUIPMENT_ID, from: kstIso(from), to: kstIso(to), samples }
}

export const vibrationExtension = {
  get: () => extension,
  set: (on: boolean) => {
    extension = on
  },
}
