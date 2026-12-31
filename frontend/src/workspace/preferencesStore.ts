import { onBeforeUnmount, reactive, ref, shallowReactive } from 'vue'
import { ApiError } from '../api'
import { scopeKey, sessionRefKey, type SessionRef, type EnvironmentScope as Scope } from '../domain/scope'
import {
  emptyOrganization,
  type Organization,
  type PreferencePort,
  type SessionOrder,
  type PreferenceSnapshot as View,
} from '../domain/preferences'
const empty = emptyOrganization()
const key = scopeKey
const ACCOUNT_RETRY_MS = 30_000
const INITIAL_ORDER_WAIT_MS = 250
const PREFERENCE_READ_MS = 15_000

/** Per-mounted-user, per-target/epoch CAS. No browser storage of server session IDs. */
export function useScopedPreferences(port: PreferencePort) {
  const records = reactive<Record<string, View>>({})
  const notices = ref<Record<string, string>>({})
  const busy = ref<Record<string, symbol>>({})
  const edits = new Map<string, Promise<boolean>>()
  const reads = new Map<string, AbortController>()
  const retries = new Map<string, ReturnType<typeof setTimeout>>()
  function cancelRetry(k: string) {
    clearTimeout(retries.get(k))
    retries.delete(k)
  }
  const ordering = shallowReactive(new Map<string, ReturnType<typeof setTimeout>>())
  // The WSS preference revision is per connection. It is independent of the
  // account CAS returned by H073. Keep changes observed during reads and writes.
  const latest = new Map<string, number>()
  const revisions = new Map<string, { revision: number; retryAt?: number }>()
  let active = true
  function data(scope: Scope): Organization {
    return records[key(scope)]?.data ?? empty
  }
  const loaded = (scope: Scope) => !!records[key(scope)]
  const initialRead = (scope: Scope) => ordering.has(key(scope))
  function reveal(k: string) {
    clearTimeout(ordering.get(k))
    ordering.delete(k)
  }
  const accountScope = (scope: Scope) => records[key(scope)]?.scope ?? null
  const editable = (scope: Scope) => !!(records[key(scope)]?.writable || records[key(scope)]?.temporary)
  const temporary = (scope: Scope) => !!records[key(scope)]?.temporary
  // Independent overlays so a temporary reorder in one pin tier survives
  // sorting the other. Never retain these across an account or epoch change.
  const preview = shallowReactive(new Map<boolean, Map<string, number>>())
  // A first verified native account can keep its connection epoch. Also
  // invalidate moves begun before that account was known.
  const orderGeneration = ref(0)
  function resetOrder() {
    preview.clear()
    orderGeneration.value++
  }
  function manualRank(row: SessionRef) {
    const view = records[key(row)]
    if (!view) return
    const n =
      preview.get(view.data.pins.includes(row.threadId))?.get(sessionRefKey(row)) ??
      view.manualRanks?.[row.threadId]
    return Number.isSafeInteger(n) ? n : undefined
  }
  async function pull({ target, epoch }: Scope, revision?: number, force = false) {
    if (!active) return
    const scope = { target, epoch }
    const k = key(scope)
    revision = Math.max(revision ?? 0, latest.get(k) ?? 0)
    latest.set(k, revision)
    if (busy.value[k] || reads.has(k)) return
    const cached = revisions.get(k)
    if (!force && cached?.revision === revision) {
      if (cached.retryAt === undefined || performance.now() < cached.retryAt) return
    }
    // A failed forced reread must not suppress the next catalog read.
    revisions.delete(k)
    cancelRetry(k)
    const ctl = new AbortController()
    reads.set(k, ctl)
    // Give fast responses a chance to pin rows before first paint. A slow
    // account lookup must not block opening history or lose a late reading mark.
    if (!loaded(scope) && !notices.value[k])
      ordering.set(
        k,
        setTimeout(() => ordering.delete(k), INITIAL_ORDER_WAIT_MS),
      )
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(PREFERENCE_READ_MS)])
    try {
      const result = await port.readPreferences(scope, signal)
      signal.throwIfAborted()
      if (!active || busy.value[k] || result.target !== scope.target || result.epoch !== scope.epoch) return
      // Unverified Codex account: no persisted IDs, keep only in-memory choices.
      const previous = records[k]
      if (previous && previous.scope !== result.scope) resetOrder()
      records[k] = result.temporary && previous?.temporary ? { ...result, data: previous.data } : result
      // Native account verification can recover without a preferences revision.
      // Retry on a later catalog refresh, never by saving the temporary choices.
      const retryAt = result.temporary ? performance.now() + ACCOUNT_RETRY_MS : undefined
      revisions.set(k, { revision, retryAt })
      notices.value[k] = result.writable || result.temporary ? '' : '当前设备仅同步查看。'
    } catch (e) {
      if (!active || ctl.signal.aborted) return
      if (signal.aborted || !loaded(scope) || temporary(scope))
        revisions.set(k, { revision, retryAt: performance.now() + ACCOUNT_RETRY_MS })
      // Retry only a catalog GET. Never replay a write or delay an explicit
      // edit waiting for another attempt. A newer read or edit cancels it.
      if (signal.aborted && !force) {
        retries.set(
          k,
          setTimeout(() => void pull(scope, undefined, true), 2000),
        )
        return
      }
      if (signal.aborted) notices.value[k] = '会话偏好读取超时'
      else notices.value[k] = e instanceof Error ? e.message : '偏好暂不可用'
    } finally {
      if (reads.get(k) === ctl) {
        reads.delete(k)
        reveal(k)
        if (latest.get(k) !== revision) void pull(scope)
      }
    }
  }
  // A single preference edit and a multi-device reorder share the same CAS
  // locks. Never accept just part of a response or replay a disputed move.
  async function commit(views: View[], send: () => Promise<View[]>) {
    const edit = save(views, send)
    for (const view of views) edits.set(key(view), edit)
    try {
      return await edit
    } finally {
      for (const view of views) {
        const k = key(view)
        if (edits.get(k) === edit) edits.delete(k)
      }
    }
  }
  async function save(views: View[], send: () => Promise<View[]>) {
    const keys = views.map(key)
    const write = Symbol()
    for (const k of keys) {
      cancelRetry(k)
      reads.get(k)?.abort()
      reads.delete(k)
      busy.value[k] = write
    }
    const current = () => views.every((v, i) => records[keys[i]] === v)
    let failure = ''
    try {
      const results = await send()
      if (!active) return false
      if (
        !current() ||
        results.length !== views.length ||
        results.some(
          (v, i) => key(v) !== keys[i] || v.scope !== views[i].scope || v.revision !== views[i].revision + 1,
        )
      )
        throw new Error('偏好作用域已变化，请重新核对。')
      results.forEach((view, i) => {
        records[keys[i]] = view
        notices.value[keys[i]] = ''
      })
      return true
    } catch (e) {
      if (active)
        failure =
          e instanceof ApiError && e.status === 409
            ? '其他设备已更新偏好，已刷新，请重新应用本次修改。'
            : e instanceof Error
              ? e.message
              : '偏好未保存'
      return false
    } finally {
      const remaining = views.filter((_, i) => busy.value[keys[i]] === write)
      for (const view of remaining) delete busy.value[key(view)]
      const refresh = remaining.map((view) => pull(view, undefined, !!failure))
      if (failure) {
        await Promise.all(refresh)
        const first = remaining[0]
        if (active && first && records[key(first)]?.scope === first.scope) notices.value[key(first)] = failure
      }
    }
  }

  async function change(scope: Scope, apply: (next: Organization) => void) {
    const k = key(scope)
    if (!active || busy.value[k]) return false
    if (!records[k]) await pull(scope, 0, true)
    const current = records[k]
    if (!active || busy.value[k] || !current) return false
    const previous = current.data
    const next = {
      pins: [...previous.pins],
      manualOrder: [...previous.manualOrder],
      seen: { ...previous.seen },
    }
    apply(next)
    if (JSON.stringify(next) === JSON.stringify(previous)) return true
    if (current.temporary) {
      records[k] = { ...current, data: next }
      return true
    }
    if (!current.writable || !current.scope) return false
    return commit([current], async () => [await port.writePreferences(current, next)])
  }

  // A row can be opened and left before a move commits. Only mark the
  // message that was actually visible, against the resulting revision.
  async function markSeen(row: SessionRef, version: string, currentVersion: () => string | null | undefined) {
    const account = accountScope(row)
    let edit
    while ((edit = edits.get(key(row)))) {
      if (!(await edit)) return false
    }
    if (!active || !editable(row) || accountScope(row) !== account || currentVersion() !== version)
      return false
    return change(row, (next) => {
      next.seen[row.threadId] = version
    })
  }

  async function reorder(rows: SessionRef[]) {
    if (!active || rows.length < 2) return false
    const order: SessionOrder = new Map()
    const visible = new Set<string>()
    const pinned = data(rows[0]).pins.includes(rows[0].threadId)
    for (const [index, row] of rows.entries()) {
      const view = records[key(row)]
      if (!editable(row) || busy.value[key(row)] || view.data.pins.includes(row.threadId) !== pinned)
        return false
      if (!order.has(view)) order.set(view, Object.create(null))
      order.get(view)![row.threadId] = index
      visible.add(sessionRefKey(row))
    }
    const views = [...order.keys()]
    const previous = preview.get(pinned)
    // A filtered move only permutes visible slots. In a mixed list, keep
    // hidden temporary rows in memory, never in the server request.
    const positions = new Map<string, number>()
    const moved = visible.values()
    for (const id of previous ? new Set([...previous.keys(), ...visible]) : visible) {
      positions.set(visible.has(id) ? moved.next().value! : id, positions.size)
    }
    preview.set(pinned, positions)
    // Unverified accounts must never be sent for persistence, including
    // when one gesture also moves rows belonging to verified accounts.
    if (views.some((v) => v.temporary)) return 'temporary'
    const saved = await commit(views, async () => {
      const result = await port.writeSessionOrder(pinned, order)
      const byTarget = new Map(result.map((v) => [key(v), v.manualRanks]))
      let last = -1
      for (const row of rows) {
        const n = byTarget.get(key(row))?.[row.threadId]
        if (n === undefined || !Number.isSafeInteger(n) || n <= last)
          throw new Error('会话排序结果不完整，请刷新。')
        last = n
      }
      return result
    })
    if (preview.get(pinned) === positions) {
      if (!saved && previous) preview.set(pinned, previous)
      else if (!previous || positions.size === visible.size) preview.delete(pinned)
    }
    return saved
  }
  function prune(scopes: Scope[]) {
    const valid = new Set(scopes.map(key))
    // Every preference operation starts with pull, including reads still in flight.
    for (const k of latest.keys()) {
      if (valid.has(k)) continue
      resetOrder()
      cancelRetry(k)
      reads.get(k)?.abort()
      reads.delete(k)
      reveal(k)
      revisions.delete(k)
      latest.delete(k)
      edits.delete(k)
      delete records[k]
      delete notices.value[k]
      delete busy.value[k]
    }
  }
  onBeforeUnmount(() => {
    active = false
    prune([])
  })
  return {
    data,
    loaded,
    initialRead,
    accountScope,
    editable,
    temporary,
    notices,
    busy,
    pull,
    change,
    markSeen,
    pendingEdit: (scope: Scope) => edits.get(key(scope)),
    orderGeneration,
    manualRank,
    reorder,
    prune,
    key,
  }
}
