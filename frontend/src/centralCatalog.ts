import { directoryPath, collapseKey } from './sessionGroups'
import { sessionKey, type CentralRow, type CentralSchema } from './centralScope'
import {
  compareThreads,
  compareGroups,
  compareNames,
  isAbnormal,
  isOtherSource,
  type SortMode,
} from './sessionSorting'
type Group = CentralSchema<'CatalogGroup'>
type Pref = { pins: string[]; hidden: string[]; manualOrder: string[]; seen: Record<string, string | null> }
export type { SortMode } from './sessionSorting'
export type ViewMode = 'flat' | 'directory'
export type Filter =
  | 'all'
  | 'attention'
  | 'archived'
  | 'hidden'
  | 'active'
  | 'idle'
  | 'unloaded'
  | 'unread'
  | 'pinned'
  | 'attached'
  | 'error'
  | 'source-cli'
  | 'source-other'
export type Section = {
  id: string
  target: string
  label: string
  cwd: string
  rows: CentralRow[]
  attention: boolean
}
const dir = (r: CentralRow) => directoryPath(r.thread.cwd)
export const directoryKey = (r: CentralRow) => JSON.stringify([r.target, dir(r)])
export const sectionKey = (id: string) => collapseKey(id)
export function listRows(
  groups: Group[],
  filter: Filter,
  selectedTarget: string,
  pref: (r: CentralRow) => Pref,
  time: (r: CentralRow) => number,
  mode: SortMode,
): CentralRow[] {
  const rows = groups.flatMap((g) =>
    (g.page?.threads ?? []).map((thread) => ({
      target: g.targetId,
      label: g.label,
      epoch: g.page!.epoch,
      thread,
      loaded: g.page!.loadedIds.includes(thread.id) ? true : g.page!.loadedComplete ? false : null,
    })),
  )
  const allowed = rows.filter((r) => {
    if (selectedTarget && r.target !== selectedTarget) return false
    if (filter === 'attention') return r.thread.needsAttention
    if (filter === 'archived') return true
    const hidden = pref(r).hidden.includes(r.thread.id)
    if (filter === 'hidden') return hidden
    if (hidden) return false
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
  const rank = (r: CentralRow) => {
    const i = pref(r).manualOrder.indexOf(r.thread.id)
    return i < 0 ? Number.MAX_SAFE_INTEGER : i
  }
  return allowed.sort((a, b) => {
    const pending = Number(b.thread.needsAttention) - Number(a.thread.needsAttention)
    const pinned = Number(pref(b).pins.includes(b.thread.id)) - Number(pref(a).pins.includes(a.thread.id))
    if (pending) return pending
    if (!a.thread.needsAttention && pinned) return pinned
    if (mode === 'manual' && selectedTarget && !a.thread.needsAttention) {
      const manual = rank(a) - rank(b)
      if (manual) return manual
    }
    return (
      compareThreads(a, b, mode, (r) => r.thread, time) ||
      compareNames(a.label, b.label) ||
      a.thread.id.localeCompare(b.thread.id)
    )
  })
}
export function sections(
  rows: CentralRow[],
  view: ViewMode,
  mode: SortMode,
  time: (r: CentralRow) => number,
): Section[] {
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
  const grouped = new Map<string, Section>()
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
export function sampleOrder(
  groups: Group[],
  previous: Map<string, number>,
  versions?: Record<string, { epoch: string }> | null,
) {
  const next = new Map<string, number>()
  for (const g of groups)
    if (g.page)
      for (const t of g.page.threads) {
        const key = sessionKey(g.targetId, g.page.epoch, t.id)
        next.set(key, t.lastInputAt ?? previous.get(key) ?? t.recencyAt ?? 0)
      }
  for (const [key, time] of previous) {
    const [target, epoch] = JSON.parse(key) as [string, string, string]
    if (groups.some((g) => g.targetId === target && !g.page) && versions?.[target]?.epoch === epoch)
      next.set(key, time)
  }
  return next
}
