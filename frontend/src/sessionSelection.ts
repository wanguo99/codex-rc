import type { Organization } from './domain/preferences'
import type { ThreadSummary } from './types'
export const MAX_BATCH = 100
export type PreferenceBatchAction = 'pin' | 'unpin' | 'seen'
export type BatchAction = PreferenceBatchAction | import('./domain/lifecycle').BatchLifecycleAction
export function isLifecycleBatch(
  action: BatchAction,
): action is import('./domain/lifecycle').BatchLifecycleAction {
  return ['archive', 'unarchive', 'delete'].includes(action)
}
export function applyBatch(
  prefs: Organization,
  threads: ThreadSummary[],
  action: PreferenceBatchAction,
): Organization {
  const ids = [...new Set(threads.map((t) => t.id))]
  if (!ids.length || ids.length > MAX_BATCH) throw new Error('请选择 1–100 个当前会话。')
  const selected = new Set(ids)
  const next = {
    ...prefs,
    pins: [...prefs.pins],
    seen: { ...prefs.seen },
  }
  if (action === 'pin') next.pins = [...new Set([...ids, ...next.pins])]
  else if (action === 'unpin') next.pins = next.pins.filter((id) => !selected.has(id))
  else if (action === 'seen')
    for (const thread of threads) next.seen[thread.id] = thread.lastAgentVersion ?? null
  if (next.pins.length > 100 || Object.keys(next.seen).length > 2000)
    throw new Error('超过共享偏好容量，请减少选择或先整理旧偏好。')
  return next
}
