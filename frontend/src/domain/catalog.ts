import { compareThreads, compareNames, isAbnormal, type SortMode } from '../sessionSorting'
import type { EnvironmentScope } from './scope'
import type { ThreadSummary } from './session'
import { applyScopedManualOrder } from './manualOrder'

export type CatalogRow = EnvironmentScope & {
  label: string
  muted?: boolean
  thread: Pick<
    ThreadSummary,
    | 'initialCreatedAt'
    | 'id'
    | 'title'
    | 'cwd'
    | 'source'
    | 'needsAttention'
    | 'attached'
    | 'lastAgentVersion'
    | 'lastMessageAt'
  > & { status?: string | null }
  loaded: boolean | null
}
export type CatalogPreference = {
  pins: string[]
  manualOrder: string[]
  seen: Record<string, string | null>
}
export type { SortMode } from '../sessionSorting'
export type Filter = 'all' | 'attention' | 'archived' | 'active' | 'loaded' | 'unloaded' | 'unread' | 'error'
export type Section<T> = {
  id: 'pinned:flat' | 'flat'
  rows: T[]
  pinned: boolean
}
export const showsAttention = (row: CatalogRow) => !row.muted && row.thread.needsAttention
export const showsUnread = (row: CatalogRow, pref: CatalogPreference) =>
  !row.muted && !!row.thread.lastAgentVersion && pref.seen[row.thread.id] !== row.thread.lastAgentVersion
export function filterRows<T extends CatalogRow>(
  rows: T[],
  filter: Filter,
  selectedTarget: string,
  pref: (r: T) => CatalogPreference,
): T[] {
  return rows.filter((r) => {
    if (selectedTarget && r.target !== selectedTarget) return false
    if (filter === 'attention') return showsAttention(r)
    if (filter === 'archived') return true
    if (filter === 'loaded') return r.loaded === true
    if (filter === 'active') return r.thread.status === filter
    if (filter === 'unloaded') return r.loaded === false
    if (filter === 'unread') return showsUnread(r, pref(r))
    if (filter === 'error') return isAbnormal(r.thread.status)
    return true
  })
}
export function sortRows<T extends CatalogRow>(
  rows: T[],
  pref: (r: T) => CatalogPreference,
  time: (r: T) => number,
  mode: SortMode,
  manualRank?: (r: T) => number | undefined,
  editable: (r: T) => boolean = () => true,
): T[] {
  const rank = (r: T) => {
    const i = pref(r).manualOrder.indexOf(r.thread.id)
    return i < 0 ? Number.MAX_SAFE_INTEGER : i
  }
  const sorted = [...rows].sort((a, b) => {
    const pending = Number(showsAttention(b)) - Number(showsAttention(a))
    const pinned = Number(pref(b).pins.includes(b.thread.id)) - Number(pref(a).pins.includes(a.thread.id))
    if (pinned) return pinned
    if (pending) return pending
    return (
      compareThreads(a, b, mode, (r) => r.thread, time) ||
      compareNames(a.label, b.label) ||
      a.thread.id.localeCompare(b.thread.id)
    )
  })
  if (mode !== 'manual') return sorted
  // Restore older per-target orders first, then combine editable slots across
  // accounts. Pending and read-only rows keep their places during a drag.
  const pinned = (r: T) => pref(r).pins.includes(r.thread.id)
  const local = applyScopedManualOrder(
    sorted,
    (r) => (showsAttention(r) ? null : JSON.stringify([r.target, r.epoch, pinned(r)])),
    rank,
  )
  if (!manualRank) return local
  return applyScopedManualOrder(
    local,
    (r) => {
      if (showsAttention(r) || !editable(r)) return null
      // A filtered first move leaves hidden legacy rows with only a local slot.
      // Keep that slot, but let genuinely new rows follow ranked sessions.
      if (manualRank(r) === undefined && pref(r).manualOrder.includes(r.thread.id)) return null
      return String(pinned(r))
    },
    (r) => manualRank(r) ?? Number.MAX_VALUE,
  )
}
export function sections<T extends CatalogRow>(rows: T[], pref: (r: T) => CatalogPreference): Section<T>[] {
  const pinned: Section<T> = { id: 'pinned:flat', pinned: true, rows: [] }
  const ordinary: Section<T> = { id: 'flat', pinned: false, rows: [] }
  for (const row of rows) {
    const section = pref(row).pins.includes(row.thread.id) ? pinned : ordinary
    section.rows.push(row)
  }
  return [pinned, ordinary].filter((section) => section.rows.length)
}
