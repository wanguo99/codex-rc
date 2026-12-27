import type { InjectionKey } from 'vue'
import type { EnvironmentSummary } from './domain/environment'

type Status = {
  state: EnvironmentSummary['connection']
  progress?: 'waiting' | 'checking' | 'starting' | null
  errorCode: string | null
}
export const conversationHealth: InjectionKey<
  (
    target: string,
    epoch?: string | null,
  ) =>
    | {
        live: string
        history: string
      }
    | undefined
> = Symbol()

// Describe the last reported stage, never infer a healthy link from an
// unrelated successful request (or an SSH failure from a history timeout).
export function connectionStages({ state, progress, errorCode }: Status) {
  const error = errorCode ?? ''
  if (state === 'online') return ['已连接', '已就绪']
  if (progress === 'starting' || progress === 'checking')
    return ['已连接', progress === 'starting' ? '启动中' : '检查中']
  if (state === 'connecting' || state === 'offline')
    return [state === 'connecting' ? '等待连接' : '未连接', '待检查']
  if (/^ssh_(authentication|host_identity|connection)$/.test(error)) return ['连接失败', '未检查']
  if (
    /^ssh_(windows_|(socket_unavailable|daemon_start_failed)$)/.test(error) ||
    /^codex_(handshake|verification|initialize|catalog)/.test(error)
  )
    return ['上次认证成功', '检查失败']
  return ['待核实', '连接不可用']
}
