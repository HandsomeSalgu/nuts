import { useEffect, useState } from 'react'
import { ROBOT_IDS } from './api/source'
import type { AnomalyEvent, Operator } from './api/types'
import { AuthWait, Login } from './Login'
import { useAuth } from './control/useAuth'
import { Empty } from './components'
import { useTasks } from './control/queries'
import { ControlContext, dataSource, useControl, useControlContext } from './control/useControl'
import { ANOMALY_DISPOSITION_LABEL, fmtIso } from './labels'
import { mockControls } from './mock/fakeServer'
import Dashboard from './pages/Dashboard'
import { EquipmentDetail, EquipmentList } from './pages/Equipment'
import Inspections from './pages/Inspections'
import Metrics from './pages/Metrics'
import { RobotDetail, RobotList } from './pages/Robots'
import { Teleop } from './pages/Teleop'
import { TaskDetail, TaskList } from './pages/Tasks'
import { href, useRoute } from './router'
import { useTheme } from './theme'

/** 메뉴 아이콘 (24×24 선 그림). 색과 굵기는 index.css 의 .sidebar nav svg 가 정한다 */
const ICON = {
  dashboard: (
    <>
      <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
      <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
      <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
    </>
  ),
  robots: (
    <>
      <rect x="5" y="8" width="14" height="10" rx="2" />
      <path d="M12 8V4.5M9.5 4.5h5M2.5 12v3M21.5 12v3M9 20.5h6" />
      <circle cx="9.5" cy="12.5" r="1" />
      <circle cx="14.5" cy="12.5" r="1" />
    </>
  ),
  tasks: (
    <>
      <rect x="5" y="4.5" width="14" height="16" rx="2" />
      <path d="M9 4.5V3h6v1.5M8.5 10l1.5 1.5 3-3M8.5 15.5h7" />
    </>
  ),
  equipment: (
    <>
      <path d="M3.5 20.5V10l5 3.5V10l5 3.5V5.5h4v15z" />
      <path d="M3.5 20.5h17M8 17h2M13 17h2" />
    </>
  ),
  inspections: (
    <>
      <path d="M12 3l7.5 3v5.5c0 4.5-3 7.8-7.5 9.5-4.5-1.7-7.5-5-7.5-9.5V6z" />
      <path d="M8.8 12l2.3 2.3 4.2-4.4" />
    </>
  ),
  metrics: (
    <>
      <path d="M3.5 20.5h17" />
      <rect x="5" y="12" width="3.5" height="6" rx="1" />
      <rect x="10.25" y="8" width="3.5" height="10" rx="1" />
      <rect x="15.5" y="4" width="3.5" height="14" rx="1" />
    </>
  ),
}

const NAV = [
  { key: '', label: '대시보드', link: href.dashboard, icon: ICON.dashboard },
  { key: 'robots', label: '로봇', link: href.robots, icon: ICON.robots },
  { key: 'tasks', label: '작업', link: href.tasks, icon: ICON.tasks },
  { key: 'equipment', label: '설비', link: href.equipmentList, icon: ICON.equipment },
  { key: 'inspections', label: '점검·확인', link: href.inspections, icon: ICON.inspections },
  { key: 'metrics', label: '검증', link: href.metrics, icon: ICON.metrics },
]

function Page({ page, id, sub }: { page?: string; id?: string; sub?: string }) {
  switch (page) {
    case undefined:
      return <Dashboard />
    case 'robots':
      if (id && sub === 'teleop') return <Teleop robotId={id} />
      return id ? <RobotDetail id={id} /> : <RobotList />
    case 'tasks':
      if (!id) return <TaskList />
      return Number.isInteger(Number(id)) ? <TaskDetail id={Number(id)} /> : <Empty>작업 ID는 숫자입니다</Empty>
    case 'equipment':
      return id ? <EquipmentDetail id={id} /> : <EquipmentList />
    case 'inspections':
      return <Inspections />
    case 'metrics':
      return <Metrics />
    default:
      return <Empty>없는 페이지입니다</Empty>
  }
}

