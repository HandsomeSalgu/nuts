// 설비 진동 그래프 (FE -114, API 6.5·10.2). 센서마다 선 하나, y 축은 하나(이상 점수 또는 가속도 RMS).
// 주의·경고는 구간 배경과 점으로, 글자(범례·툴팁·표)로도 함께 보여 색만으로 구분하지 않는다.
// 색: 센서는 --series-1·2 (팔레트 검증 통과, index.css), 주의·경고는 --warn·--danger 로만 쓴다.
import { useMemo, useState } from 'react'
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { VibrationLevel } from './api/types'
import { Empty, ErrorText, Panel, VibrationBadge } from './components'
import { useVibrationHistory } from './control/queries'
import {
  chartRows,
  latestThreshold,
  niceCeil,
  levelSpans,
  sensorsOf,
  timeOf,
  type ChartRow,
  type VibrationMetric as Metric,
} from './control/vibration'
import { VIBRATION_LEVEL_LABEL } from './labels'

const METRICS: Record<Metric, { label: string; unit: string; digits: number }> = {
  anomaly_score: { label: '이상 점수', unit: '', digits: 2 },
  acc_rms_total: { label: '가속도 RMS', unit: 'm/s²', digits: 3 },
}

const RANGES = [
  { ms: 10 * 60_000, label: '최근 10분' },
  { ms: 30 * 60_000, label: '최근 30분' },
  { ms: 60 * 60_000, label: '최근 1시간' },
]

/** 센서 이름 (API 6.4 sensor_id, HW -61 확인 전) */
const SENSOR_NAME: Record<string, string> = { S_A: '모터 브래킷', S_B: '필로우 블록 B' }

/** 한 점짜리 주의·경고 구간도 보이게 넓히는 폭 */
const SPAN_PAD_MS = 2_000
/** 그래프 높이와 그 안의 그림 영역 높이 (위 여백 8, x 축 약 30 을 뺀 값). 이름표 겹침 계산에 쓴다 */
const CHART_PX = 280
const PLOT_PX = 242
/** 선 끝 이름표 사이 최소 간격 */
const LABEL_GAP_PX = 14
/** 표로 보기에 넣는 최근 시각 수 */
const TABLE_ROWS = 20

const seriesColor = (i: number) => `var(--series-${(i % 2) + 1})`
const levelColor = (level: VibrationLevel) => (level === 'CRITICAL' ? 'var(--danger)' : 'var(--warn)')

