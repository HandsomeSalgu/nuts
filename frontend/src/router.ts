// 해시 기반 최소 라우터 (#/robots/R-01 → ['robots', 'R-01']). 라우터 라이브러리 도입 전까지 사용
import { useEffect, useState } from 'react'

const parse = () => window.location.hash.replace(/^#\/?/, '').split('/').filter(Boolean).map(decodeURIComponent)

export function useRoute() {
  const [route, setRoute] = useState(parse)

  useEffect(() => {
    const onChange = () => {
      setRoute(parse())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])

  return route
}

export const href = {
  dashboard: '#/',
  robots: '#/robots',
  robot: (id: string) => `#/robots/${id}`,
  teleop: (id: string) => `#/robots/${id}/teleop`,
  tasks: '#/tasks',
  task: (id: number) => `#/tasks/${id}`,
  equipmentList: '#/equipment',
  equipment: (id: string) => `#/equipment/${id}`,
  inspections: '#/inspections',
  metrics: '#/metrics',
}
