import { computed, ref, shallowReactive, type Ref } from 'vue'
import type { EnvironmentCatalogResult, CatalogPage } from '../../domain/environment'
import {
  scopeKey,
  sessionKey,
  sessionRefKey as rowKey,
  type EnvironmentScope,
  type SessionRef,
} from '../../domain/scope'
import type { ThreadSummary } from '../../domain/session'
import { isKnownTime } from '../../domain/sessionSorting'

export type SessionRowRef = SessionRef & {
  muted?: boolean
  indexedHit?: boolean
  thread: ThreadSummary
  label: string
  loaded: boolean | null
}
export { rowKey }

// A mute event carries no session IDs. While its settings read is in flight,
// allow existing, unchanged alerts to stay open without surfacing new ones.
export function captureSessionAlerts(
  rows: Readonly<Ref<SessionRowRef[]>>,
  pending: Readonly<
    Ref<
      (EnvironmentScope & {
        items: { threadId: string; pendingKeys: string[]; pendingUncertain: boolean }[]
      })[]
    >
  >,
) {
  const alerts = computed(() => {
    const signatures = new Map<string, string>()
    for (const row of rows.value) {
      const { lastAgentVersion, lastMessage, needsAttention, pendingKeys, pendingUncertain } = row.thread
      signatures.set(
        rowKey(row),
        JSON.stringify([lastAgentVersion, lastMessage, needsAttention, pendingKeys, pendingUncertain]),
      )
    }
    for (const index of pending.value)
      for (const item of index.items) {
        const key = sessionKey(index.target, index.epoch, item.threadId)
        const keys = JSON.stringify([item.pendingKeys, item.pendingUncertain])
        signatures.set(key, (signatures.get(key) ?? '') + keys)
      }
    return signatures
  })
  const before = alerts.value
  return (scope: SessionRef) => {
    const key = rowKey(scope)
    return before.has(key) && before.get(key) === alerts.value.get(key)
  }
}

export const resultTarget = (result: EnvironmentCatalogResult) =>
  result.kind === 'ready' ? result.page.target : result.target
export const loadedState = (page: CatalogPage, id: string) =>
  page.loadedIds.includes(id) ? true : page.loadedComplete ? false : null

