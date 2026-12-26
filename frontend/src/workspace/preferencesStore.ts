import { onBeforeUnmount, ref, shallowReactive } from 'vue'
import { ApiError } from '../api'
import { scopeKey, type EnvironmentScope as Scope } from '../domain/scope'
import {
  emptyOrganization,
  type Organization,
  type PreferencePort,
  type PreferenceSnapshot as View,
} from '../domain/preferences'
const empty = emptyOrganization()
const key = scopeKey
const ACCOUNT_RETRY_MS = 30_000
const INITIAL_ORDER_WAIT_MS = 250

/** Per-mounted-user, per-target/epoch CAS. No browser storage of server session IDs. */
export function useScopedPreferences(port: PreferencePort) {
  const records = ref<Record<string, View>>({})
  const notices = ref<Record<string, string>>({})
  const busy = ref<Record<string, boolean>>({})
  const writes = new Map<string, symbol>()
  const reads = new Map<string, AbortController>()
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
  async function pull(scope: Scope, revision = 0, force = false) {
    const k = key(scope)
    if (!active || busy.value[k] || reads.has(k)) return
    const cached = revisions.get(k)
    if (!force && cached?.revision === revision) {
      if (cached.retryAt === undefined || performance.now() < cached.retryAt) return
    }
    const ctl = new AbortController()
    reads.set(k, ctl)
    // Give fast responses a chance to pin rows before first paint. A slow
    // account lookup must not block opening history or lose a late reading mark.
    if (!loaded(scope) && !notices.value[k])
      ordering.set(
        k,
        setTimeout(() => ordering.delete(k), INITIAL_ORDER_WAIT_MS),
      )
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(5000)])
    try {
      const result = await port.readPreferences(scope, signal)
      signal.throwIfAborted()
      if (!active || busy.value[k] || result.target !== scope.target || result.epoch !== scope.epoch) return
      // Unverified Codex account: no persisted IDs, keep only in-memory choices.
      const previous = records.value[k]
      records.value[k] = result.temporary && previous?.temporary ? { ...result, data: previous.data } : result
      // Native account verification can recover without a preferences revision.
      // Retry on a later catalog refresh, never by saving the temporary choices.
      const retryAt = result.temporary ? performance.now() + ACCOUNT_RETRY_MS : undefined
      revisions.set(k, { revision, retryAt })
      notices.value[k] = result.writable || result.temporary ? '' : '当前设备仅同步查看。'
    } catch (e) {
      if (!active || ctl.signal.aborted) return
      if (!loaded(scope) || temporary(scope))
        revisions.set(k, { revision, retryAt: performance.now() + ACCOUNT_RETRY_MS })
      if (signal.aborted) notices.value[k] = '会话偏好读取超时'
      else notices.value[k] = e instanceof Error ? e.message : '偏好暂不可用'
    } finally {
      if (reads.get(k) === ctl) {
        reads.delete(k)
        reveal(k)
      }
    }
  }
  async function change(scope: Scope, apply: (next: Organization) => void) {
    const k = key(scope)
    if (!active || busy.value[k]) return false
    if (!records.value[k]) await pull(scope, 0, true)
    if (!active || busy.value[k] || !records.value[k]) return false
    // A catalog refresh may already be reading the old revision. Cancel that
    // read before a CAS write so it cannot replace the record mid-flight.
    reads.get(k)?.abort()
    reads.delete(k)
    const current = records.value[k]
    const previous = data(scope)
    const next = {
      pins: [...previous.pins],
      manualOrder: [...previous.manualOrder],
      seen: { ...previous.seen },
    }
    apply(next)
    if (JSON.stringify(next) === JSON.stringify(data(scope))) return true
    if (current.temporary) {
      records.value[k] = { ...current, data: next }
      return true
    }
    if (!current.writable || !current.scope) return false
    const write = Symbol()
    writes.set(k, write)
    busy.value[k] = true
    // Keep the dropped row under the pointer while the revision is confirmed.
    const priorOrder = current.data.manualOrder
    current.data.manualOrder = next.manualOrder
    try {
      const result = await port.writePreferences(current, next)
      if (!active || writes.get(k) !== write || records.value[k] !== current) return false
      if (result.target !== scope.target || result.epoch !== scope.epoch || result.scope !== current.scope)
        throw new Error('偏好作用域已变化，请重新核对。')
      records.value[k] = result
      notices.value[k] = ''
      return true
    } catch (e) {
      if (!active || writes.get(k) !== write || records.value[k] !== current) return false
      current.data.manualOrder = priorOrder
      notices.value[k] =
        e instanceof ApiError && e.status === 409
          ? '其他设备已更新偏好，请重新操作。'
          : e instanceof Error
            ? e.message
            : '偏好未保存'
      return false
    } finally {
      if (writes.get(k) === write) {
        writes.delete(k)
        delete busy.value[k]
        // Fresh read after a CAS conflict; never repeat the user's change automatically.
        if (active && records.value[k] && notices.value[k]) {
          const conflict = notices.value[k].includes('其他设备')
          const notice = notices.value[k]
          await pull(scope, 0, true)
          if (records.value[k])
            notices.value[k] = conflict ? '其他设备已更新偏好，已刷新，请重新应用本次修改。' : notice
        }
      }
    }
  }
  function prune(scopes: Scope[]) {
    const valid = new Set(scopes.map(key))
    for (const k of new Set([
      ...Object.keys(records.value),
      ...reads.keys(),
      ...Object.keys(notices.value),
    ])) {
      if (valid.has(k)) continue
      reads.get(k)?.abort()
      reads.delete(k)
      reveal(k)
      revisions.delete(k)
      writes.delete(k)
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
    prune,
    key,
  }
}
