// 관제 실시간 연결을 열고 상태를 들고 있는 훅. 화면은 ControlContext 로 state 와 source 를 받는다.
import { createContext, useContext, useEffect, useReducer } from 'react'
import { httpSource } from '../api/http'
import { ROBOT_IDS, type DataSource } from '../api/source'
import { OPEN_TASK_STATUSES, type ControlMessage } from '../api/types'
import { fakeServer } from '../mock/fakeServer'
import { controlReducer, initialControlState, type ControlState, type SyncTarget } from './state'

/** VITE_DATA_SOURCE=api 면 실제 백엔드, 아니면 mock */
export const dataSource: DataSource = import.meta.env.VITE_DATA_SOURCE === 'api' ? httpSource : fakeServer

const reason = (r: PromiseSettledResult<unknown>) =>
  r.status === 'rejected' ? (r.reason instanceof Error ? r.reason.message : String(r.reason)) : undefined

/**
 * hello 를 받을 때마다(재연결 포함) 현재 상태를 HTTP 로 다시 읽는다 (API 10.1).
 * 다시 읽는 동안 온 메시지는 모아 뒀다가 읽은 값 위에 순서대로 덮어쓴다. 읽은 값이 그보다 오래됐을 수 있어서다.
 */
export function useControl(source: DataSource = dataSource): ControlState {
  const [state, dispatch] = useReducer(controlReducer, undefined, initialControlState)

  useEffect(() => {
    let buffer: ControlMessage[] | null = null
    let generation = 0

    const resync = async () => {
      const mine = ++generation
      buffer = []
      const [robots, equipment, tasks] = await Promise.allSettled([
        Promise.all(ROBOT_IDS.map((id) => source.getRobot(id))),
        source.listEquipment(),
        source.listTasks({ status: OPEN_TASK_STATUSES, size: 100 }),
      ])
      if (mine !== generation) return
      const errors: Partial<Record<SyncTarget, string>> = {}
      for (const [key, r] of [['robots', robots], ['equipment', equipment], ['tasks', tasks]] as const) {
        const why = reason(r)
        if (why) errors[key] = why
      }
      dispatch({
        type: 'snapshot',
        robots: robots.status === 'fulfilled' ? robots.value : undefined,
        equipment: equipment.status === 'fulfilled' ? equipment.value : undefined,
        tasks: tasks.status === 'fulfilled' ? tasks.value.items : undefined,
        errors,
      })
      const pending = buffer
      buffer = null
      pending.forEach((message) => dispatch({ type: 'message', message }))
    }

    const close = source.connect({
      onStatus: (status) => dispatch({ type: 'link', status }),
      onMessage: (message) => {
        if (message.type === 'hello') void resync()
        if (buffer && message.type !== 'hello') buffer.push(message)
        else dispatch({ type: 'message', message })
      },
    })
    return () => {
      generation++
      close()
    }
  }, [source])

  return state
}

export interface Control {
  state: ControlState
  /** 작업 상세·이력처럼 화면이 그때그때 읽는 것과 결과 확인·점검 처리 */
  source: DataSource
}

export const ControlContext = createContext<Control | null>(null)

export function useControlContext() {
  const control = useContext(ControlContext)
  if (!control) throw new Error('ControlContext가 없습니다')
  return control
}
