import type { ThreadSummary } from '../domain/session'

const project = (cwd: string) =>
  cwd
    .split(/^[a-z]:[\\/]/i.test(cwd) ? /[\\/]/ : '/')
    .filter(Boolean)
    .pop() ?? 'Codex'
export const initials = (t: ThreadSummary) => project(t.cwd).slice(0, 2).toUpperCase()
export function statusText(t: ThreadSummary, muted = false) {
  if (!muted && t.needsAttention) return t.blockingAttention === false ? '异步提问' : '等待交互'
  if (t.status === 'active') return '正在执行'
  if (t.status === 'idle') return t.planReleasePending ? '等待卸载' : '空闲'
  if (t.status === 'notLoaded') return '未加载'
  if (t.status === 'systemError') return '异常'
  return '正在核对任务状态'
}
