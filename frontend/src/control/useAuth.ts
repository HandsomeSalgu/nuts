// 운영자 로그인 상태 (API 9.1). 로그인한 뒤에만 관제 화면과 실시간 연결(/ws/control)을 연다.
// 실제 백엔드는 GitLab 로그인, 로컬 개발은 dev-login, mock 은 처음부터 로그인한 상태다. 화면은 Login.tsx
import { useEffect, useState } from 'react'
import { ApiError, isUnauthenticated } from '../api/http'
import type { DataSource } from '../api/source'
import type { Operator } from '../api/types'

export type AuthState =
  | { status: 'checking' }
  | { status: 'anonymous' }
  /** 서버에 닿지 않음 등 로그인 여부를 모름 */
  | { status: 'error'; message: string }
  | { status: 'in'; operator: Operator }

export const message = (e: unknown) => (e instanceof ApiError ? e.problem.detail : e instanceof Error ? e.message : String(e))

export function useAuth(source: DataSource) {
  const [state, setState] = useState<AuthState>({ status: 'checking' })
  const [nonce, setNonce] = useState(0)

  useEffect(() => {
    let live = true
    source.me().then(
      (operator) => live && setState({ status: 'in', operator }),
      (e) => live && setState(isUnauthenticated(e) ? { status: 'anonymous' } : { status: 'error', message: message(e) }),
    )
    // 쓰는 중에 세션이 끝나면 로그인 화면으로 돌아간다
    const stop = source.onUnauthenticated(() => setState({ status: 'anonymous' }))
    return () => {
      live = false
      stop()
    }
  }, [source, nonce])

  return {
    state,
    retry: () => {
      setState({ status: 'checking' })
      setNonce((n) => n + 1)
    },
    loggedIn: (operator: Operator) => setState({ status: 'in', operator }),
    /** 서버 세션을 끊는다. 실패해도(이미 끊김 등) 화면은 로그인으로 돌아간다 */
    logout: async () => {
      try {
        await source.logout()
      } finally {
        setState({ status: 'anonymous' })
      }
    },
  }
}