/** 사람이 봐야 할 것의 수: 멈춘 작업 + 처리 전 점검 요청 + 결과 확인 전 + 끊긴 로봇 */
function useAttentionCount() {
  const { state } = useControlContext()
  const inspections = useTasks({ status: ['ESCALATED'], inspection: 'OPEN', size: 1 })
  const reviews = useTasks({ review: 'PENDING', size: 1 })
  const halted = Object.values(state.tasks).filter((t) => t.status === 'HALTED').length
  const offline = ROBOT_IDS.filter((id) => state.robots[id] && !state.robots[id].connected).length
  return halted + offline + (inspections.data?.total ?? 0) + (reviews.data?.total ?? 0)
}

/** 새 이상 이벤트(anomaly.created)를 받고 띠를 남겨 두는 시간. 진동 단계가 먼저 정상으로 돌아와도 놓치지 않게 */
const ANOMALY_NOTICE_MS = 60_000

/**
 * 진동 경고 띠 (-114). 진동 단계가 경고(CRITICAL)인 설비와, 방금 이상 이벤트를 받은 설비마다 한 줄.
 * 주의(WARNING)는 띠를 띄우지 않고 카드·대시보드에만 보인다 (작업을 만들지 않는 단계, A-5)
 */
function VibrationAlerts() {
  const { state } = useControlContext()
  const [notice, setNotice] = useState<AnomalyEvent | null>(null)
  const anomaly = state.lastAnomaly

  useEffect(() => {
    if (!anomaly) return
    setNotice(anomaly)
    const timer = setTimeout(() => setNotice(null), ANOMALY_NOTICE_MS)
    return () => clearTimeout(timer)
  }, [anomaly])

  const critical = Object.values(state.equipment)
    .filter((e) => e.vibration?.level === 'CRITICAL')
    .map((e) => e.id)
  const ids = [...new Set([...critical, ...(notice ? [notice.equipment_id] : [])])]

  return ids.map((id) => {
    const eq = state.equipment[id]
    const event = notice?.equipment_id === id ? notice : null
    return (
      <div key={id} className="banner" role="alert">
        <span>
          설비 {id}
          {eq && ` · ${eq.name}`} {critical.includes(id) ? `진동 경고 · 측정 ${fmtIso(eq?.vibration?.measured_at)}` : '이상 감지'}
          {event && ` · 이상 이벤트 ${fmtIso(event.detected_at)}, ${ANOMALY_DISPOSITION_LABEL[event.disposition]}`}
          {event?.task_id != null && (
            <>
              {' '}
              <a href={href.task(event.task_id)}>작업 {event.task_id}</a>
            </>
          )}{' '}
          · <a href={href.equipment(id)}>진동 그래프 보기</a>
        </span>
      </div>
    )
  })
}

/** mock 일 때만 보이는 개발 메뉴. 끊김·멈춤 화면을 확인한다 */
function DevMenu() {
  const { state } = useControlContext()
  const [vibrationExt, setVibrationExt] = useState(mockControls.vibrationExtension)
  if (dataSource.name !== 'mock') return null
  const robotUp = state.robots[ROBOT_IDS[0]]?.connected ?? true
  const toggleVibrationExt = () => {
    mockControls.setVibrationExtension(!vibrationExt)
    setVibrationExt(!vibrationExt)
  }
  return (
    <div className="dev-menu" title="개발용: mock 서버 조작">
      <span className="sub">mock</span>
      <button className="ghost" onClick={() => mockControls.setControlLink(state.link !== 'open')}>
        {state.link === 'open' ? '관제 끊기' : '관제 잇기'}
      </button>
      <button className="ghost" onClick={() => mockControls.setRobotLink(!robotUp)}>
        {robotUp ? '로봇 끊기' : '로봇 잇기'}
      </button>
      <button className="ghost" onClick={() => mockControls.haltLive()}>
        작업 멈춤
      </button>
      <button
        className="ghost"
        onClick={toggleVibrationExt}
        title="진동 명세 변경안(-114): 6.5 threshold, equipment.vibration samples. 끄면 지금 명세대로 낸다"
      >
        {vibrationExt ? '진동 변경안 끄기' : '진동 변경안 켜기'}
      </button>
    </div>
  )
}

