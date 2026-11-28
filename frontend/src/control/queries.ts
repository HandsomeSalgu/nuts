// 화면이 그때그때 HTTP 로 읽는 것 (작업 상세·이력·목록, 진동 기록). task.updated 가 오면 다시 읽는다.
import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/http'
import type {
  AnomalyEvent,
  AnomalyQuery,
  Intervention,
  MetricsRange,
  MetricsSummary,
  Page,
  RobotEvent,
  RobotEventQuery,
  TaskDetail,
  TaskHistory,
  TaskQuery,
  TaskSummary,
  VibrationPoint,
} from '../api/types'
import { useControlContext } from './useControl'
import { kstIso, lastTime, mergePoints } from './vibration'

export interface Loaded<T> {
  data?: T
  /** 화면에 그대로 보여 줄 오류 (API 2.3 detail) */
  error?: string
  loading: boolean
}

/** 화면에 보일 오류 글 (API 2.3 detail) */
export const errorMessage = (e: unknown) => (e instanceof ApiError ? e.problem.detail : e instanceof Error ? e.message : String(e))

/** key 가 바뀔 때마다 다시 읽는다. 앞선 요청의 응답이 늦게 와도 덮어쓰지 않는다 */
function useLoad<T>(load: () => Promise<T>, key: unknown): Loaded<T> & { reload: () => void } {
  const [state, setState] = useState<Loaded<T>>({ loading: true })
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    let live = true
    setState((s) => ({ ...s, loading: true }))
    load().then(
      (data) => live && setState({ data, loading: false }),
      (e) => live && setState((s) => ({ ...s, error: errorMessage(e), loading: false })),
    )
    return () => {
      live = false
    }
    // load 는 매번 새로 만들어지므로 key 로만 다시 읽는다
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, nonce])

  return { ...state, reload: () => setNonce((n) => n + 1) }
}

/** 작업 상세(4.2)와 타임라인(4.4). 그 작업의 task.updated 가 오면 다시 읽는다 */
export function useTask(id: number) {
  const { state, source } = useControlContext()
  const summary = state.tasks[id]
  return useLoad<{ task: TaskDetail; history: TaskHistory }>(
    () => Promise.all([source.getTask(id), source.getTaskHistory(id)]).then(([task, history]) => ({ task, history })),
    `${id}|${summary?.status}|${summary?.current_step}|${JSON.stringify(summary?.review)}|${JSON.stringify(summary?.inspection)}|${state.synced}`,
  )
}

/** 작업 목록(4.3). 어떤 작업이든 바뀌면 다시 읽는다 */
export function useTasks(query: TaskQuery): Loaded<Page<TaskSummary>> & { reload: () => void } {
  const { state, source } = useControlContext()
  return useLoad(() => source.listTasks(query), `${JSON.stringify(query)}|${taskVersion(state.tasks)}|${state.synced}`)
}

/** 작업 목록이 바뀌었는지 볼 값. task.updated 마다 바뀐다 */
const taskVersion = (tasks: Record<number, TaskSummary>) =>
  Object.values(tasks)
    .map((t) => `${t.id}:${t.status}:${t.current_step}:${t.review ? 1 : 0}:${t.inspection?.open ? 1 : 0}`)
    .join(',')

/** 이상 이벤트 목록(7.2). anomaly.created 가 오면 다시 읽는다 */
export function useAnomalyEvents(query: AnomalyQuery): Loaded<Page<AnomalyEvent>> & { reload: () => void } {
  const { state, source } = useControlContext()
  return useLoad(
    () => source.listAnomalyEvents(query),
    `${JSON.stringify(query)}|${state.lastAnomaly?.id}|${state.synced}`,
  )
}

/**
 * 로봇 연결·정지 기록(8.3). 따로 알려 주는 실시간 메시지가 없어, 그 로봇의 연결 상태나 모드가 바뀌면 다시 읽는다
 * (끊김·연결은 robot.link, 정지·고장은 robot.status 의 mode 로 드러난다)
 */
export function useRobotEvents(robotId: string, query: RobotEventQuery): Loaded<Page<RobotEvent>> & { reload: () => void } {
  const { state, source } = useControlContext()
  const robot = state.robots[robotId]
  return useLoad(
    () => source.listRobotEvents(robotId, query),
    `${robotId}|${JSON.stringify(query)}|${robot?.connected}|${robot?.mode}|${state.synced}`,
  )
}

/**
 * 서버 밖 개입 기록(4.9). 끝난 작업에만 남길 수 있어 작업 상태가 바뀌면 다시 읽는다.
 * 기록을 남겨도 알려 주는 실시간 메시지가 없어, 그 밖에는 화면의 새로 고침(reload)으로 읽는다
 */
export function useInterventions(taskId: number): Loaded<Intervention[]> & { reload: () => void } {
  const { state, source } = useControlContext()
  return useLoad(() => source.listInterventions(taskId), `${taskId}|${state.tasks[taskId]?.status}|${state.synced}`)
}

/**
 * 검증 요약(4.12). 기간이 바뀌면 다시 읽는다. 서버가 부를 때마다 계산하는 값이라 작업이 바뀔 때마다 읽지는 않고,
 * 화면의 조회 버튼(reload)으로 다시 읽는다
 */
export function useMetricsSummary(range: MetricsRange): Loaded<MetricsSummary> & { reload: () => void } {
  const { source } = useControlContext()
  return useLoad(() => source.getMetricsSummary(range), `${range.from}|${range.to}`)
}

/**
 * 작업을 만든 이상 이벤트 하나. 7.2 에 ID 로 찾는 API 가 없어, 그 설비에서 작업 생성 시각까지 감지된 것을
 * 늦은 순으로 읽어 ID 로 고른다. 이벤트를 받자마자 작업을 만들므로 보통 첫 항목이다.
 * 게이트웨이 시계가 조금 빠를 수 있어 1분 여유를 둔다.
 */
