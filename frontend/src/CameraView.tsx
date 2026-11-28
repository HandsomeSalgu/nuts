// 로봇 카메라 영상 (FR-21 "카메라 영상", API 8.4, -115). 영상은 MJPEG 라 <img> 로 띄운다.
// 2026-11-13 PM 결정: 머리(C920)·손목(D405 색 영상)을 함께 보거나 하나씩 볼 수 있게 하고,
// 부하가 있으면(서버가 동시 영상 상한 VIDEO_BUSY 로 거절) 하나씩 보기로 바꾼다.
// 로봇 Pi 부하를 줄이려고 탭을 보지 않거나 로봇이 끊기면 영상을 닫는다.
import { useEffect, useState } from 'react'
import { CAMERAS, type CameraName, videoProblem } from './api/video'
import { Panel } from './components'
import { CAMERA_LABEL, type ViewMode, shouldFallBackToSingle, videoErrorText, visibleCameras } from './control/camera'
import { useControlContext } from './control/useControl'

const SHORT_LABEL: Record<CameraName, string> = { front: '머리', wrist: '손목' }

/** 보기 방식·고른 카메라는 보는 사람마다 기억한다. 저장소를 못 쓰면 기본값으로 연다 */
function useRemembered<T extends string>(key: string, fallback: T, allowed: readonly T[]): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const saved = localStorage.getItem(key) as T | null
      return saved && allowed.includes(saved) ? saved : fallback
    } catch {
      return fallback
    }
  })
  const set = (v: T) => {
    setValue(v)
    try {
      localStorage.setItem(key, v)
    } catch {
      // 이번 화면에서만 기억한다
    }
  }
  return [value, set]
}

/** 탭을 보고 있는지. 숨기면 영상을 닫아 로봇 영상 연결을 돌려준다 */
function usePageVisible() {
  const [visible, setVisible] = useState(() => document.visibilityState !== 'hidden')
  useEffect(() => {
    const on = () => setVisible(document.visibilityState !== 'hidden')
    document.addEventListener('visibilitychange', on)
    return () => document.removeEventListener('visibilitychange', on)
  }, [])
  return visible
}

function CameraTile({ robotId, camera, paused, onBusy }: { robotId: string; camera: CameraName; paused: string | null; onBusy: () => void }) {
  const { source } = useControlContext()
  const url = source.videoUrl(robotId, camera)
  const [status, setStatus] = useState<'loading' | 'playing' | 'error'>('loading')
  const [problem, setProblem] = useState<{ code: string; detail: string }>()
  const [attempt, setAttempt] = useState(0)

  const failed = () => {
    setStatus('error')
    if (!url) return
    videoProblem(url).then((p) => {
      setProblem(p)
      if (p?.code === 'VIDEO_BUSY') onBusy()
    })
  }
  const retry = () => {
    setProblem(undefined)
    setStatus('loading')
    setAttempt((n) => n + 1)
  }

  return (
    <figure className="video-tile">
      <div className="video">
        {paused ? (
          <span className="video-note">{paused}</span>
        ) : !url ? (
          <>
            <span>{CAMERA_LABEL[camera]}</span>
            <small>mock 모드라 영상이 없습니다 · dev 서버나 로봇 직접 연결(VITE_CAMERA_SOURCE=direct)에서 보입니다</small>
          </>
        ) : status === 'error' ? (
          <div className="video-error" role="alert">
            <span>{videoErrorText(problem)}</span>
            <button className="small" onClick={retry}>
              다시 연결
            </button>
          </div>
        ) : (
          <>
            <img key={attempt} src={url} alt={`${CAMERA_LABEL[camera]} 영상`} onLoad={() => setStatus('playing')} onError={failed} />
            {status === 'loading' && <span className="video-badge">연결 중…</span>}
          </>
        )}
      </div>
      <figcaption>
        <span>{CAMERA_LABEL[camera]}</span>
        {/* MJPEG 는 영상이 중간에 끊겨도(로봇 영상 서버만 다시 켬 등) <img> 가 알려 주지 않아 멈춘 화면이 남는다. 그때 다시 연다 */}
        {url && !paused && status !== 'error' && (
          <button className="ghost small" onClick={retry}>
            다시 연결
          </button>
        )}
      </figcaption>
    </figure>
  )
}

/** 대시보드·로봇 상세의 카메라 칸 */
export function CameraView({ robotId }: { robotId: string }) {
  const { state } = useControlContext()
  const [mode, setMode] = useRemembered<ViewMode>('camera.mode', 'both', ['both', 'single'])
  const [selected, setSelected] = useRemembered<CameraName>('camera.selected', 'front', CAMERAS)
  /** 부하로 하나씩 보기로 바꿨는지. 운영자가 '둘 다'를 다시 누르면 푼다 */
  const [forcedSingle, setForcedSingle] = useState(false)
  const visible = usePageVisible()
  const robot = state.robots[robotId]
  const offline = robot ? !robot.connected : false

  const effective: ViewMode = forcedSingle ? 'single' : mode
  const paused = offline ? '로봇 연결이 끊겨 영상을 닫았습니다. 다시 연결되면 자동으로 엽니다' : !visible ? '화면을 보지 않는 동안 영상을 닫았습니다' : null

  const chooseMode = (m: ViewMode) => {
    setForcedSingle(false)
    setMode(m)
  }
  const onBusy = () => {
    if (shouldFallBackToSingle(effective, 'VIDEO_BUSY')) setForcedSingle(true)
  }

  const action = (
    <div className="filters">
      <div className="seg" role="group" aria-label="보기 방식">
        <button className={effective === 'both' ? 'active' : ''} aria-pressed={effective === 'both'} onClick={() => chooseMode('both')}>
          둘 다
        </button>
        <button className={effective === 'single' ? 'active' : ''} aria-pressed={effective === 'single'} onClick={() => chooseMode('single')}>
          하나씩
        </button>
      </div>
      {effective === 'single' && (
        <div className="seg" role="group" aria-label="카메라">
          {CAMERAS.map((c) => (
            <button key={c} className={selected === c ? 'active' : ''} aria-pressed={selected === c} onClick={() => setSelected(c)}>
              {SHORT_LABEL[c]}
            </button>
          ))}
        </div>
      )}
    </div>
  )

  return (
    <Panel title={`카메라 · ${robotId}`} action={action} className="camera">
      {forcedSingle && (
        <p className="sub">동시에 열 수 있는 영상 수를 넘어 하나씩 보기로 바꿨습니다. 다른 화면의 영상을 닫은 뒤 '둘 다'를 누르면 다시 함께 봅니다.</p>
      )}
      <div className={`camera-grid ${effective === 'both' ? 'both' : ''}`}>
        {visibleCameras(effective, selected).map((c) => (
          // 로봇이 다시 연결되거나 보기 방식을 바꾸면 key 가 바뀌어 영상을 새로 연다
          <CameraTile key={`${c}-${effective}-${offline}`} robotId={robotId} camera={c} paused={paused} onBusy={onBusy} />
        ))}
      </div>
    </Panel>
  )
}
