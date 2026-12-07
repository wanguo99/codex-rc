import { computed, ref } from 'vue'
import type { EnvironmentCatalogResult } from '../domain/environment'
import { scopeKey, sessionKey, type EnvironmentScope, type SessionRef } from '../domain/scope'
import type { ThreadSummary } from '../domain/session'

export type SessionRowRef = SessionRef & { thread: ThreadSummary; label: string; loaded: boolean | null }
export const rowKey = (row: SessionRef) => sessionKey(row.target, row.epoch, row.threadId)

/** One catalog projection and recency cache per mounted, verified workspace. */
export function useSessionCatalog(label: (target: string) => string) {
  const catalog = ref<EnvironmentCatalogResult[]>([])
  const inputTimes = new Map<string, number>()
  const refs = computed<SessionRowRef[]>(() =>
    catalog.value.flatMap((result) =>
      result.kind === 'ready'
        ? result.page.rows.map((thread) => ({
            target: result.page.target,
            epoch: result.page.epoch,
            threadId: thread.id,
            thread,
            label: label(result.page.target),
            loaded: result.page.loadedIds.includes(thread.id)
              ? true
              : result.page.loadedComplete
                ? false
                : null,
          }))
        : [],
    ),
  )
  const restoredRow = ref<SessionRowRef | null>(null)
  function currentRowScope(scope: EnvironmentScope) {
    return catalog.value.some((r) => r.kind === 'ready' && scopeKey(r.page) === scopeKey(scope))
  }
  function currentRow(ref: SessionRef) {
    const fallback = restoredRow.value
    return (
      refs.value.find((row) => rowKey(row) === rowKey(ref)) ??
      (fallback && rowKey(fallback) === rowKey(ref) && currentRowScope(ref) ? fallback : undefined)
    )
  }
  function inputTime(row: SessionRowRef) {
    return (
      row.thread.lastInputAt ??
      inputTimes.get(sessionKey(row.target, row.epoch, row.threadId)) ??
      row.thread.recencyAt ??
      0
    )
  }

  function rememberInputTimes(live: ReadonlySet<string>) {
    for (const row of refs.value) inputTimes.set(rowKey(row), inputTime(row))
    for (const key of inputTimes.keys()) {
      const [target, epoch] = JSON.parse(key) as [string, string, string]
      if (!live.has(scopeKey({ target, epoch }))) inputTimes.delete(key)
    }
  }
  return { catalog, refs, restoredRow, currentRowScope, currentRow, inputTime, rememberInputTimes }
}
