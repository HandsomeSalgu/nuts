// 원격 조작 화면. 손목 영상을 눌러 점을 고르고 "이동"을 누르고 있으면 팔이 그 앞으로 간다 (-68).
// 관절·TCP 조그도 같은 세션에서 한다. 키는 teleop_keyboard.py 와 같다 (mm_teleop README 질문 18~23, -117 질문 1~9).
// 기본은 서버를 거친다 (API 8.6·10.4, 영상은 8.4 서버 중계, -207). VITE_TELEOP_SOURCE=rosbridge 면 로봇 rosbridge 에
// 바로 붙는 개발·작업대 모드다 (그 빌드에만 rosbridge 코드가 들어간다).
// 누르고 있는 동안만 보낸다. 멈춤(명령 끊김 0.25 s)·속도 상한·범위·작업 공간은 로봇 teleop_node 가 건다.
import { Fragment, useEffect, useMemo, useRef, useState, useSyncExternalStore, type MouseEvent, type ReactNode } from 'react'
import { Badge, Empty, Panel, Pending } from '../components'
import { useControlContext } from '../control/useControl'
import { rad2deg } from '../labels'
import { TeleopController, movablePoint, type Snapshot } from '../teleop/controller'
import { toPixel, type Size } from '../teleop/geometry'
import { atHome, type Action, type Input } from '../teleop/jog'
import { LIMITED_LABEL, LINK_LABEL, LOCATE_REASON, UNREACHABLE_REASON, withCode } from '../teleop/labels'
import { drawOverlay } from '../teleop/overlay'
import { ARM_JOINTS, type Point3 } from '../teleop/protocol'
import { HEAD_IMAGE_TOPIC, connectRosbridge, videoStreamUrl } from '../teleop/rosbridge'
import { connectServer } from '../teleop/server'

/** true 면 로봇 rosbridge 에 바로 붙는다 (개발·작업대용). 빌드 때 정해져 아니면 rosbridge 코드가 번들에서 빠진다 */
const ROSBRIDGE = import.meta.env.VITE_TELEOP_SOURCE === 'rosbridge'
/** 손목 색 영상 크기 (-82 데이터셋 약속). /teleop/aim 이 오면 그 값(camera_info)을 쓴다 */
const WRIST_IMAGE: Size = { width: 640, height: 480 }
const SCALES = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1]
const ENDPOINTS_KEY = 'teleop.endpoints'

interface Endpoints {
  rosbridge: string
  video: string
}

interface JogRow {
  name: string
  plus: string
  minus: string
  plusKey: string
  minusKey: string
}

const JOINT_ROWS: JogRow[] = [
  { name: '1 shoulder_pan', plus: '+', minus: '−', plusKey: 'A', minusKey: 'Q' },
  { name: '2 shoulder_lift', plus: '+', minus: '−', plusKey: 'S', minusKey: 'W' },
  { name: '3 elbow_flex', plus: '+', minus: '−', plusKey: 'D', minusKey: 'E' },
  { name: '4 wrist_flex', plus: '+', minus: '−', plusKey: 'F', minusKey: 'R' },
]
// 공구가 향한 방향 기준 (mm_teleop README 질문 11)
const TCP_ROWS: JogRow[] = [
  { name: '앞뒤', plus: '앞', minus: '뒤', plusKey: 'W', minusKey: 'S' },
  { name: '좌우', plus: '왼쪽', minus: '오른쪽', plusKey: 'A', minusKey: 'D' },
  { name: '위아래', plus: '위', minus: '아래', plusKey: 'R', minusKey: 'F' },
  { name: '기울기', plus: '들기', minus: '숙이기', plusKey: 'T', minusKey: 'G' },
]

