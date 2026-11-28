/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 데이터 출처. api = 실제 백엔드, 그 밖(기본) = mock (src/control/useControl.ts) */
  readonly VITE_DATA_SOURCE?: 'api' | 'mock'
  /** true 면 로그인 화면에 개발용 로그인(dev-login) 입력칸을 보인다. 서버도 AUTH_DEV_LOGIN=true 여야 한다 */
  readonly VITE_DEV_LOGIN?: 'true' | 'false'
  /** 개발 서버가 /api, /ws 를 넘길 백엔드 (vite.config.ts). 기본 http://localhost:8080 */
  readonly VITE_PROXY_TARGET?: string
  /**
   * rosbridge 면 원격 조작 화면(#/robots/{id}/teleop)이 로봇 rosbridge 에 바로 붙는다 (개발·작업대용, -117).
   * 없으면(기본) 서버를 거친다: API 8.6·10.4, 영상은 8.4 서버 중계 (-207). 그 빌드에는 rosbridge 코드가 들어가지 않는다
   */
  readonly VITE_TELEOP_SOURCE?: 'rosbridge'
  /** 원격 조작 rosbridge 주소 처음 값. 기본 ws://localhost:9090 (화면에서 바꿀 수 있다) */
  readonly VITE_ROSBRIDGE_URL?: string
  /** 원격 조작 손목 영상(web_video_server) 주소 처음 값. 기본 http://localhost:8080. VITE_CAMERA_SOURCE=direct 일 때 관제 카메라도 이 주소를 쓴다 */
  readonly VITE_ROBOT_VIDEO_URL?: string
  /**
   * direct 면 (개발 서버에서만) 관제 카메라가 서버 중계(API 8.4) 대신 로봇 web_video_server 를 바로 본다.
   * 로봇과 같은 망에서 서버 설정 없이 영상을 확인할 때 쓴다 (-115)
   */
  readonly VITE_CAMERA_SOURCE?: 'direct'
  /** direct 일 때 머리 카메라(C920) 토픽. 기본 /head_camera/image_raw (-194 usb_cam) */
  readonly VITE_CAMERA_FRONT_TOPIC?: string
  /**
   * 로봇 web_video_server 를 바로 볼 때(원격 조작 영상, VITE_CAMERA_SOURCE=direct)의 스트림 형식. 기본 mjpeg.
   * ros_compressed 면 카메라 노드가 낸 JPEG 를 그대로 받아 로봇 CPU 를 아낀다 (실물 Pi. 시뮬레이션은 압축 토픽이 없다)
   */
  readonly VITE_ROBOT_VIDEO_TYPE?: 'mjpeg' | 'ros_compressed'
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
