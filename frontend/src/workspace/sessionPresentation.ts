import type { ThreadSummary } from '../domain/session'

const project = (cwd: string) =>
  cwd
    .split(/^[a-z]:[\\/]/i.test(cwd) ? /[\\/]/ : '/')
    .filter(Boolean)
    .pop() ?? 'Codex'
export const initials = (t: ThreadSummary) => project(t.cwd).slice(0, 2).toUpperCase()
export const statusText = (t: ThreadSummary, muted = false) =>
  !muted && t.needsAttention
    ? t.blockingAttention === false
      ? '异步提问'
      : '等待交互'
    : t.status === 'active'
      ? '正在执行'
      : t.status === 'idle'
        ? '空闲'
        : t.status === 'notLoaded'
          ? '未加载'
          : t.status === 'systemError'
            ? '异常'
            : '正在核对任务状态'