function initialEndpoints(): Endpoints {
  const fallback = {
    rosbridge: import.meta.env.VITE_ROSBRIDGE_URL || 'ws://localhost:9090',
    video: import.meta.env.VITE_ROBOT_VIDEO_URL || 'http://localhost:8080',
  }
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(ENDPOINTS_KEY) ?? 'null')
    if (typeof saved !== 'object' || saved === null) return fallback
    const { rosbridge, video } = saved as Partial<Record<keyof Endpoints, unknown>>
    return {
      rosbridge: typeof rosbridge === 'string' ? rosbridge : fallback.rosbridge,
      video: typeof video === 'string' ? video : fallback.video,
    }
  } catch {
    // 저장소 접근 불가나 깨진 값이면 처음 값
    return fallback
  }
}

function saveEndpoints(endpoints: Endpoints) {
  try {
    localStorage.setItem(ENDPOINTS_KEY, JSON.stringify(endpoints))
  } catch {
    // 저장 실패는 무시 (이번 화면에만 적용)
  }
}

/** 누른 버튼이 포커스를 갖지 않게 한다. 포커스가 남으면 스페이스바가 그 버튼을 누른다 */
const blurAfter = (f: () => void) => (e: MouseEvent<HTMLButtonElement>) => {
  e.currentTarget.blur()
  f()
}

const isHeld = (input: Input, action: Action) =>
  [...input.held.values()].some((a) =>
    a.kind === 'jog' && action.kind === 'jog' ? a.index === action.index && a.sign === action.sign : a.kind === action.kind,
  )

const mm = (p: Point3) => `(${(p.x * 1000).toFixed(1)}, ${(p.y * 1000).toFixed(1)}, ${(p.z * 1000).toFixed(1)}) mm`

export function Teleop({ robotId }: { robotId: string }) {
  const { source } = useControlContext()
  if (!ROSBRIDGE && source.name === 'mock') {
    return (
      <div className="page">
        <Panel title={`${robotId} 원격 조작`}>
          <Pending>
            mock 데이터 모드라 서버로 조작할 수 없습니다. <code>VITE_DATA_SOURCE=api</code> 로 서버에 붙이거나, 작업대에서는
            <code>VITE_TELEOP_SOURCE=rosbridge</code> 로 로봇에 바로 붙습니다 (frontend README)
          </Pending>
        </Panel>
      </div>
    )
  }
  return <Console robotId={robotId} />
}

/** 키보드와 창 이벤트. 입력칸에서 친 글자는 조작으로 보지 않고, 뗀 것은 언제나 받는다 */
function useKeys(ctl: TeleopController) {
  useEffect(() => {
    const typing = (t: EventTarget | null) =>
      t instanceof HTMLElement && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))
    const down = (e: KeyboardEvent) => {
      const modified = e.ctrlKey || e.metaKey || e.altKey
      if (!modified && typing(e.target)) return
      if (e.code === 'Escape') ctl.clearSelection()
      else if (ctl.keyDown(e.code, e.repeat, modified)) e.preventDefault()
    }
    const up = (e: KeyboardEvent) => {
      ctl.keyUp(e.code)
      if (e.code === 'Space' && !typing(e.target)) e.preventDefault()
    }
    const blur = () => ctl.releaseAll()
    const visibility = () => {
      if (document.visibilityState !== 'visible') ctl.releaseAll()
    }
    const leave = () => ctl.dispose()
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    window.addEventListener('blur', blur)
    document.addEventListener('visibilitychange', visibility)
    window.addEventListener('pagehide', leave)
    return () => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
      window.removeEventListener('blur', blur)
      document.removeEventListener('visibilitychange', visibility)
      window.removeEventListener('pagehide', leave)
    }
  }, [ctl])
}

