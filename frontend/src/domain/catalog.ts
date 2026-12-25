import { directoryPath, collapseKey } from '../sessionGroups'
import { compareThreads, compareGroups, compareNames, isAbnormal, type SortMode } from '../sessionSorting'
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
export type ViewMode = 'flat' | 'directory'
export type Filter = 'all' | 'attention' | 'archived' | 'active' | 'loaded' | 'unloaded' | 'unread' | 'error'
export type Section<T> = {
  id: string
  target: string
  label: string
  cwd: string
  rows: T[]
  attention: boolean
  pinned: boolean
}
const dir = (r: CatalogRow) => directoryPath(r.thread.cwd)
export const showsAttention = (row: CatalogRow) => !row.muted && row.thread.needsAttention
export const showsUnread = (row: CatalogRow, pref: CatalogPreference) =>
  !row.muted && !!row.thread.lastAgentVersion && pref.seen[row.thread.id] !== row.thread.lastAgentVersion
export const directoryKey = (r: CatalogRow) => JSON.stringify([r.target, dir(r)])
export const sectionKey = (id: string) => collapseKey(id)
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
  return mode === 'manual'
    ? applyScopedManualOrder(
        sorted,
        (row) =>
          showsAttention(row)
            ? null
            : JSON.stringify([row.target, row.epoch, pref(row).pins.includes(row.thread.id)]),
        rank,
      )
    : sorted
}
export function sections<T extends CatalogRow>(
  rows: T[],
  view: ViewMode,
  mode: SortMode,
  time: (r: T) => number,
  pref: (r: T) => CatalogPreference,
): Section<T>[] {
  const flat = view === 'flat'
  const grouped = new Map<string, Section<T>>()
  for (const row of rows) {
    // A mixed directory must not bring ordinary rows above another directory's pins.
    const pinned = pref(row).pins.includes(row.thread.id)
    const base = flat ? 'flat' : directoryKey(row)
    const id = pinned ? 'pinned:' + base : base
    let group = grouped.get(id)
    if (!group) {
      group = {
        id,
        target: flat ? '' : row.target,
        label: flat ? '' : row.label,
        cwd: flat ? '' : dir(row),
        rows: [],
        pinned,
        attention: false,
      }
      grouped.set(id, group)
    }
    group.rows.push(row)
    group.attention ||= showsAttention(row)
  }
  return [...grouped.values()].sort(
    (a, b) =>
      Number(b.pinned) - Number(a.pinned) ||
      Number(b.attention) - Number(a.attention) ||
      compareGroups(
        { path: a.cwd, items: a.rows },
        { path: b.cwd, items: b.rows },
        mode,
        (r) => r.thread,
        time,
      ) ||
      compareNames(a.label, b.label) ||
      a.id.localeCompare(b.id),
  )
}
