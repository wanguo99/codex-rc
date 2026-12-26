import type { ThreadSummary } from './session'

export type SessionStatusTone = 'waiting' | 'running' | 'idle' | 'cold'

export function sessionStatusTone(
  thread: Pick<ThreadSummary, 'status' | 'needsAttention' | 'pendingCount' | 'planReleasePending'>,
  loaded: boolean | null,
  muted = false,
): SessionStatusTone {
  if (!muted && (thread.needsAttention || thread.pendingCount > 0)) return 'waiting'
  if (loaded !== true) return 'cold'
  if (thread.status === 'active') return 'running'
  if (thread.planReleasePending) return 'cold'
  if (thread.status === 'idle') return 'idle'
  return 'cold'
}