function Console({ robotId }: { robotId: string }) {
  const { source } = useControlContext()
  const [ctl] = useState(() => new TeleopController())
  const snap = useSyncExternalStore(ctl.subscribe, ctl.getSnapshot)
  const [endpoints, setEndpoints] = useState(initialEndpoints)
  useKeys(ctl)
  // 화면을 떠나면 보내기를 멈추고 세션을 끝낸다 (질문 6)
  useEffect(() => () => ctl.dispose(), [ctl])

  const connect = () => {
    if (ROSBRIDGE) {
      saveEndpoints(endpoints)
      ctl.connect((handlers) => connectRosbridge(endpoints.rosbridge, handlers))
    } else ctl.connect((handlers) => connectServer(robotId, handlers))
  }
  // 영상: 서버 경로면 서버 중계(8.4, 세션 쿠키), rosbridge 면 로봇 web_video_server 를 바로 본다
  const open = snap.link === 'open'
  const wristUrl = !open ? null : ROSBRIDGE ? videoStreamUrl(endpoints.video) : source.videoUrl(robotId, 'wrist')
  const headUrl = !open ? null : ROSBRIDGE ? videoStreamUrl(endpoints.video, HEAD_IMAGE_TOPIC) : source.videoUrl(robotId, 'front')
  const width = snap.aim?.width ?? WRIST_IMAGE.width
  const height = snap.aim?.height ?? WRIST_IMAGE.height
  const size = useMemo(() => ({ width, height }), [width, height])

  return (
    <div className="page">
      <div className="page-head">
        <h2 className="title">{robotId} 원격 조작</h2>
        <span className="sub">{ROSBRIDGE ? 'rosbridge 직접 연결 (개발·작업대용)' : '서버 경유 (API·/ws/teleop)'}</span>
      </div>
      {snap.notice && <div className="banner">{snap.notice}</div>}
      <div className="cols-2-1">
        <Panel title="손목 카메라" action={<span className="sub">영상을 눌러 점을 고른다</span>}>
          <WristView ctl={ctl} snap={snap} size={size} videoUrl={wristUrl} />
          <MoveButton ctl={ctl} snap={snap} />
          <KeyHelp />
        </Panel>
        <div className="stack">
          <LinkPanel ctl={ctl} snap={snap} endpoints={endpoints} onEdit={setEndpoints} onConnect={connect} />
          <Panel title="머리 카메라" action={<span className="sub">차체 고정 · 보기만</span>}>
            <HeadView videoUrl={headUrl} />
          </Panel>
          <JogPanel ctl={ctl} snap={snap} />
          <SelectionPanel ctl={ctl} snap={snap} />
          <JointsPanel snap={snap} />
        </div>
      </div>
    </div>
  )
}

function WristView({ ctl, snap, size, videoUrl }: { ctl: TeleopController; snap: Snapshot; size: Size; videoUrl: string | null }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const [broken, setBroken] = useState(false)
  useEffect(() => {
    if (canvas.current) drawOverlay(canvas.current, size, snap.aim, snap.selection, snap.joints)
  }, [size, snap.aim, snap.selection, snap.joints])

  const pick = (e: MouseEvent<HTMLCanvasElement>) => {
    const box = e.currentTarget.getBoundingClientRect()
    const p = toPixel(e.clientX - box.left, e.clientY - box.top, box, size)
    if (p) void ctl.select(p.u, p.v)
  }

  return (
    <div className="wrist-view" style={{ aspectRatio: `${size.width} / ${size.height}` }}>
      {videoUrl ? (
        <img key={videoUrl} src={videoUrl} alt="손목 카메라 영상" onLoad={() => setBroken(false)} onError={() => setBroken(true)} />
      ) : (
        <span>연결하면 손목 영상이 나옵니다</span>
      )}
      {videoUrl && broken && <span className="wrist-note">영상을 받지 못함 · {videoUrl}</span>}
      <canvas ref={canvas} width={size.width} height={size.height} onClick={pick} aria-label="손목 영상에서 점 고르기" />
    </div>
  )
}

