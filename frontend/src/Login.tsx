// 로그인 화면 (API 9.1). 상태는 control/useAuth.ts
import { useState, type FormEvent } from 'react'
import { isUnauthenticated } from './api/http'
import type { DataSource } from './api/source'
import type { LoginError, Operator } from './api/types'
import { message, type AuthState } from './control/useAuth'
import { LOGIN_ERROR_LABEL, labelOf } from './labels'

/** GitLab 로그인이 실패하면 서버가 ?error=이유 를 붙여 보낸다. 한 번 읽고 주소에서 지운다 */
function takeLoginError(): string | undefined {
  const params = new URLSearchParams(window.location.search)
  const error = params.get('error')
  if (error === null) return undefined
  window.history.replaceState(null, '', import.meta.env.BASE_URL + window.location.hash)
  return labelOf(LOGIN_ERROR_LABEL, error as LoginError)
}

/** dev-login 입력칸. mock 이거나 VITE_DEV_LOGIN=true 일 때만 보인다 (서버 AUTH_DEV_LOGIN=true 와 함께 쓴다) */
const showDevLogin = (source: DataSource) => source.name === 'mock' || import.meta.env.VITE_DEV_LOGIN === 'true'

export function Login({ source, onLogin }: { source: DataSource; onLogin: (operator: Operator) => void }) {
  const [loginError] = useState(takeLoginError)
  const [username, setUsername] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()

  const devLogin = async (e: FormEvent) => {
    e.preventDefault()
    if (!username.trim()) return
    setBusy(true)
    setError(undefined)
    try {
      onLogin(await source.devLogin(username.trim()))
    } catch (err) {
      setError(isUnauthenticated(err) ? '등록되지 않았거나 사용이 중지된 계정입니다.' : message(err))
      setBusy(false)
    }
  }

  return (
    <main className="login">
      <section className="panel login-card">
        <h1 className="brand">설비 유지보수 관제</h1>
        <p className="sub">운영자 계정으로 로그인합니다.</p>
        {loginError && <p className="text-danger">{loginError}</p>}

        {source.loginUrl && (
          <button className="ok login-gitlab" onClick={() => window.location.assign(source.loginUrl!)}>
            GitLab으로 로그인
          </button>
        )}

        {showDevLogin(source) && (
          <form className="form" onSubmit={devLogin}>
            <label className="sub" htmlFor="dev-login">
              개발용 로그인 {source.name === 'mock' ? '(mock: 아무 이름이나)' : '(로컬 서버 AUTH_DEV_LOGIN=true)'}
            </label>
            <input
              id="dev-login"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="GitLab username"
              autoComplete="username"
            />
            <div className="form-actions">
              <button type="submit" disabled={busy || !username.trim()}>
                로그인
              </button>
            </div>
            {error && <p className="sub text-danger">{error}</p>}
          </form>
        )}

        {!source.loginUrl && !showDevLogin(source) && <p className="text-danger">사용할 수 있는 로그인 방법이 없습니다.</p>}
      </section>
    </main>
  )
}

/** 로그인 여부를 확인하는 동안, 또는 서버에 닿지 않을 때 */
export function AuthWait({ state, onRetry }: { state: AuthState; onRetry: () => void }) {
  return (
    <main className="login">
      <section className="panel login-card">
        <h1 className="brand">설비 유지보수 관제</h1>
        {state.status === 'error' ? (
          <>
            <p className="text-danger">서버에 연결하지 못했습니다: {state.message}</p>
            <div className="form-actions">
              <button onClick={onRetry}>다시 시도</button>
            </div>
          </>
        ) : (
          <p className="sub">로그인 확인 중…</p>
        )}
      </section>
    </main>
  )
}
