import { computed, onScopeDispose, shallowReactive, shallowRef, triggerRef, watch, type Ref } from 'vue'
import { scopeTarget, type SessionRef } from '../../domain/scope'
import type { SessionTimes } from '../../domain/session'
import { isKnownTime, tracksMessageTime, type SortMode } from '../../domain/sessionSorting'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'

export type SessionTimeSource = {
  updating: () => boolean
  read: (ref: SessionRef, archived: boolean, signal: AbortSignal) => Promise<SessionTimes>
  current: (row: Row, signal: AbortSignal) => boolean
  // Local key from the verified workspace. No identity request per row.
  identityKey: () => string
  retryDelay(error: unknown): number | undefined
}
type Entry = { row: Row; key: string; archived: boolean }
type Failure = { count: number; exhausted: boolean; timer?: ReturnType<typeof setTimeout> }
const needsInputTime = ({ thread }: Row) => !isKnownTime(thread.lastInputAt) && !isKnownTime(thread.recencyAt)

/** Share a single time projection between the clock, row order and directory order.
 * Only filtered, already paged rows are candidates. The queue never follows a cursor. */
export function useSessionMessageTimes(
  rows: Readonly<Ref<Row[]>>,
  archived: Readonly<Ref<boolean>>,
  sort: Readonly<Ref<SortMode>>,
  source: SessionTimeSource,
) {
  const visible = shallowReactive(new Set<string>())
  const byInput = computed(() => sort.value === 'recent' || sort.value === 'oldest')
  const cache = shallowRef(new Map<string, SessionTimes>())
  const running = new Map<string, { key: string; controller: AbortController }>()
  const retries = new Map<string, Failure>()
  let publishTimer: ReturnType<typeof setTimeout> | undefined
  let disposed = false

  function clockVisible(row: Row, shown: boolean) {
    if (shown) visible.add(rowKey(row))
    else visible.delete(rowKey(row))
  }
  const entries = computed(() => {
    const owner = source.identityKey()
    const archive = archived.value
    return rows.value.map((row) => {
      const { updatedAt, recencyAt, status } = row.thread
      const key = JSON.stringify([row.target, owner, rowKey(row), archive, updatedAt, recencyAt, status])
      return { row, archived: archive, key }
    })
  })
  // The demand depends on the unmodified catalog, never on an order produced
  // by a lookup. Scrolling or reordering cannot re-queue a completed read.
  const requested = computed(() => {
    if (source.updating()) return new Map<string, Entry>()
    const mode = sort.value
    const byMessage = mode === 'message-recent' || mode === 'message-oldest'
    const first: Entry[] = []
    const rest: Entry[] = []
    for (const entry of entries.value) {
      const { row } = entry
      const { status, lastMessageAt } = row.thread
      if (!tracksMessageTime(entry.archived, status)) continue
      const shown = visible.has(rowKey(row))
      if (((shown || byMessage) && !isKnownTime(lastMessageAt)) || (byInput.value && needsInputTime(row))) {
        if (shown) first.push(entry)
        else rest.push(entry)
      }
    }
    return new Map([...first, ...rest].map((entry) => [entry.key, entry]))
  })
  const timedRows = computed(() =>
    entries.value.map(({ row, key }) => {
      const times = cache.value.get(key)
      if (!times) return row
      const thread = row.thread
      // Filling in a clock must not move manual slots or replace native recency.
      const lastInputAt = byInput.value && needsInputTime(row) ? times.lastInputAt : thread.lastInputAt
      const lastMessageAt = isKnownTime(thread.lastMessageAt) ? thread.lastMessageAt : times.lastMessageAt
      return { ...row, thread: { ...thread, lastInputAt, lastMessageAt } }
    }),
  )
  const currentKeys = computed(() => new Set(entries.value.map((entry) => entry.key)))
  function forgetTarget(target: string) {
    running.get(target)?.controller.abort()
    for (const key of cache.value.keys()) if (scopeTarget(key) === target) cache.value.delete(key)
    for (const [key, retry] of retries) {
      if (scopeTarget(key) !== target) continue
      clearTimeout(retry.timer)
      retries.delete(key)
    }
    triggerRef(cache)
  }
  function trimCache() {
    // Retain every currently sorted key even across more than 500 paged rows.
    // Evict stale metadata and past filters before any current row.
    const limit = Math.max(500, currentKeys.value.size)
    if (cache.value.size <= limit) return
    for (const key of cache.value.keys()) {
      if (!currentKeys.value.has(key)) cache.value.delete(key)
      if (cache.value.size <= limit) break
    }
  }
  // Deduplicate immediately, but sort and patch the DOM once per burst.
  // A single lookup or the final response is published without a timer wait.
  function publish() {
    if (publishTimer === undefined) return
    clearTimeout(publishTimer)
    publishTimer = undefined
    triggerRef(cache)
  }
  async function load({ row, key, archived }: Entry, controller: AbortController) {
    const signal = controller.signal
    const current = () =>
      !disposed && !signal.aborted && requested.value.has(key) && source.current(row, signal)
    try {
      const times = await source.read(row, archived, AbortSignal.any([signal, AbortSignal.timeout(15000)]))
      if (!current()) return
      cache.value.set(key, {
        lastInputAt: isKnownTime(times.lastInputAt) ? times.lastInputAt : null,
        lastMessageAt: isKnownTime(times.lastMessageAt) ? times.lastMessageAt : null,
      })
      publishTimer ??= setTimeout(publish, 100)
      retries.delete(key)
      trimCache()
    } catch (error) {
      if (!current()) return
      const wait = source.retryDelay(error)
      const count = (retries.get(key)?.count ?? 0) + 1
      const retry: Failure = { count, exhausted: wait === undefined || count > 2 }
      if (!retry.exhausted)
        retry.timer = setTimeout(
          () => {
            retry.timer = undefined
            pump()
          },
          Math.max(600 * count, wait ?? 0),
        )
      retries.set(key, retry)
    } finally {
      running.delete(row.target)
      pump()
    }
  }
  function pump() {
    if (disposed || globalThis.document?.visibilityState === 'hidden') return
    for (const [key, entry] of requested.value) {
      if (running.size >= 2) break
      if (running.has(entry.row.target) || cache.value.has(key)) continue
      const failure = retries.get(key)
      if (failure?.exhausted || failure?.timer) continue
      const controller = new AbortController()
      if (!source.current(entry.row, controller.signal)) continue
      running.set(entry.row.target, { key, controller })
      void load(entry, controller)
    }
    if (!running.size) publish()
  }
  watch(
    requested,
    (next, before) => {
      for (const key of before?.keys() ?? []) {
        if (next.has(key)) continue
        clearTimeout(retries.get(key)?.timer)
        retries.delete(key)
      }
      for (const { key, controller } of running.values()) if (!next.has(key)) controller.abort()
      trimCache()
      pump()
    },
    { immediate: true },
  )
  globalThis.document?.addEventListener('visibilitychange', pump)
  onScopeDispose(() => {
    globalThis.document?.removeEventListener('visibilitychange', pump)
    disposed = true
    for (const { controller } of running.values()) controller.abort()
    for (const retry of retries.values()) clearTimeout(retry.timer)
    clearTimeout(publishTimer)
    cache.value.clear()
  })
  return { timedRows, clockVisible, forgetTarget }
}