function Shell({ operator, onLogout }: { operator: Operator; onLogout: () => void }) {
  const { state } = useControlContext()
  const { theme, toggle: toggleTheme } = useTheme()
  const [page, id, sub] = useRoute()
  const current = NAV.find((n) => n.key === (page ?? '')) ?? NAV[0]
  const attention = useAttentionCount()
  const offline = ROBOT_IDS.map((r) => state.robots[r]).filter((r) => r && !r.connected)
  const linkLabel = state.link === 'open' ? (state.synced ? '연결됨' : '불러오는 중') : state.link === 'connecting' ? '연결 중' : '연결 끊김'

  return (
    <div className="shell">
      <aside className="sidebar">
        <a href={href.dashboard} className="brand" aria-label="설비 유지보수 관제" title="설비 유지보수 관제">
          <svg viewBox="0 0 32 32" aria-hidden="true" fill="currentColor">
            <rect x="5" y="7" width="22" height="4" rx="2" />
            <rect x="5" y="14" width="16" height="4" rx="2" opacity="0.75" />
            <rect x="5" y="21" width="9" height="4" rx="2" opacity="0.5" />
          </svg>
        </a>
        <nav>
          {NAV.map((n) => (
            <a key={n.key} href={n.link} className={n === current ? 'active' : ''}>
              <svg viewBox="0 0 24 24" aria-hidden="true">
                {n.icon}
              </svg>
              {n.label}
              {n.key === 'inspections' && attention > 0 && <span className="count">{attention}</span>}
            </a>
          ))}
        </nav>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="topbar-title">
            <span className="eyebrow">설비 유지보수 관제</span>
            <h1>
            {id && <a href={current.link}>{current.label}</a>}
            {id && sub === 'teleop' ? (
              <>
                {' / '}
                <a href={href.robot(id)}>{id}</a> / 원격 조작
              </>
            ) : id ? (
              ` / ${id}`
            ) : (
              current.label
            )}
            </h1>
          </div>
          <div className="top-actions">
            <div className={`conn ${state.link === 'open' ? 'ok' : 'lost'}`}>
              <span className="dot" />
              {linkLabel} · 마지막 갱신 {fmtIso(state.lastMessageAt)}
            </div>
            <DevMenu />
            <button className="ghost" onClick={toggleTheme} aria-label="테마 전환">
              {theme === 'dark' ? '☀ 라이트' : '☾ 다크'}
            </button>
            <span className="sub" title={`${operator.gitlab_username} · ${operator.role}`}>
              {operator.display_name ?? operator.gitlab_username}
            </span>
            <button className="ghost" onClick={onLogout}>
              로그아웃
            </button>
          </div>
        </header>

        {state.link === 'closed' && (
          <div className="banner">관제 연결이 끊겼습니다. 화면은 마지막 갱신({fmtIso(state.lastMessageAt)}) 기준이며, 다시 연결하는 중입니다.</div>
        )}
        {offline.map((r) => (
          <div key={r.robot_id} className="banner">
            로봇 {r.robot_id} 연결이 끊겼습니다 · 마지막 수신 {fmtIso(r.last_seen_at)}
          </div>
        ))}
        <VibrationAlerts />

        <Page page={page} id={id} sub={sub} />
      </div>
    </div>
  )
}

/** 로그인한 뒤의 관제 화면. 여기서부터 실시간 연결을 연다 (연결 요청도 세션 쿠키로 인증한다, API 9.1) */
function Live({ operator, onLogout }: { operator: Operator; onLogout: () => void }) {
  const state = useControl(dataSource)
  return (
    <ControlContext.Provider value={{ state, source: dataSource }}>
      <Shell operator={operator} onLogout={onLogout} />
    </ControlContext.Provider>
  )
}

export default function App() {
  const auth = useAuth(dataSource)
  switch (auth.state.status) {
    case 'in':
      return <Live operator={auth.state.operator} onLogout={auth.logout} />
    case 'anonymous':
      return <Login source={dataSource} onLogin={auth.loggedIn} />
    default:
      return <AuthWait state={auth.state} onRetry={auth.retry} />
  }
}
