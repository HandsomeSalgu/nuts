import { useState } from 'react'
import type { CsvFile, MetricsCsvKind, MetricsRange, MetricsSummary } from '../api/types'
import { Badge, Empty, ErrorText, Panel } from '../components'
import { GOAL_LABEL, GOAL_RATE, GOAL_TONE, GOAL_TRIALS, defaultRange, fmtRate, fmtSeconds, goalState, parseRange } from '../control/metrics'
import { errorMessage, useMetricsSummary } from '../control/queries'
import { useControlContext } from '../control/useControl'
import { fmtIsoDay } from '../labels'

/** 받은 파일을 브라우저의 내려받기로 넘긴다 */
function save(file: CsvFile) {
  const url = URL.createObjectURL(file.blob)
  const a = document.createElement('a')
  a.href = url
  a.download = file.filename
  a.click()
  // 내려받기가 시작된 뒤에 주소를 지운다
  setTimeout(() => URL.revokeObjectURL(url), 1_000)
}

const CSV: { kind: MetricsCsvKind; label: string; hint: string }[] = [
  { kind: 'trials', label: '회차 표 내려받기', hint: '1행 = 작업 1건. 판정과 판정 이유, 개입 횟수가 들어 있습니다' },
  { kind: 'steps', label: '단계 표 내려받기', hint: '1행 = 단계 시도 1번. 단계별 결과와 소요 시간이 들어 있습니다' },
]

/** 회차 표·단계 표 내려받기 (API 4.10, 4.11). 요약과 같은 기간으로 받는다 */
function Downloads({ range }: { range: MetricsRange }) {
  const { source } = useControlContext()
  const [busy, setBusy] = useState<MetricsCsvKind | null>(null)
  const [error, setError] = useState<string>()

  const download = (kind: MetricsCsvKind) => {
    setBusy(kind)
    setError(undefined)
    source.downloadMetricsCsv(kind, range).then(
      (file) => {
        save(file)
        setBusy(null)
      },
      (e) => {
        setError(errorMessage(e))
        setBusy(null)
      },
    )
  }

  return (
    <Panel title="CSV 내려받기">
      <p className="meta">엑셀에서 바로 열립니다. 위에서 조회한 기간 그대로 받습니다.</p>
      <ul className="plain">
        {CSV.map((c) => (
          <li key={c.kind} className="filters">
            <button onClick={() => download(c.kind)} disabled={busy !== null}>
              {busy === c.kind ? '받는 중…' : c.label}
            </button>
            <span className="meta">{c.hint}</span>
          </li>
        ))}
      </ul>
      {error && <ErrorText>내려받지 못했습니다: {error}</ErrorText>}
    </Panel>
  )
}

/** 요약 숫자 (4.12) */
function Kpis({ summary }: { summary: MetricsSummary }) {
  const goal = goalState(summary)
  const v = summary.verdicts
  return (
    <div className="kpis">
      <div className="kpi">
        <span className="kpi-label">회차</span>
        <span className="kpi-value">{summary.trials}</span>
        <span className="kpi-note">{summary.trials < GOAL_TRIALS ? `목표는 ${GOAL_TRIALS}회 기준` : ' '}</span>
      </div>
      <div className={`kpi ${goal === 'missed' ? 'kpi-warn' : ''}`}>
        <span className="kpi-label">통합 성공률</span>
        <span className="kpi-value">{fmtRate(summary.success_rate)}</span>
        <span className="kpi-note tags">
          {goal !== 'empty' && <Badge tone={GOAL_TONE[goal]}>{GOAL_LABEL[goal]}</Badge>}
          목표 {GOAL_RATE * 100}% 이상
        </span>
      </div>
      <div className="kpi">
        <span className="kpi-label">성공</span>
        <span className="kpi-value">{v.success}</span>
        <span className="kpi-note">부분성공 {v.partial}</span>
      </div>
      <div className={`kpi ${v.failure > 0 ? 'kpi-warn' : ''}`}>
        <span className="kpi-label">실패</span>
        <span className="kpi-value">{v.failure}</span>
        <span className="kpi-note">{' '}</span>
      </div>
      <div className={`kpi ${v.pending > 0 ? 'kpi-warn' : ''}`}>
        <span className="kpi-label">판정 대기</span>
        <span className="kpi-value">{v.pending}</span>
        <span className="kpi-note">{v.pending > 0 ? '결과 확인이나 작업 종료 전' : ' '}</span>
      </div>
      <div className="kpi">
        <span className="kpi-label">로봇 자동 재시도</span>
        <span className="kpi-value">{summary.retries}</span>
        <span className="kpi-note">{' '}</span>
      </div>
    </div>
  )
}