/** 머리 카메라 (차체 고정 C920, -194). 터치 이동은 손목 영상으로만 한다. 런치를 head_camera:=true 로 띄워야 나온다 */
function HeadView({ videoUrl }: { videoUrl: string | null }) {
  const [broken, setBroken] = useState(false)
  return (
    <div className="wrist-view" style={{ aspectRatio: `${WRIST_IMAGE.width} / ${WRIST_IMAGE.height}` }}>
      {videoUrl ? (
        <img key={videoUrl} src={videoUrl} alt="머리 카메라 영상" onLoad={() => setBroken(false)} onError={() => setBroken(true)} />
      ) : (
        <span>연결하면 머리 영상이 나옵니다</span>
      )}
      {videoUrl && broken && <span className="wrist-note">영상을 받지 못함 (로봇 머리 카메라·서버 영상 설정 확인)</span>}
    </div>
  )
}

function HoldButton({
  ctl,
  source,
  action,
  active,
  disabled,
  className = '',
  children,
}: {
  ctl: TeleopController
  source: string
  action: Action
  active: boolean
  disabled: boolean
  className?: string
  children: ReactNode
}) {
  // 포인터가 버튼 밖으로 나가거나 터치가 취소돼도 뗀 것으로 본다 (질문 2)
  const up = () => ctl.letGo(source)
  return (
    <button
      type="button"
      tabIndex={-1}
      className={`hold ${className}${active ? ' active' : ''}`}
      disabled={disabled}
      onPointerDown={(e) => e.button === 0 && ctl.hold(source, action)}
      onPointerUp={up}
      onPointerLeave={up}
      onPointerCancel={up}
      onContextMenu={(e) => e.preventDefault()}
    >
      {children}
    </button>
  )
}

function moveHint(snap: Snapshot): string {
  const s = snap.selection
  const r = s?.result
  if (!snap.session) return '세션을 시작하세요'
  if (!s) return '영상을 눌러 점을 고르세요'
  if (!r) return s.error ? '위치 찾기 실패' : '찾는 중'
  if (!r.ok) return '점을 못 찾음'
  if (!movablePoint(r)) return '갈 수 없는 점'
  return snap.robot?.reached ? '도착 · 손을 떼도 그 자리에 선다' : '누르고 있는 동안 간다'
}

/** 누르고 있는 동안 시작 자세로 (teleop_keyboard 의 h 와 같다) */
function HomeButton({ ctl, snap }: { ctl: TeleopController; snap: Snapshot }) {
  const action: Action = { kind: 'home' }
  const arrived = atHome(snap.joints)
  return (
    <HoldButton ctl={ctl} source="btn:home" action={action} active={isHeld(snap.input, action)} disabled={!snap.session}>
      시작 자세 <kbd>H</kbd> · {arrived ? '도착' : '누르고 있는 동안 간다'}
    </HoldButton>
  )
}

function MoveButton({ ctl, snap }: { ctl: TeleopController; snap: Snapshot }) {
  const ready = Boolean(snap.session && movablePoint(snap.selection?.result))
  const action: Action = { kind: 'move' }
  return (
    <HoldButton
      ctl={ctl}
      source="btn:move"
      action={action}
      active={isHeld(snap.input, action)}
      disabled={!ready}
      className="move"
    >
      이동 <kbd>스페이스바</kbd> · {moveHint(snap)}
    </HoldButton>
  )
}