const timeFmt = new Intl.DateTimeFormat('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false })
const secondFmt = new Intl.DateTimeFormat('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })

type Row = ChartRow

const fmtValue = (v: number | null | undefined, metric: Metric) => (typeof v === 'number' ? v.toFixed(METRICS[metric].digits) : '-')

function LevelText({ level }: { level: VibrationLevel | null | undefined }) {
  if (level === undefined) return null
  if (level === null) return <span className="sub">기준선 없음</span>
  if (level === 'NORMAL') return <span className="sub">{VIBRATION_LEVEL_LABEL.NORMAL}</span>
  return <span style={{ color: levelColor(level), fontWeight: 600 }}>{VIBRATION_LEVEL_LABEL[level]}</span>
}

function ChartTooltip({ row, sensors, metric }: { row?: Row; sensors: string[]; metric: Metric }) {
  if (!row) return null
  return (
    <div className="viz-tooltip">
      <div className="sub">{secondFmt.format(row.t)}</div>
      {sensors.map((s, i) => (
        <div key={s} className="viz-tooltip-row">
          <span className="viz-key-line" style={{ background: seriesColor(i) }} />
          <strong className="num">{fmtValue(row.values[s], metric)}</strong>
          <span className="sub">{s}</span>
          <LevelText level={row.levels[s]} />
        </div>
      ))}
    </div>
  )
}

export function VibrationPanel({ equipmentId }: { equipmentId: string }) {
  const [rangeMs, setRangeMs] = useState(RANGES[0].ms)
  const [metric, setMetric] = useState<Metric>('anomaly_score')
  const history = useVibrationHistory(equipmentId, rangeMs)
  const { points, from, to } = history

  const sensors = useMemo(() => sensorsOf(points), [points])
  const rows = useMemo(() => chartRows(points, sensors, metric), [points, sensors, metric])
  const spans = useMemo(() => levelSpans(points), [points])
  const threshold = metric === 'anomaly_score' ? latestThreshold(points) : null
  const hasValues = points.some((p) => typeof p.features[metric] === 'number')
  const latest = points.length ? points[points.length - 1] : null
  // 임계값 선이 늘 보이게 y 축을 잡는다
  const yMax = niceCeil(
    Math.max(threshold !== null ? threshold * 1.15 : 0, ...points.map((p) => p.features[metric] ?? 0)),
  )

  const filters = (
    <div className="filters">
      <select value={metric} onChange={(e) => setMetric(e.target.value as Metric)} aria-label="그릴 값">
        {(Object.keys(METRICS) as Metric[]).map((m) => (
          <option key={m} value={m}>
            {METRICS[m].label}
          </option>
        ))}
      </select>
      <select value={rangeMs} onChange={(e) => setRangeMs(Number(e.target.value))} aria-label="범위">
        {RANGES.map((r) => (
          <option key={r.ms} value={r.ms}>
            {r.label}
          </option>
        ))}
      </select>
    </div>
  )

  let body
  if (history.error && !points.length) {
    body = <ErrorText>진동 기록을 읽지 못했습니다: {history.error}</ErrorText>
  } else if (history.loading && !points.length) {
    body = <Empty>진동 기록을 읽는 중입니다</Empty>
  } else if (!points.length) {
    body = <Empty>이 범위에 받은 진동 요약이 없습니다. 설비가 멈췄거나 등속 구간이 짧으면 오지 않습니다</Empty>
  } else if (!hasValues) {
    body =
      metric === 'anomaly_score' ? (
        <Empty>기준선이 없어 이상 점수가 없습니다. 위에서 가속도 RMS 를 고르면 진동 크기를 볼 수 있습니다</Empty>
      ) : (
        <Empty>이 범위의 진동 요약에 가속도 RMS 값이 없습니다</Empty>
      )
  } else {
    const lastIndex = Object.fromEntries(sensors.map((s) => [s, rows.map((r) => s in r.values).lastIndexOf(true)]))
    // 선 끝 이름표가 겹치지 않게 위에서부터 LABEL_GAP_PX 씩 띄운다
    const labelDy: Record<string, number> = {}
    let below = -Infinity
    for (const { s, y } of sensors
      .map((s) => ({ s, y: PLOT_PX - ((rows[lastIndex[s]]?.values[s] ?? 0) / yMax) * PLOT_PX }))
      .sort((a, b) => a.y - b.y)) {
      const placed = Math.max(y, below + LABEL_GAP_PX)
      labelDy[s] = 4 + placed - y
      below = placed
    }
    body = (
      <>
        <div className="viz-legend">
          {sensors.map((s, i) => (
            <span key={s}>
              <span className="viz-key-line" style={{ background: seriesColor(i) }} />
              {s} {SENSOR_NAME[s] ?? ''}
            </span>
          ))}
          <span>
            <span className="viz-key-dot" style={{ background: 'var(--warn)' }} />
            주의 구간
          </span>
          <span>
            <span className="viz-key-dot" style={{ background: 'var(--danger)' }} />
            경고 구간
          </span>
          {threshold !== null && (
            <span>
              <span className="viz-key-dash" />
              임계값 {threshold}
            </span>
          )}
        </div>
        <div
          className="viz-chart"
          role="img"
          aria-label={`${equipmentId} ${METRICS[metric].label} 그래프, ${timeFmt.format(from)}~${timeFmt.format(to)}. 최근 값은 아래 표로 볼 수 있습니다`}
        >
          <ResponsiveContainer width="100%" height={CHART_PX}>
            <LineChart data={rows} margin={{ top: 8, right: 44, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke="var(--line)" />
              {spans.map((sp) => (
                <ReferenceArea
                  key={`${sp.level}-${sp.from}`}
                  x1={sp.from === sp.to ? sp.from - SPAN_PAD_MS : sp.from}
                  x2={sp.from === sp.to ? sp.to + SPAN_PAD_MS : sp.to}
                  fill={sp.level === 'CRITICAL' ? 'var(--danger-soft)' : 'var(--warn-soft)'}
                  fillOpacity={1}
                  ifOverflow="hidden"
                />
              ))}
              <XAxis
                dataKey="t"
                type="number"
                scale="time"
                domain={[from, to]}
                allowDataOverflow
                tickFormatter={(t: number) => timeFmt.format(t)}
                tick={{ fill: 'var(--text-3)', fontSize: 12 }}
                stroke="var(--line-strong)"
                tickLine={false}
                minTickGap={40}
              />
              <YAxis
                domain={[0, yMax]}
                allowDataOverflow
                tickFormatter={(v: number) => v.toFixed(metric === 'acc_rms_total' ? 2 : 1)}
                tick={{ fill: 'var(--text-3)', fontSize: 12 }}
                axisLine={false}
                tickLine={false}
                width={44}
              />
              {threshold !== null && (
                <ReferenceLine
                  y={threshold}
                  stroke="var(--text-3)"
                  strokeDasharray="4 4"
                  label={{ value: `임계값 ${threshold}`, position: 'insideTopLeft', fill: 'var(--text-2)', fontSize: 12 }}
                />
              )}
              <Tooltip
                cursor={{ stroke: 'var(--line-strong)' }}
                isAnimationActive={false}
                content={(p) => <ChartTooltip row={p.payload?.[0]?.payload as Row | undefined} sensors={sensors} metric={metric} />}
              />
              {sensors.map((s, i) => (
                <Line
                  key={s}
                  type="linear"
                  dataKey={(r: Row) => r.draw[s] ?? null}
                  name={s}
                  stroke={seriesColor(i)}
                  strokeWidth={2}
                  isAnimationActive={false}
                  activeDot={false}
                  dot={(d: { cx?: number; cy?: number; index?: number; payload?: Row }) => {
                    const level = d.payload?.levels[s]
                    const real = d.payload && typeof d.payload.values[s] === 'number'
                    if (!real || (level !== 'WARNING' && level !== 'CRITICAL') || d.cx === undefined || d.cy === undefined) {
                      return <g key={`${s}-${d.index}`} />
                    }
                    return (
                      <circle key={`${s}-${d.index}`} cx={d.cx} cy={d.cy} r={4} fill={levelColor(level)} stroke="var(--surface)" strokeWidth={2} />
                    )
                  }}
                  label={(l: { x?: number | string; y?: number | string; index?: number }) =>
                    l.index === lastIndex[s] ? (
                      <text key={`${s}-label`} x={Number(l.x) + 6} y={Number(l.y)} dy={labelDy[s]} fill="var(--text-2)" fontSize={12} fontWeight={600}>
                        {s}
                      </text>
                    ) : (
                      <g key={`${s}-label-${l.index}`} />
                    )
                  }
                />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
        <details className="viz-table">
          <summary>표로 보기 (최근 {TABLE_ROWS}개 시각)</summary>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>측정 시각</th>
                  {sensors.map((s) => (
                    <th key={s}>
                      {s} {METRICS[metric].label}
                      {METRICS[metric].unit && ` (${METRICS[metric].unit})`}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows
                  .filter((r) => Object.keys(r.values).length)
                  .slice(-TABLE_ROWS)
                  .reverse()
                  .map((r) => (
                    <tr key={r.t}>
                      <td className="num">{secondFmt.format(r.t)}</td>
                      {sensors.map((s) => (
                        <td key={s} className="num">
                          {s in r.values ? (
                            <>
                              {fmtValue(r.values[s], metric)} <VibrationBadge level={r.levels[s] ?? null} />
                            </>
                          ) : (
                            '-'
                          )}
                        </td>
                      ))}
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        </details>
      </>
    )
  }

  return (
    <Panel title="진동" action={filters}>
      {body}
      {(latest || history.liveError) && (
        <p className="sub">
          {latest && `마지막 측정 ${secondFmt.format(timeOf(latest))}`}
          {history.liveError && ` · 새 값을 읽지 못했습니다 (${history.liveError}). 다음 측정 때 다시 읽습니다`}
        </p>
      )}
    </Panel>
  )
}
