// 라이트/다크 테마. 저장된 선택이 없으면 다크(기본 테마)다.
import { useEffect, useState } from 'react'

export type Theme = 'light' | 'dark'

const KEY = 'theme'

function initialTheme(): Theme {
  try {
    const saved = localStorage.getItem(KEY)
    if (saved === 'light' || saved === 'dark') return saved
  } catch {
    // 저장소 접근 불가 시 기본 테마 사용
  }
  return 'dark'
}

// 로그인 화면처럼 useTheme 을 쓰지 않는 화면에도 저장된 선택이 적용되게, 불러올 때 한 번 맞춘다
document.documentElement.dataset.theme = initialTheme()

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(initialTheme)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

  const toggle = () =>
    setTheme((t) => {
      const next = t === 'dark' ? 'light' : 'dark'
      try {
        localStorage.setItem(KEY, next)
      } catch {
        // 저장 실패는 무시 (이번 세션에만 적용)
      }
      return next
    })

  return { theme, toggle }
}
