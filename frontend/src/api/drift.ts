import { request } from './client'
import type { EntryRow } from '@/data/types'

export type DriftConfig = {
  offset_limit_m: number | null
}

export type TodoPayload = DriftConfig & {
  items: TodoPoint[]
  total: number
}

export type TodoPoint = EntryRow

export type TimelineGroup = {
  浮标编号: string
  偏移范围米: number
  漂移事件: string
  当前有效更正单: string
  测点: EntryRow[]
}

export type TimelinePayload = DriftConfig & {
  groups: TimelineGroup[]
}

export type ConfigResult = DriftConfig & {
  ok?: boolean
  message?: string
}

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(`接口返回 ${response.status}，数据未更新`)
  return (await response.json()) as T
}

export const driftApi = {
  async getConfig(): Promise<DriftConfig> {
    return readJson<DriftConfig>(await request('/api/drift/config'))
  },

  async updateConfig(offsetLimitM: number): Promise<ConfigResult> {
    const response = await request('/api/drift/config', {
      method: 'PUT',
      body: JSON.stringify({ offset_limit_m: offsetLimitM }),
    })
    return readJson<ConfigResult>(response)
  },

  async getTodos(): Promise<TodoPayload> {
    return readJson<TodoPayload>(await request('/api/drift/todos'))
  },

  async getTimeline(buoy?: string): Promise<TimelinePayload> {
    const query = buoy ? `?buoy=${encodeURIComponent(buoy)}` : ''
    return readJson<TimelinePayload>(await request(`/api/drift/timeline${query}`))
  },
}
