import { UNGROUPED, type Preferences } from './preferences'
import type { ThreadSummary } from './types'
export const MAX_BATCH = 100
export type BatchAction = 'pin' | 'unpin' | 'hide' | 'show' | 'seen' | 'group'
export function applyBatch(
  prefs: Preferences,
  threads: ThreadSummary[],
  action: BatchAction,
  group: string,
): Preferences {
  const ids = [...new Set(threads.map((t) => t.id))]
  if (!ids.length || ids.length > MAX_BATCH) throw new Error('请选择 1–100 个当前会话。')
  const selected = new Set(ids)
  const next = {
    ...prefs,
    pins: [...prefs.pins],
    hidden: [...prefs.hidden],
    seen: { ...prefs.seen },
    assignments: { ...prefs.assignments },
  }
  if (action === 'pin') next.pins = [...new Set([...ids, ...next.pins])]
  else if (action === 'unpin') next.pins = next.pins.filter((id) => !selected.has(id))
  else if (action === 'hide') next.hidden = [...new Set([...ids, ...next.hidden])]
  else if (action === 'show') next.hidden = next.hidden.filter((id) => !selected.has(id))
  else if (action === 'seen')
    for (const thread of threads) next.seen[thread.id] = thread.lastAgentVersion ?? null
  else if (action === 'group') {
    if (group !== UNGROUPED && !prefs.groups.some((g) => g.id === group)) throw new Error('目标分组已变化。')
    for (const id of ids) {
      if (group === UNGROUPED) delete next.assignments[id]
      else next.assignments[id] = group
    }
  }
  if (
    next.pins.length > 100 ||
    next.hidden.length > 1000 ||
    Object.keys(next.seen).length > 2000 ||
    Object.keys(next.assignments).length > 2000
  )
    throw new Error('超过共享偏好容量，请减少选择或先整理旧偏好。')
  return next
}
