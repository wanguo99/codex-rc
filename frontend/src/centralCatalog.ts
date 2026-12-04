import { sessionKey, type CentralRow, type CentralSchema } from './centralScope'
import { filterAndSortRows, type CatalogPreference, type Filter, type SortMode } from './domain/catalog'
export {
  directoryKey,
  sectionKey,
  sections,
  type Filter,
  type ViewMode,
  type SortMode,
} from './domain/catalog'
export type Section = import('./domain/catalog').Section<CentralRow>
type Group = CentralSchema<'CatalogGroup'>
export function listRows(
  groups: Group[],
  filter: Filter,
  selectedTarget: string,
  pref: (r: CentralRow) => CatalogPreference,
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
  return filterAndSortRows(rows, filter, selectedTarget, pref, time, mode)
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
