import type { InjectionKey } from 'vue'
import type { components } from './generated-api-v2'

type Status = components['schemas']['ConnectionStatus']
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
export function connectionStages(status: Status) {
  const error = status.errorCode ?? ''
  if (status.state === 'online') return ['已连接', '已就绪']
  if (status.progress === 'starting' || status.progress === 'checking')
    return ['已连接', status.progress === 'starting' ? '启动中' : '检查中']
  if (status.state === 'connecting') return ['等待连接', '待检查']
  if (status.state === 'offline') return ['未连接', '待检查']
  if (['ssh_authentication', 'ssh_host_identity', 'ssh_connection'].includes(error))
    return ['连接失败', '未检查']
  if (
    error.startsWith('ssh_windows_') ||
    error === 'ssh_socket_unavailable' ||
    error === 'ssh_daemon_start_failed' ||
    /^codex_(handshake|verification|initialize|catalog)/.test(error)
  )
    return ['上次认证成功', '检查失败']
  return ['待核实', '连接不可用']
}