function KeyHelp() {
  return (
    <ul className="keys plain">
      <li>
        <kbd>스페이스바</kbd> 누르고 있는 동안 고른 점으로 이동 · <kbd>Esc</kbd> 고른 점 지우기
      </li>
      <li>
        <kbd>H</kbd> 누르고 있는 동안 시작 자세로 (관절 1~4, 가까우면 느려짐)
      </li>
      <li>
        관절: <kbd>Q</kbd>/<kbd>A</kbd> 1번 · <kbd>W</kbd>/<kbd>S</kbd> 2번 · <kbd>E</kbd>/<kbd>D</kbd> 3번 · <kbd>R</kbd>/
        <kbd>F</kbd> 4번 (윗줄 들어 올림 −, 아랫줄 숙임 +)
      </li>
      <li>
        TCP: <kbd>W</kbd>/<kbd>S</kbd> 앞뒤 · <kbd>A</kbd>/<kbd>D</kbd> 좌우 · <kbd>R</kbd>/<kbd>F</kbd> 위아래 · <kbd>T</kbd>/
        <kbd>G</kbd> 기울기
      </li>
      <li>
        <kbd>M</kbd> 관절 ↔ TCP · <kbd>1</kbd>~<kbd>9</kbd> 속도 0.1~0.9, <kbd>0</kbd> 1.0 · 손을 떼거나 창을 벗어나면 멈춘다
      </li>
    </ul>
  )
}

function RobotState({ snap }: { snap: Snapshot }) {
  const robot = snap.robot
  if (!robot) return <>상태 없음</>
  if (robot.session_id !== (snap.session ?? '')) return <>다른 세션: {robot.session_id}</>
  if (!snap.session) return <>세션 없음</>
  if (robot.holding) return <Badge tone="danger">명령 끊김으로 멈춤</Badge>
  if (!robot.armed) return <Badge tone="warn">손을 뗐다가 다시 누르세요</Badge>
  if (robot.reached) return <Badge tone="ok">도착</Badge>
  return <Badge tone="info">움직일 수 있음</Badge>
}

function LinkPanel({
  ctl,
  snap,
  endpoints,
  onEdit,
  onConnect,
}: {
  ctl: TeleopController
  snap: Snapshot
  endpoints: Endpoints
  onEdit: (e: Endpoints) => void
  onConnect: () => void
}) {
  const connected = snap.link !== 'closed'
  const limited = snap.robot?.limited ?? []
  return (
    <Panel title="연결·세션" action={<span className={snap.link === 'open' ? 'sub' : 'sub text-danger'}>{LINK_LABEL[snap.link]}</span>}>
      {ROSBRIDGE && (
        <div className="teleop-fields">
          <label>
            rosbridge
            <input value={endpoints.rosbridge} disabled={connected} onChange={(e) => onEdit({ ...endpoints, rosbridge: e.target.value })} />
          </label>
          <label>
            영상 (web_video_server)
            <input value={endpoints.video} disabled={connected} onChange={(e) => onEdit({ ...endpoints, video: e.target.value })} />
          </label>
        </div>
      )}
      <div className="teleop-buttons">
        {connected ? (
          <button onClick={blurAfter(() => ctl.disconnect())}>끊기</button>
        ) : (
          <button className="ok" onClick={blurAfter(onConnect)}>
            연결
          </button>
        )}
        {snap.session ? (
          <button className="warn" disabled={snap.busy} onClick={blurAfter(() => void ctl.end())}>
            세션 끝
          </button>
        ) : (
          <button className="ok" disabled={snap.link !== 'open' || snap.busy} onClick={blurAfter(() => void ctl.start())}>
            세션 시작
          </button>
        )}
      </div>
      <dl>
        <dt>세션</dt>
        <dd>{snap.session ? <code>{snap.session}</code> : '-'}</dd>
        <dt>로봇</dt>
        <dd>
          <RobotState snap={snap} />
        </dd>
        <dt>제한</dt>
        <dd>{limited.length ? limited.map((l) => withCode(LIMITED_LABEL, l)).join(', ') : '-'}</dd>
      </dl>
    </Panel>
  )
}

