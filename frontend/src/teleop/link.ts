// 원격 조작 화면 ↔ 로봇. 구현은 둘이다: 서버 경로(server.ts, API 8.6·10.4, 운영)와 rosbridge 직접(rosbridge.ts,
// 개발·작업대용, VITE_TELEOP_SOURCE=rosbridge). 화면은 이 인터페이스만 쓴다 (-117 질문 5, -207).
import type { CallResult, Joints, LocateResult, TeleopAim, TeleopCommand, TeleopState } from './protocol'

export type LinkStatus = 'connecting' | 'open' | 'closed'

/**
 * [byte] 아직 못 보낸 데이터가 이보다 많으면 명령을 쌓지 않고 버린다 (명령 하나 약 250 byte).
 * 망이 막혔다 풀릴 때 쌓인 명령이 손을 뗀 뒤에 도착해 팔을 움직이지 않게 한다. 버리면 로봇은 끊김(0.25 s)으로 멈춘다
 */
export const MAX_BUFFERED_BYTES = 1024

/** 전송이 쓰는 WebSocket 부분 (테스트가 바꿔 끼운다) */
export interface SocketLike {
  readonly readyState: number
  readonly bufferedAmount: number
  send(data: string): void
  close(): void
  onopen: ((event: Event) => void) | null
  onclose: ((event: CloseEvent) => void) | null
  onmessage: ((event: MessageEvent) => void) | null
  onerror: ((event: Event) => void) | null
}

export interface LinkHandlers {
  /** 끊기면 closed. detail 은 화면에 보일 이유 */
  onStatus(status: LinkStatus, detail?: string): void
  onState(state: TeleopState): void
  onAim(aim: TeleopAim): void
  onJoints(joints: Joints): void
}

export interface TeleopLink {
  /** 세션 시작 (/teleop/start). 거부는 accepted false, 호출 실패는 Promise 거절 */
  start(sessionId: string): Promise<CallResult>
  /** 세션 끝 (/teleop/end) */
  end(sessionId: string): Promise<CallResult>
  /** 명령 하나 (/teleop/command). 연결이 열려 있지 않으면 버린다 */
  send(command: TeleopCommand): void
  /** 영상 화소 → 팔 받침 기준 점 (/teleop/locate). 팔은 움직이지 않는다 */
  locate(u: number, v: number): Promise<LocateResult>
  close(): void
}

export type Connect = (handlers: LinkHandlers) => TeleopLink
