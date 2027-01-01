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
  const views = [...order.keys()]
  if (visible.size !== rows.length || new Set(views.map((v) => v.target)).size !== order.size) return
  const temporary = views.some((v) => v.temporary)
  return { order, visible, pinned, views, temporary }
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

export function sessionRank(
  view: PreferenceSnapshot,
  row: SessionRef,
  preview: ReadonlyMap<boolean, ReadonlyMap<string, number>>,
) {
  const overlay = preview.size ? preview.get(view.data.pins.includes(row.threadId)) : undefined
  const n = overlay?.get(sessionRefKey(row)) ?? view.manualRanks?.[row.threadId]
  return Number.isSafeInteger(n) ? n : undefined
}

// Request positions are dense. Actual ranks can have gaps for rows excluded
// by a filter, search or pin tier. Keep those gaps if the view changes before
// the receipt. Only genuinely new positions belong after all known ranks.
export function previewSessionOrder(
  visible: ReadonlySet<string>,
  previous: ReadonlyMap<string, number> | undefined,
  ranks: (number | undefined)[],
  records: Readonly<Record<string, PreferenceSnapshot>>,
) {
  const positions = new Map(previous)
  const slots = [...new Set(ranks.filter((n) => n !== undefined))].sort((a, b) => a - b)
  let last = -1
  if (slots.length < visible.size) {
    const include = (n: number) => {
      if (Number.isSafeInteger(n) && n > last) last = n
    }
    positions.forEach(include)
    for (const view of Object.values(records)) Object.values(view.manualRanks ?? {}).forEach(include)
  }
  let i = 0
  for (const id of visible) positions.set(id, slots[i++] ?? ++last)
  return positions
}
