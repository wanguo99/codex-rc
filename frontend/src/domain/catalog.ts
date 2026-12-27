import { compareThreads, compareNames, isAbnormal, type SortMode } from './sessionSorting'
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
export type { SortMode } from './sessionSorting'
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
  // Derive each row's tier once per snapshot. The comparison step must not
  // rescan a target's saved pins or manual order on every comparison.
  const pinned = new Set<T>()
  const localRanks = new Map<T, number>()
  const accounts = new Map<CatalogPreference, { pins: Set<string>; ranks: Map<string, number> }>()
  for (const row of rows) {
    const organization = pref(row)
    let index = accounts.get(organization)
    if (!index) {
      const ranks = new Map<string, number>()
      if (mode === 'manual')
        organization.manualOrder.forEach((id, i) => {
          if (!ranks.has(id)) ranks.set(id, i)
        })
      index = { pins: new Set(organization.pins), ranks }
      accounts.set(organization, index)
    }
    if (index.pins.has(row.thread.id)) pinned.add(row)
    const rank = index.ranks.get(row.thread.id)
    if (rank !== undefined) localRanks.set(row, rank)
  }
  const sorted = [...rows].sort((a, b) => {
    const tier = Number(pinned.has(b)) - Number(pinned.has(a))
    if (tier) return tier
    const pending = Number(showsAttention(b)) - Number(showsAttention(a))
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
  const local = applyScopedManualOrder(
    sorted,
    (r) => (showsAttention(r) ? null : JSON.stringify([r.target, r.epoch, pinned.has(r)])),
    (r) => localRanks.get(r) ?? Number.MAX_SAFE_INTEGER,
  )
  if (!manualRank) return local
  return applyScopedManualOrder(
    local,
    (r) => {
      if (showsAttention(r) || !editable(r)) return null
      // A filtered first move leaves hidden legacy rows with only a local slot.
      // Keep that slot, but let genuinely new rows follow ranked sessions.
      if (manualRank(r) === undefined && localRanks.has(r)) return null
      return String(pinned.has(r))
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
