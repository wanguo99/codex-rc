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

// The live channel and the most recent history request are independent.
// An open socket does not imply that either one has delivered a snapshot.
export function conversationStages(status: {
  interrupted: boolean
  probing: boolean
  liveReady: boolean
  failed: boolean
  reading: boolean
  historyRead: boolean
}) {
  return {
    live: status.interrupted
      ? '已中断，等待重连'
      : status.probing
        ? '核验中'
        : status.liveReady
          ? '已收到实时快照'
          : '等待快照',
    history: status.failed
      ? '读取失败，请返回对话重试'
      : status.reading
        ? '读取中'
        : status.historyRead
          ? '最近读取成功'
          : '未读取',
  }
}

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