/** One catalog projection and recency cache per mounted, verified workspace. */
export function useSessionCatalog(
  label: (target: string) => string,
  cancelReads?: (scope: EnvironmentScope, resetDepth?: boolean) => void,
) {
  const catalog = ref<EnvironmentCatalogResult[]>([])
  const inputTimes = shallowReactive(new Map<string, number>())
  const refs = computed<SessionRowRef[]>(() =>
    catalog.value.flatMap((result) => {
      if (result.kind !== 'ready') return []
      const { target, epoch, rows, loadedIds, loadedComplete, indexedHits } = result.page
      const loaded = new Set(loadedIds)
      const hits = indexedHits && new Set(indexedHits)
      const name = label(target)
      return rows.map((thread) => ({
        target,
        epoch,
        threadId: thread.id,
        indexedHit: hits?.has(thread.id),
        thread,
        label: name,
        loaded: loaded.has(thread.id) ? true : loadedComplete ? false : null,
      }))
    }),
  )
  // One index per verified projection. A saved locator never grants access
  // after a target or its connection epoch leaves the catalog.
  const rowsByKey = computed(() => new Map(refs.value.map((row) => [rowKey(row), row])))
  const scopes = computed(
    () => new Set(catalog.value.flatMap((r) => (r.kind === 'ready' ? [scopeKey(r.page)] : []))),
  )
  const restoredRow = ref<SessionRowRef | null>(null)
  function currentRowScope(scope: EnvironmentScope) {
    return scopes.value.has(scopeKey(scope))
  }
  function currentRow(ref: SessionRef) {
    const fallback = restoredRow.value
    return (
      rowsByKey.value.get(rowKey(ref)) ??
      (fallback && rowKey(fallback) === rowKey(ref) && currentRowScope(ref) ? fallback : undefined)
    )
  }
  /** A missing row is conclusive only in a response for the still-current
   * selection. A cancelled lookup must leave the user's new selection alone. */
  async function restoreRow(
    scope: SessionRef,
    read: () => Promise<CatalogPage>,
    current: () => boolean,
  ): Promise<SessionRowRef | null | undefined> {
    const valid = () => current() && currentRowScope(scope)
    if (!valid()) return
    const existing = currentRow(scope)
    if (existing) return existing
    const page = await read()
    if (!valid() || scopeKey(page) !== scopeKey(scope)) return
    // A foreground refresh can have published a more recent row during I/O.
    const refreshed = currentRow(scope)
    if (refreshed) return refreshed
    const thread = page.rows.find((item) => item.id === scope.threadId)
    if (!thread) return null
    return (restoredRow.value = {
      ...scope,
      thread,
      label: label(scope.target),
      loaded: loadedState(page, scope.threadId),
    })
  }
  function inputTime(row: SessionRowRef) {
    const { lastInputAt, recencyAt, status } = row.thread
    if (isKnownTime(lastInputAt)) return lastInputAt
    // A passive catalog entry may have changed since this thread was attached.
    // Only bridge missing live snapshots, never freeze a fallback or a zero.
    const remembered = status === 'notLoaded' ? undefined : inputTimes.get(rowKey(row))
    return remembered ?? recencyAt ?? 0
  }

  function rememberInputTimes(live: ReadonlySet<string>) {
    for (const row of refs.value) {
      const { lastInputAt, status } = row.thread
      if (status === 'notLoaded') inputTimes.delete(rowKey(row))
      else if (isKnownTime(lastInputAt)) inputTimes.set(rowKey(row), lastInputAt)
    }
    pruneTimes((scope) => live.has(scopeKey(scope)))
  }
  function pruneTimes(keep: (scope: EnvironmentScope) => boolean) {
    for (const key of inputTimes.keys()) {
      const [target, epoch] = JSON.parse(key) as [string, string, string]
      if (!keep({ target, epoch })) inputTimes.delete(key)
    }
  }
  // A binding can change without a new epoch. Retire the source fields too:
  // a refresh may still commit these rows after the invalidation.
  function forgetTargetState(target: string) {
    for (const entry of catalog.value)
      if (entry.kind === 'ready' && entry.page.target === target) cancelReads?.(entry.page, true)
    pruneTimes((scope) => scope.target !== target)
    function clear(row: SessionRowRef | null) {
      if (row?.target !== target) return
      delete row.thread.terminalSlots
      delete row.thread.lastInputAt
    }
    refs.value.forEach(clear)
    clear(restoredRow.value)
    if (restoredRow.value?.target === target) restoredRow.value = null
    // Same-epoch history fallback and held pagination belong to the
    // previous binding. Keep only the slot until fresh rows arrive.
    replaceCatalog(target, { kind: 'loading', target })
  }
  function removeRow(
    scope: SessionRef,
    retire = false,
    interrupt: (scope: SessionRef) => void = (s) => cancelReads?.(s),
  ) {
    // A previously started directory or continuation can still contain
    // this row, even after the service confirmed its removal.
    interrupt(scope)
    if (retire) {
      inputTimes.delete(rowKey(scope))
      if (restoredRow.value && rowKey(restoredRow.value) === rowKey(scope)) restoredRow.value = null
    }
    const key = scopeKey(scope)
    catalog.value = catalog.value.map((entry) => {
      if (entry.kind !== 'ready' || scopeKey(entry.page) !== key) return entry
      const { page } = entry
      return {
        ...entry,
        page: {
          ...page,
          rows: page.rows.filter((row) => row.id !== scope.threadId),
          loadedIds: retire ? page.loadedIds.filter((id) => id !== scope.threadId) : page.loadedIds,
        },
      }
    })
  }
  function resetCatalog() {
    catalog.value = []
  }
  function retainTargets(allowed: ReadonlySet<string>) {
    catalog.value = catalog.value.filter((item) => allowed.has(resultTarget(item)))
  }
  function stageTargets(allowed: ReadonlySet<string>) {
    for (const target of allowed) {
      if (!catalog.value.some((item) => resultTarget(item) === target))
        replaceCatalog(target, { kind: 'loading', target })
    }
  }
  function replaceCatalog(target: string, result: EnvironmentCatalogResult) {
    // Keep the target's last slot stable for held gestures. Drop every old
    // epoch in one publication, including on denial during a reconnect.
    const next: EnvironmentCatalogResult[] = []
    let slot: number | undefined
    for (const item of catalog.value) {
      if (resultTarget(item) === target) slot = next.length
      else next.push(item)
    }
    next.splice(slot ?? next.length, 0, result)
    catalog.value = next
  }
  return {
    catalog,
    forgetTargetState,
    resetCatalog,
    removeRow,
    retainTargets,
    stageTargets,
    replaceCatalog,
    refs,
    restoredRow,
    currentRowScope,
    currentRow,
    restoreRow,
    inputTime,
    rememberInputTimes,
  }
}