function JogPanel({ ctl, snap }: { ctl: TeleopController; snap: Snapshot }) {
  const { mode, scale } = snap.input
  const rows = mode === 'joint' ? JOINT_ROWS : TCP_ROWS
  const disabled = !snap.session
  return (
    <Panel
      title={mode === 'joint' ? '관절 조그' : 'TCP 조그 (공구 방향 기준)'}
      action={
        <button className="small" onClick={blurAfter(() => ctl.toggleMode())}>
          {mode === 'joint' ? 'TCP 로' : '관절로'} <kbd>M</kbd>
        </button>
      }
    >
      <label className="teleop-speed">
        속도 비율 (조그·이동)
        <select
          value={scale}
          onChange={(e) => {
            ctl.setScale(Number(e.target.value))
            e.currentTarget.blur()
          }}
        >
          {SCALES.map((s) => (
            <option key={s} value={s}>
              {s.toFixed(1)}
            </option>
          ))}
        </select>
      </label>
      <div className="hold-pad">
        {rows.map((row, index) => {
          const plus: Action = { kind: 'jog', index, sign: 1 }
          const minus: Action = { kind: 'jog', index, sign: -1 }
          return (
            <Fragment key={`${mode}-${index}`}>
              <span>{row.name}</span>
              <HoldButton ctl={ctl} source={`btn:${mode}${index}+`} action={plus} active={isHeld(snap.input, plus)} disabled={disabled}>
                {row.plus} <kbd>{row.plusKey}</kbd>
              </HoldButton>
              <HoldButton ctl={ctl} source={`btn:${mode}${index}-`} action={minus} active={isHeld(snap.input, minus)} disabled={disabled}>
                {row.minus} <kbd>{row.minusKey}</kbd>
              </HoldButton>
            </Fragment>
          )
        })}
      </div>
      <HomeButton ctl={ctl} snap={snap} />
    </Panel>
  )
}

function SelectionResult({ snap }: { snap: Snapshot }) {
  const s = snap.selection
  if (!s) return null
  const r = s.result
  if (!r) return s.error ? <span className="text-danger">호출 실패: {s.error}</span> : <>찾는 중</>
  if (!r.ok) return <span className="text-danger">못 찾음: {withCode(LOCATE_REASON, r.reason)}</span>
  if (!r.reachable) return <span className="text-danger">못 감: {withCode(UNREACHABLE_REASON, r.unreachable)}</span>
  return <>갈 수 있음</>
}

function SelectionPanel({ ctl, snap }: { ctl: TeleopController; snap: Snapshot }) {
  const s = snap.selection
  const r = s?.result
  return (
    <Panel
      title="고른 점"
      action={
        s && (
          <button className="ghost" onClick={blurAfter(() => ctl.clearSelection())}>
            지우기 <kbd>Esc</kbd>
          </button>
        )
      }
    >
      {!s ? (
        <Empty>영상을 눌러 점을 고른다. 연결만 돼 있으면 되고 팔은 움직이지 않는다</Empty>
      ) : (
        <dl>
          <dt>화소</dt>
          <dd className="num">
            ({s.u.toFixed(0)}, {s.v.toFixed(0)})
          </dd>
          <dt>결과</dt>
          <dd>
            <SelectionResult snap={snap} />
          </dd>
          {r?.ok && (
            <>
              <dt>점 (팔 받침)</dt>
              <dd className="num">{mm(r.point)}</dd>
              <dt>카메라 거리</dt>
              <dd className="num">{r.distance == null ? '-' : `${(r.distance * 1000).toFixed(0)} mm`}</dd>
              <dt>목표 TCP</dt>
              <dd className="num">{r.reachable ? mm(r.goal) : '-'}</dd>
            </>
          )}
        </dl>
      )}
    </Panel>
  )
}

function JointsPanel({ snap }: { snap: Snapshot }) {
  return (
    <Panel title="관절 측정값">
      <dl>
        {[...ARM_JOINTS, 'wrist_roll'].map((joint) => (
          <Fragment key={joint}>
            <dt>
              <code>{joint}</code>
            </dt>
            <dd className="num">{joint in snap.joints ? `${rad2deg(snap.joints[joint]).toFixed(1)}°` : '-'}</dd>
          </Fragment>
        ))}
      </dl>
    </Panel>
  )
}
