// 관제 카메라 보기 규칙 (API 8.4, -115). 화면 없이 테스트할 수 있게 순수 함수로 둔다.
// 2026-11-13 PM 결정: 두 카메라를 함께 보거나 하나씩 볼 수 있게 하고, 부하가 있으면 하나씩 본다.
import type { CameraName } from '../api/video'

/** 보기 방식. both = 머리·손목을 나란히, single = 고른 카메라 하나 */
export type ViewMode = 'both' | 'single'

export const CAMERA_LABEL: Record<CameraName, string> = {
  front: '머리 카메라 (C920)',
  wrist: '손목 카메라 (D405 색 영상)',
}

/** 화면에 띄울 카메라. 둘 다 보기면 영상 연결이 두 개 열린다 */
export const visibleCameras = (mode: ViewMode, selected: CameraName): CameraName[] =>
  mode === 'both' ? ['front', 'wrist'] : [selected]

/**
 * 영상 오류에 따라 하나씩 보기로 바꿀지.
 * VIDEO_BUSY 는 서버가 연 영상이 이미 4개라는 뜻이다 (로봇 Pi 부하를 막는 상한, 8.4). 둘 다 보기가 그 원인일 수 있어 하나만 남긴다
 */
export const shouldFallBackToSingle = (mode: ViewMode, code: string | undefined) => mode === 'both' && code === 'VIDEO_BUSY'

/** 영상을 못 받은 이유를 운영자에게 보일 문장으로 (8.4 결과 표) */
export function videoErrorText(problem: { code: string; detail: string } | undefined): string {
  switch (problem?.code) {
    case 'VIDEO_NOT_CONFIGURED':
      return '서버에 이 카메라 영상 설정이 없습니다 (ROBOT_VIDEO_URL·카메라 토픽)'
    case 'VIDEO_UNREACHABLE':
      return '로봇 영상 서버에 닿지 않습니다. 로봇의 카메라 launch(web_video_server)와 네트워크를 확인하세요'
    case 'VIDEO_BUSY':
      return '동시에 열 수 있는 영상 수(4개)를 넘었습니다. 다른 화면의 영상을 닫으면 다시 볼 수 있습니다'
    case 'UNAUTHENTICATED':
      return '로그인이 끝났습니다. 다시 로그인하세요'
    case 'ROBOT_NOT_FOUND':
      return '서버가 모르는 로봇입니다'
    default:
      return problem?.detail || '영상을 받지 못했습니다'
  }
}