/** 단계 묶음별 결과 (4.12 groups). 성공률과 시간은 실측 시도로만 낸다 */
function Groups({ summary }: { summary: MetricsSummary }) {
  return (
    <Panel title="단계 묶음별 결과">
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>묶음</th>
              <th>시도</th>
              <th>stub</th>
              <th>실측</th>
              <th>실측 성공</th>
              <th>실측 성공률</th>
              <th>평균 시간</th>
              <th>최대 시간</th>
              <th>자동 재시도</th>
            </tr>
          </thead>
          <tbody>
            {summary.groups.map((g) => {
              const m = g.measured
              return (
                <tr key={g.group}>
                  <td>{g.name}</td>
                  <td className="num">{g.attempts}</td>
                  <td className="num">{g.stub_attempts}</td>
                  {m ? (
                    <>
                      <td className="num">{m.attempts}</td>
                      <td className="num">
                        {m.succeeded} / {m.ended}
                      </td>
                      <td className="num">{fmtRate(m.success_rate)}</td>
                      <td className="num">{fmtSeconds(m.avg_seconds)}</td>
                      <td className="num">{fmtSeconds(m.max_seconds)}</td>
                      <td className="num">{m.retries}</td>
                    </>
                  ) : (
                    <td colSpan={6} className="sub">
                      {g.attempts === 0 ? '시도 없음' : '실측 없음 (stub 시도뿐)'}
                    </td>
                  )}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="meta">실측 성공은 "성공 / 결과가 나온 시도"입니다. 시간은 성공한 시도 중 로봇이 시작·끝 시각을 보고한 것으로 냅니다.</p>
    </Panel>
  )
}

/** 검증 요약과 CSV 내려받기 (NFR-01, API 4.10~4.12). 회차 = 측정 기간에 만든 작업 */
export default function Metrics() {
  const [input, setInput] = useState(() => defaultRange(Date.now()))
  const [range, setRange] = useState<MetricsRange>(() => {
    const first = parseRange(defaultRange(Date.now()))
    return 'range' in first ? first.range : { from: '', to: '' }
  })
  const [inputError, setInputError] = useState<string>()
  const summary = useMetricsSummary(range)

  const search = (next = input) => {
    const parsed = parseRange(next)
    if ('error' in parsed) {
      setInputError(parsed.error)
      return
    }
    setInputError(undefined)
    // 같은 기간을 다시 눌러도 새로 읽는다
    if (parsed.range.from === range.from && parsed.range.to === range.to) summary.reload()
    else setRange(parsed.range)
  }

  const today = () => {
    const next = defaultRange(Date.now())
    setInput(next)
    search(next)
  }

  return (
    <div className="page">
      <Panel title="측정 기간">
        <form
          className="filters"
          onSubmit={(e) => {
            e.preventDefault()
            search()
          }}
        >
          <label>
            시작
            <input type="datetime-local" value={input.from} onChange={(e) => setInput({ ...input, from: e.target.value })} />
          </label>
          <label>
            끝
            <input type="datetime-local" value={input.to} onChange={(e) => setInput({ ...input, to: e.target.value })} />
          </label>
          <button type="submit" className="ok" disabled={summary.loading}>
            조회
          </button>
          <button type="button" onClick={today} disabled={summary.loading}>
            오늘 0시부터 지금
          </button>
        </form>
        <p className="meta">이 기간에 만든 작업이 회차입니다 (시작 이상, 끝 미만, 한국 시각). 측정 시간에는 측정 외 작업을 만들지 않습니다.</p>
        {inputError && <ErrorText>{inputError}</ErrorText>}
      </Panel>

      {summary.error ? (
        <ErrorText>요약을 읽지 못했습니다: {summary.error}</ErrorText>
      ) : !summary.data ? (
        <Empty>불러오는 중…</Empty>
      ) : (
        <>
          <p className="meta">
            {fmtIsoDay(summary.data.from)} ~ {fmtIsoDay(summary.data.to)} 기준{summary.loading && ' · 다시 읽는 중…'}
          </p>
          <Kpis summary={summary.data} />
          <Groups summary={summary.data} />
        </>
      )}

      <Downloads range={range} />
    </div>
  )
}
