import { scopeKey, sessionRefKey, type SessionRef } from './scope'
import type { SessionOrder, PreferenceSnapshot } from './preferences'

// Keep the visible order global, but group positions by the exact authorized
// device snapshot. Never send an ambiguous or partial permutation.
export function prepareSessionOrder(
  rows: readonly SessionRef[],
  viewOf: (row: SessionRef) => PreferenceSnapshot | undefined,
) {
  if (rows.length < 2) return
  const order: SessionOrder = new Map()
  const visible = new Set<string>()
  const pins = new Map<PreferenceSnapshot, Set<string>>()
  let pinned = false
  for (const [index, row] of rows.entries()) {
    const view = viewOf(row)
    if (!view || view.target !== row.target || view.epoch !== row.epoch || !(view.writable || view.temporary))
      return
    if (!pins.has(view)) pins.set(view, new Set(view.data.pins))
    const tier = pins.get(view)!.has(row.threadId)
    if (index === 0) pinned = tier
    else if (tier !== pinned) return
    if (!order.has(view)) order.set(view, Object.create(null))
    order.get(view)![row.threadId] = index
    visible.add(sessionRefKey(row))
  }
  if (visible.size !== rows.length || new Set([...order.keys()].map((v) => v.target)).size !== order.size)
    return
  return { order, visible, pinned }
}

// Stored ranks may include hidden rows. Only require strict monotonicity for
// the rows in this gesture. The preference store also checks scopes and CAS.
export function confirmSessionOrder(rows: readonly SessionRef[], result: readonly PreferenceSnapshot[]) {
  const byTarget = new Map(result.map((v) => [scopeKey(v), v.manualRanks]))
  let last = -1
  for (const row of rows) {
    const n = byTarget.get(scopeKey(row))?.[row.threadId]
    if (n === undefined || !Number.isSafeInteger(n) || n <= last)
      throw new Error('会话排序结果不完整，请刷新。')
    last = n
  }
}