export function useAnomalyEvent(task: { anomaly_event_id: number | null; equipment_id: string; created_at: string }) {
  const { source } = useControlContext()
  const id = task.anomaly_event_id
  return useLoad<AnomalyEvent | null>(
    () =>
      id === null
        ? Promise.resolve(null)
        : source
            .listAnomalyEvents({ equipment_id: task.equipment_id, to: plusMinute(task.created_at), size: 20 })
            .then((page) => page.items.find((a) => a.id === id) ?? null),
    `${id}|${task.equipment_id}|${task.created_at}`,
  )
}

/** 진동 그래프의 x 축을 지금 시각으로 밀어 가는 간격 */
const VIBRATION_SLIDE_MS = 5_000

export interface VibrationHistoryState {
  /** 측정 시각 순 (mergePoints) */
  points: VibrationPoint[]
  /** 그래프 x 축 범위 (ms). 끝은 지금, 시작은 끝에서 rangeMs 앞 */
  from: number
  to: number
  loading: boolean
  /** 범위를 읽지 못한 이유 (API 2.3 detail) */
  error?: string
  /** 이어 읽기가 실패한 이유. 다음 equipment.vibration 때 다시 읽는다 */
  liveError?: string
  reload: () => void
}

/**
 * 설비 진동 기록 (6.5). 처음, 범위를 바꿀 때, 다시 연결했을 때 rangeMs 만큼 읽고
 * equipment.vibration 이 오면 점을 이어 붙인다 (6.5 "실시간 갱신은 10장으로 받는다").
 * - 메시지에 samples 가 있으면(명세 변경안 -114) 그것을 붙인다.
 * - 없으면(지금 명세) 마지막 점부터 6.5 로 이어 읽는다. to 를 비워 서버 시각까지 읽게 한다.
 * 범위 밖으로 밀려난 점은 버린다. 설비가 바뀌면 화면에서 key 로 새로 만든다.
 */
export function useVibrationHistory(equipmentId: string, rangeMs: number): VibrationHistoryState {
  const { state, source } = useControlContext()
  const [points, setPoints] = useState<VibrationPoint[]>([])
  const [status, setStatus] = useState<{ loading: boolean; error?: string; liveError?: string }>({ loading: true })
  const [now, setNow] = useState(() => Date.now())
  const [nonce, setNonce] = useState(0)
  const pointsRef = useRef(points)
  const rangeRef = useRef(rangeMs)
  const latest = state.vibration[equipmentId]

  useEffect(() => {
    pointsRef.current = points
  }, [points])

  // 범위 전체를 읽는다. 다시 연결하면(synced) 끊긴 동안의 점까지 다시 읽는다
  useEffect(() => {
    let live = true
    rangeRef.current = rangeMs
    const to = Date.now()
    const from = to - rangeMs
    setNow(to)
    setStatus({ loading: true })
    source.getVibration(equipmentId, { from: kstIso(from), to: kstIso(to) }).then(
      (h) => {
        if (!live) return
        setPoints(mergePoints([], h.samples, from))
        setStatus({ loading: false })
      },
      (e) => live && setStatus({ loading: false, error: errorMessage(e) }),
    )
    return () => {
      live = false
    }
  }, [source, equipmentId, rangeMs, state.synced, nonce])

  // 새 진동 요약을 이어 붙인다
  useEffect(() => {
    if (!latest) return
    const cutoff = () => Date.now() - rangeRef.current
    if (latest.samples) {
      const samples = latest.samples
      setPoints((p) => mergePoints(p, samples, cutoff()))
      setNow(Date.now())
      return
    }
    let live = true
    const since = Math.max(lastTime(pointsRef.current) ?? 0, cutoff())
    source.getVibration(equipmentId, { from: kstIso(since) }).then(
      (h) => {
        if (!live) return
        setPoints((p) => mergePoints(p, h.samples, cutoff()))
        setNow(Date.now())
        setStatus((s) => (s.liveError ? { ...s, liveError: undefined } : s))
      },
      (e) => live && setStatus((s) => ({ ...s, liveError: errorMessage(e) })),
    )
    return () => {
      live = false
    }
  }, [source, equipmentId, latest])

  // 새 점이 없어도 x 축을 지금으로 밀고, 범위 밖 점을 버린다
  useEffect(() => {
    const timer = setInterval(() => {
      const n = Date.now()
      setNow(n)
      setPoints((p) => (p.length && Date.parse(p[0].measured_at) < n - rangeRef.current ? mergePoints(p, [], n - rangeRef.current) : p))
    }, VIBRATION_SLIDE_MS)
    return () => clearInterval(timer)
  }, [])

  // 게이트웨이 시계가 조금 빠르면 점이 지금보다 늦을 수 있어 끝을 늘린다
  const to = Math.max(now, lastTime(points) ?? now)
  return { points, from: to - rangeMs, to, ...status, reload: () => setNonce((n) => n + 1) }
}

/** ISO-8601(+09:00) 에 1분을 더한다. 오프셋을 지켜야 서버가 받는다 (4.3) */
function plusMinute(iso: string) {
  const offset = iso.match(/([+-]\d{2}:\d{2}|Z)$/)?.[1] ?? '+09:00'
  const sign = offset === 'Z' ? 0 : offset[0] === '-' ? -1 : 1
  const minutes = offset === 'Z' ? 0 : sign * (Number(offset.slice(1, 3)) * 60 + Number(offset.slice(4, 6)))
  const local = new Date(Date.parse(iso) + 60_000 + minutes * 60_000).toISOString().replace(/Z$/, '')
  return `${local}${offset === 'Z' ? '+00:00' : offset}`
}
