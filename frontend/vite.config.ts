import { defineConfig, loadEnv, type ProxyOptions } from 'vite'
import react from '@vitejs/plugin-react'

/**
 * 개발 서버(npm run dev)가 /api, /ws 를 백엔드로 넘긴다. 화면과 같은 출처가 되어
 * 세션 쿠키가 그대로 붙고, /ws/control 의 같은 출처 검사도 통과한다 (API 9.1, 10.1).
 *
 * VITE_PROXY_TARGET
 * - 기본 http://localhost:8080 (로컬 백엔드)
 * - https://example.com/dev 처럼 경로가 있으면 앞에 붙여 넘기고(/api/x → /dev/api/x),
 *   서버 쿠키 경로(/dev)를 / 로 바꾸고, Origin 을 서버 주소로 맞춘다. 로그인은 README "dev 서버에 붙이기"
 */
function proxy(targetUrl: string): Record<string, ProxyOptions> {
  // vite.config 는 DOM·Node 타입 없이 검사하므로 URL 대신 직접 나눈다: https://host[:port][/path]
  const m = targetUrl.match(/^(https?:\/\/[^/]+)(\/.*)?$/)
  const origin = m ? m[1] : targetUrl
  const path = m?.[2] ?? ''
  const prefix = path.replace(/\/$/, '')
  if (!prefix) {
    return { '/api': { target: origin }, '/ws': { target: origin, ws: true } }
  }
  const remote: ProxyOptions = {
    target: origin,
    changeOrigin: true,
    secure: true,
    rewrite: (path) => prefix + path,
    cookiePathRewrite: { [prefix]: '/' },
    // 서버는 /ws/control 을 같은 출처에서만 받는다. 브라우저의 Origin(localhost)을 서버 주소로 바꾼다
    headers: { Origin: origin },
  }
  return { '/api': remote, '/ws': { ...remote, ws: true } }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, '.', 'VITE_')
  return {
    plugins: [react()],
    server: { proxy: proxy(env.VITE_PROXY_TARGET || 'http://localhost:8080') },
  }
})
