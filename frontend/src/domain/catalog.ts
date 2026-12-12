import { directoryPath, collapseKey } from '../sessionGroups'
import {
  compareThreads,
  compareGroups,
  compareNames,
  isAbnormal,
  isOtherSource,
  type SortMode,
} from '../sessionSorting'
import type { EnvironmentScope } from './scope'
import type { ThreadSummary } from './session'
import { applyScopedManualOrder } from './manualOrder'

export type CatalogRow = EnvironmentScope & {
  label: string
  thread: Pick<
    ThreadSummary,
    'id' | 'title' | 'cwd' | 'source' | 'needsAttention' | 'attached' | 'lastAgentVersion' | 'lastMessageAt'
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
export type Filter =
  | 'all'
  | 'attention'
  | 'archived'
  | 'active'
  | 'loaded'
  | 'idle'
  | 'unloaded'
  | 'unread'
  | 'pinned'
  | 'attached'
  | 'error'
  | 'source-cli'
  | 'source-other'
export type Section<T> = {
  id: string
  target: string
  label: string
  cwd: string
  rows: T[]
  attention: boolean
}
const dir = (r: CatalogRow) => directoryPath(r.thread.cwd)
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
    if (filter === 'attention') return r.thread.needsAttention
    if (filter === 'archived') return true
    if (filter === 'loaded') return r.loaded === true
    if (filter === 'active' || filter === 'idle') return r.thread.status === filter
    if (filter === 'unloaded') return r.loaded === false
    if (filter === 'pinned') return pref(r).pins.includes(r.thread.id)
    if (filter === 'unread')
      return !!r.thread.lastAgentVersion && pref(r).seen[r.thread.id] !== r.thread.lastAgentVersion
    if (filter === 'attached') return r.thread.attached
    if (filter === 'error') return isAbnormal(r.thread.status)
    if (filter === 'source-cli') return r.thread.source === 'cli'
    if (filter === 'source-other') return isOtherSource(r.thread.source)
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
    const pending = Number(b.thread.needsAttention) - Number(a.thread.needsAttention)
    const pinned = Number(pref(b).pins.includes(b.thread.id)) - Number(pref(a).pins.includes(a.thread.id))
    if (pending) return pending
    if (!a.thread.needsAttention && pinned) return pinned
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
          row.thread.needsAttention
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
): Section<T>[] {
  if (view === 'flat')
    return rows.length
      ? [
          {
            id: 'flat',
            target: '',
            label: '',
            cwd: '',
            rows,
            attention: rows.some((r) => r.thread.needsAttention),
          },
        ]
      : []
  const grouped = new Map<string, Section<T>>()
  for (const row of rows) {
    const id = directoryKey(row)
    let group = grouped.get(id)
    if (!group) {
      group = { id, target: row.target, label: row.label, cwd: dir(row), rows: [], attention: false }
      grouped.set(id, group)
    }
    group.rows.push(row)
    group.attention ||= row.thread.needsAttention
  }
  return [...grouped.values()].sort(
    (a, b) =>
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
