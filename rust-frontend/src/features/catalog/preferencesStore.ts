import {
  prepareSessionOrder,
  confirmSessionOrder,
  previewSessionOrder,
  sessionRank,
} from '../../domain/sessionOrder'
import { onBeforeUnmount, ref, shallowReactive } from 'vue'
import type { CatalogFailure } from '../../ports/catalog'
import { scopeKey, scopeTarget, type SessionRef, type EnvironmentScope as Scope } from '../../domain/scope'
import {
  emptyOrganization,
  type Organization,
  type PreferencePort,
  type PreferenceSnapshot as View,
} from '../../domain/preferences'
const empty = emptyOrganization()
const key = scopeKey
const ACCOUNT_RETRY_MS = 30_000
const INITIAL_ORDER_WAIT_MS = 250
const PREFERENCE_READ_MS = 15_000

/** Per-mounted-user, per-target/epoch CAS. No browser storage of server session IDs. */
export function useScopedPreferences(
  port: PreferencePort,
  classify: CatalogFailure,
  revisionFor?: (scope: Scope) => number | undefined,
) {
  const records = ref<Record<string, View>>({})
  const notices = ref<Record<string, string>>({})
  const busy = ref<Record<string, boolean>>({})
  const writes = new Map<string, symbol>()
  const edits = new Map<string, Promise<boolean>>()
  const reads = new Map<string, AbortController>()
  const retries = new Map<string, ReturnType<typeof setTimeout>>()
  function cancelRetry(k: string) {
    clearTimeout(retries.get(k))
    retries.delete(k)
  }
  function cancelRead(k: string) {
    cancelRetry(k)
    reads.get(k)?.abort()
    reads.delete(k)
  }
  const ordering = shallowReactive(new Map<string, ReturnType<typeof setTimeout>>())
  const revisions = new Map<string, { revision: number; retryAt?: number }>()
  let active = true
  function data(scope: Scope): Organization {
    return records.value[key(scope)]?.data ?? empty
  }
  const loaded = (scope: Scope) => !!records.value[key(scope)]
  const initialRead = (scope: Scope) => ordering.has(key(scope))
  function reveal(k: string) {
    clearTimeout(ordering.get(k))
    ordering.delete(k)
  }
  const accountScope = (scope: Scope) => records.value[key(scope)]?.scope ?? null
  const editable = (scope: Scope) =>
    !!(records.value[key(scope)]?.writable || records.value[key(scope)]?.temporary)
  const temporary = (scope: Scope) => !!records.value[key(scope)]?.temporary
  // Independent overlays so a temporary reorder in one pin tier survives
  // sorting the other. Never retain these across an account or epoch change.
  const preview = shallowReactive(new Map<boolean, Map<string, number>>())
  function manualRank(row: SessionRef) {
    const view = records.value[key(row)]
    if (!view) return
    return sessionRank(view, row, preview)
  }
  async function pull(scope: Scope, revision = 0, force = false) {
    const k = key(scope)
    if (!active || busy.value[k] || reads.has(k)) return
    // Forced reconciliation also satisfies a catalog read for the event
    // marker known at dispatch. Never consume an update arriving during the
    // GET or substitute the account's independent CAS revision.
    if (force) revision = revisionFor?.(scope) ?? revision
    const cached = revisions.get(k)
    if (!force && cached?.revision === revision) {
      if (cached.retryAt === undefined || performance.now() < cached.retryAt) return
    }
    cancelRetry(k)
    const ctl = new AbortController()
    reads.set(k, ctl)
    // Give fast responses a chance to pin rows before first paint. A slow
    // account lookup must not block opening history or lose a late reading mark.
    // Rows already revealed after an initial timeout must stay visible during the retry.
    if (!cached && !loaded(scope) && !notices.value[k])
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
      const previous = records.value[k]
      if (previous && previous.scope !== result.scope) preview.clear()
      records.value[k] = result.temporary && previous?.temporary ? { ...result, data: previous.data } : result
      // Native account verification can recover without a preferences revision.
      // Retry on a later catalog refresh, never by saving the temporary choices.
      const retryAt = result.temporary ? performance.now() + ACCOUNT_RETRY_MS : undefined
      revisions.set(k, { revision, retryAt })
      notices.value[k] = result.writable || result.temporary ? '' : '当前设备仅同步查看。'
      return true
    } catch (e) {
      if (!active || ctl.signal.aborted) return
      if (signal.aborted || !loaded(scope) || temporary(scope))
        revisions.set(k, { revision, retryAt: performance.now() + ACCOUNT_RETRY_MS })
      // Retry only a catalog GET. Never replay a write or delay an explicit
      // edit waiting for another attempt. A newer read or edit cancels it.
      if (signal.aborted && !force) {
        const { target, epoch } = scope
        retries.set(
          k,
          setTimeout(() => void pull({ target, epoch }, revision, true), 2000),
        )
        return
      }
      if (signal.aborted) notices.value[k] = '会话偏好读取超时'
      else notices.value[k] = e instanceof Error ? e.message : '偏好暂不可用'
    } finally {
      if (reads.get(k) === ctl) {
        reads.delete(k)
        reveal(k)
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
      cancelRead(k)
      writes.set(k, write)
      busy.value[k] = true
    }
    const current = () => views.every((v, i) => records.value[keys[i]] === v)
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
        records.value[keys[i]] = view
        notices.value[keys[i]] = ''
      })
      return true
    } catch (e) {
      if (active) {
        const kind = classify(e)
        if (kind === 'conflict') failure = '其他设备已更新偏好，已刷新，请重新应用本次修改。'
        else if (kind === 'unsupported') failure = '当前服务不支持保存该偏好。'
        else failure = (e instanceof Error && e.message) || '偏好未保存'
      }
      return false
    } finally {
      for (const k of keys) {
        if (writes.get(k) !== write) continue
        writes.delete(k)
        delete busy.value[k]
      }
      if (failure) {
        const remaining = views.filter((v, i) => records.value[keys[i]] === v)
        const refreshed = await Promise.all(
          remaining.map(({ target, epoch }) => pull({ target, epoch }, 0, true)),
        )
        const first = remaining[0]
        if (active && first && records.value[key(first)]?.scope === first.scope)
          notices.value[key(first)] = refreshed.every(Boolean)
            ? failure
            : '偏好保存未确认，部分设备回读失败，请刷新。'
      }
    }
  }

  async function change(scope: Scope, apply: (next: Organization) => void) {
    const k = key(scope)
    if (!active || busy.value[k]) return false
    if (!records.value[k]) await pull(scope, 0, true)
    const current = records.value[k]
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
      cancelRetry(k)
      records.value[k] = { ...current, data: next }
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
    if (!active) return false
    const prepared = prepareSessionOrder(rows, (row) =>
      busy.value[key(row)] ? undefined : records.value[key(row)],
    )
    if (!prepared) return false
    const { order, visible, pinned } = prepared
    const views = [...order.keys()]
    const temporary = views.some((v) => v.temporary)
    if (!temporary && (rows.length > 2000 || order.size > 128)) {
      notices.value[key(rows[0])] = '手动排序最多支持 128 台设备和 2000 个会话，请缩小筛选范围。'
      return false
    }
    const previous = preview.get(pinned)
    const positions = previewSessionOrder(visible, previous, rows.map(manualRank), records.value)
    preview.set(pinned, positions)
    // Unverified accounts must never be sent for persistence, including
    // when one gesture also moves rows belonging to verified accounts.
    if (temporary) {
      for (const view of views) cancelRetry(key(view))
      return 'temporary'
    }
    const saved = await commit(views, async () => {
      const result = await port.writeSessionOrder(pinned, order)
      confirmSessionOrder(rows, result)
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
    removeWhere((k) => !valid.has(k))
  }
  function removeWhere(retired: (k: string) => boolean) {
    for (const k of new Set([
      ...Object.keys(records.value),
      ...reads.keys(),
      ...retries.keys(),
      ...Object.keys(notices.value),
    ])) {
      if (!retired(k)) continue
      preview.clear()
      cancelRead(k)
      reveal(k)
      revisions.delete(k)
      writes.delete(k)
      edits.delete(k)
      delete records.value[k]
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
    manualRank,
    reorder,
    prune,
    forgetTarget: (target: string) => removeWhere((k) => scopeTarget(k) === target),
    key,
  }
}
