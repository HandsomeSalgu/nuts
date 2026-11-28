// 로봇 카메라 영상 주소 (API 8.4, -115). 영상은 MJPEG 라 <img src> 로 바로 띄운다.
// 보통은 서버가 로봇 web_video_server 영상을 그대로 넘기는 /api/robots/{id}/video?camera= 를 쓴다.
// 개발할 때 로봇과 같은 망이면 VITE_CAMERA_SOURCE=direct 로 web_video_server(VITE_ROBOT_VIDEO_URL)를 바로 볼 수 있다.
import type { ProblemDetails } from './types'

/** 카메라 (8.4 camera 쿼리). front = 머리 C920, wrist = 손목 D405 색 영상 */
export type CameraName = 'front' | 'wrist'
export const CAMERAS: CameraName[] = ['front', 'wrist']

/** 개발용 직접 연결의 카메라 토픽. 머리 카메라는 -194 usb_cam 토픽. 바뀌면 VITE_CAMERA_FRONT_TOPIC 으로 준다 */
const DIRECT_TOPIC: Record<CameraName, string> = {
  front: import.meta.env.VITE_CAMERA_FRONT_TOPIC || '/head_camera/image_raw',
  wrist: '/wrist/color/image_raw',
}

/**
 * web_video_server 스트림 형식. mjpeg = 로봇이 원본 영상을 받아 JPEG 로 다시 압축한다 (기본, 시뮬레이션도 됨).
 * ros_compressed = 카메라 노드가 이미 낸 JPEG({토픽}/compressed, 녹화와 같은 것)를 그대로 넘겨 로봇 CPU 를 아낀다 (실물 Pi).
 */
export type VideoStreamType = 'mjpeg' | 'ros_compressed'
export const VIDEO_STREAM_TYPE: VideoStreamType =
  import.meta.env.VITE_ROBOT_VIDEO_TYPE === 'ros_compressed' ? 'ros_compressed' : 'mjpeg'

/**
 * web_video_server 영상 주소. mjpegQuery(크기·품질 인자)는 mjpeg 일 때만 붙인다.
 * ros_compressed 는 그 인자를 읽지 않고 카메라 노드 설정(640×480, JPEG 품질)을 따른다
 */
export function webVideoStreamUrl(base: string, topic: string, type: VideoStreamType, mjpegQuery = ''): string {
  const stream = `${base.replace(/\/+$/, '')}/stream?topic=${topic}`
  return type === 'ros_compressed' ? `${stream}&type=ros_compressed` : `${stream}&type=mjpeg${mjpegQuery}`
}

/** 개발 서버에서 VITE_CAMERA_SOURCE=direct 일 때 web_video_server 주소. 아니면 null */
export function directVideoUrl(camera: CameraName): string | null {
  if (!import.meta.env.DEV || import.meta.env.VITE_CAMERA_SOURCE !== 'direct') return null
  const base = import.meta.env.VITE_ROBOT_VIDEO_URL || 'http://localhost:8080'
  // 8.4 와 같은 크기로 받는다 (서버도 640×480 으로 요청한다)
  return webVideoStreamUrl(base, DIRECT_TOPIC[camera], VIDEO_STREAM_TYPE, '&width=640&height=480&quality=70')
}

/**
 * <img> 는 영상을 못 받은 이유를 알려 주지 않으므로, 오류가 났을 때만 같은 주소를 한 번 더 열어 응답을 본다.
 * 서버 오류(2.3)면 그 code·detail 을, 영상이 오면(200) 바로 닫고 undefined 를 돌려준다.
 */
export async function videoProblem(url: string): Promise<{ code: string; detail: string } | undefined> {
  const ctl = new AbortController()
  try {
    const res = await fetch(url, { signal: ctl.signal })
    if (res.ok) return undefined
    if (res.headers.get('Content-Type')?.includes('json')) {
      const p: ProblemDetails = await res.json()
      return { code: p.code, detail: p.detail }
    }
    return { code: '', detail: `${res.status} ${res.statusText}` }
  } catch {
    // 로봇에 바로 붙는 개발용 주소는 다른 출처라 응답을 읽을 수 없다
    return { code: 'VIDEO_UNREACHABLE', detail: '영상 주소에 닿지 않습니다' }
  } finally {
    ctl.abort()
  }
}
