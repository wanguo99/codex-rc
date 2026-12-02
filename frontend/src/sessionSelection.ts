import type { Preferences } from './preferences'
import type { ThreadSummary } from './types'
export const MAX_BATCH = 100
export type PreferenceBatchAction = 'pin' | 'unpin' | 'hide' | 'show' | 'seen'
export type BatchAction = PreferenceBatchAction | import('./threadLifecycle').BatchLifecycleAction
export function isLifecycleBatch(
  action: BatchAction,
): action is import('./threadLifecycle').BatchLifecycleAction {
  return ['archive', 'unarchive', 'delete'].includes(action)
}
export function applyBatch(
  prefs: Preferences,
  threads: ThreadSummary[],
  action: PreferenceBatchAction,
): Preferences {
  const ids = [...new Set(threads.map((t) => t.id))]
  if (!ids.length || ids.length > MAX_BATCH) throw new Error('请选择 1–100 个当前会话。')
  const selected = new Set(ids)
  const next = {
    ...prefs,
    pins: [...prefs.pins],
    hidden: [...prefs.hidden],
    seen: { ...prefs.seen },
  }
  if (action === 'pin') next.pins = [...new Set([...ids, ...next.pins])]
  else if (action === 'unpin') next.pins = next.pins.filter((id) => !selected.has(id))
  else if (action === 'hide') next.hidden = [...new Set([...ids, ...next.hidden])]
  else if (action === 'show') next.hidden = next.hidden.filter((id) => !selected.has(id))
  else if (action === 'seen')
    for (const thread of threads) next.seen[thread.id] = thread.lastAgentVersion ?? null
  if (next.pins.length > 100 || next.hidden.length > 1000 || Object.keys(next.seen).length > 2000)
    throw new Error('超过共享偏好容量，请减少选择或先整理旧偏好。')
  return next
}
