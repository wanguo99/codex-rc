import { directoryPath, collapseKey } from './sessionGroups'
import { sessionKey, type CentralRow, type CentralSchema } from './centralScope'
type Group = CentralSchema<'CatalogGroup'>
type Pref = { pins: string[]; hidden: string[]; manualOrder: string[]; seen: Record<string, string | null> }
export type SortMode = 'recent' | 'oldest' | 'directory' | 'manual'
export type ViewMode = 'flat' | 'directory'
export type Filter = 'all' | 'attention' | 'archived' | 'hidden' | 'active' | 'idle' | 'unloaded'
export type Section = {
  id: string
  target: string
  label: string
  cwd: string
  rows: CentralRow[]
  attention: boolean
}
const collator = new Intl.Collator('zh-CN', { numeric: true, sensitivity: 'base' })
const basename = (p: string) => p.split('/').filter(Boolean).at(-1) ?? p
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
    return true
  })
  const rank = (r: CentralRow) => {
    const i = pref(r).manualOrder.indexOf(r.thread.id)
    return i < 0 ? Number.MAX_SAFE_INTEGER : i
  }
  return allowed.sort((a, b) => {
    const pending = Number(b.thread.needsAttention) - Number(a.thread.needsAttention)
    const pinned = Number(pref(b).pins.includes(b.thread.id)) - Number(pref(a).pins.includes(a.thread.id))
    if (pending || pinned) return pending || pinned
    if (mode === 'manual' && selectedTarget) {
      const manual = rank(a) - rank(b)
      if (manual) return manual
    }
    if (mode === 'directory') {
      const byDir =
        Number(!dir(a)) - Number(!dir(b)) ||
        collator.compare(basename(dir(a)), basename(dir(b))) ||
        collator.compare(dir(a), dir(b))
      if (byDir) return byDir
    }
    const t1 = time(a),
      t2 = time(b)
    return (
      Number(Boolean(t2)) - Number(Boolean(t1)) ||
      (mode === 'oldest' ? t1 - t2 : t2 - t1) ||
      collator.compare(a.label, b.label) ||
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
  const stamp = (group: Section) => {
    const values = group.rows.map(time).filter((v) => Number.isFinite(v) && v > 0)
    return values.length ? (mode === 'oldest' ? Math.min(...values) : Math.max(...values)) : 0
  }
  return [...grouped.values()].sort((a, b) => {
    const attention = Number(b.attention) - Number(a.attention)
    if (attention) return attention
    if (mode !== 'directory') {
      const x = stamp(a),
        y = stamp(b)
      const t = Number(Boolean(y)) - Number(Boolean(x)) || (mode === 'oldest' ? x - y : y - x)
      if (t) return t
    }
    return (
      Number(!a.cwd) - Number(!b.cwd) ||
      collator.compare(basename(a.cwd), basename(b.cwd)) ||
      collator.compare(a.cwd, b.cwd) ||
      collator.compare(a.label, b.label) ||
      a.id.localeCompare(b.id)
    )
  })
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
