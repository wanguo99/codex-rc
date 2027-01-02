import type { EnvironmentRef, EnvironmentScope } from './scope'
import type { ThreadSummary } from './session'

export type EnvironmentSummary = EnvironmentRef & {
  label: string
  manageable: boolean
  configRevision?: number
  terminalRestricted?: boolean
  connection: 'offline' | 'connecting' | 'online' | 'failed' | 'unknown'
}
/** Return the authorized online record for this target. Callers still verify the exact epoch. */
export function onlineManagedTarget(environments: readonly EnvironmentSummary[], scope: EnvironmentRef) {
  return environments.find(
    (env) => env.target === scope.target && env.manageable && env.connection === 'online',
  )
}
export type DeviceConnectionState = 'online' | 'offline' | 'failed'

/** Aggregate only the current owner's usable targets; an explicit failure wins over online peers. */
export function summarizeDeviceConnections(
  environments: readonly Pick<EnvironmentSummary, 'manageable' | 'connection'>[],
): DeviceConnectionState {
  const usable = environments.filter((environment) => environment.manageable)
  if (usable.some((environment) => environment.connection === 'failed')) return 'failed'
  if (usable.some((environment) => environment.connection === 'online')) return 'online'
  return 'offline'
}
export type CatalogPage = EnvironmentScope & {
  indexedHits?: string[]
  rows: ThreadSummary[]
  nextCursor: string | null
  consumedCursors?: readonly string[]
  loadedIds: string[]
  loadedComplete: boolean
}
export type EnvironmentCatalogResult =
  (EnvironmentRef & { kind: 'loading' | 'unavailable' }) | { kind: 'ready'; page: CatalogPage }
export type CatalogQuery = { search: string; archived: boolean }

export function mergeActiveCatalog(active: CatalogPage, history: CatalogPage): CatalogPage {
  if (active.target !== history.target || active.epoch !== history.epoch) throw new Error('会话连接已变化。')
  const historical = new Set(history.rows.map((row) => row.id))
  return {
    ...history,
    rows: [...active.rows.filter((row) => !historical.has(row.id)), ...history.rows],
    loadedIds: [...new Set([...active.loadedIds.filter((id) => !historical.has(id)), ...history.loadedIds])],
    loadedComplete: active.loadedComplete && history.loadedComplete,
  }
}

/** Append a continuation while retaining the earlier snapshot for duplicate IDs. */
export function mergeCatalogPage(page: CatalogPage, next: CatalogPage): CatalogPage {
  if (page.target !== next.target || page.epoch !== next.epoch || !page.nextCursor)
    throw new Error('会话分页已变化')
  // The chain belongs to this snapshot, including continuations reconstructed
  // by refresh. Reject a cycle before publishing any rows from the bad page.
  const consumedCursors = [...(page.consumedCursors ?? []), page.nextCursor]
  if (next.nextCursor && consumedCursors.includes(next.nextCursor)) throw new Error('会话分页未推进。')
  return {
    ...page,
    consumedCursors: next.nextCursor ? consumedCursors : undefined,
    ...(page.indexedHits || next.indexedHits
      ? { indexedHits: [...new Set([...(page.indexedHits ?? []), ...(next.indexedHits ?? [])])] }
      : {}),
    rows: [...new Map([...next.rows, ...page.rows].map((row) => [row.id, row])).values()],
    nextCursor: next.nextCursor,
    loadedIds: [...new Set([...page.loadedIds, ...next.loadedIds])],
    loadedComplete: page.loadedComplete && next.loadedComplete,
  }
}
