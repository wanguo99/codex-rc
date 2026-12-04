import { onBeforeUnmount, ref } from 'vue'
import { ApiError, request } from './api'
import { normalizeTagPreferences, type TagData } from './sessionTags'
import type { components } from './generated-central-api'
type View = components['schemas']['PreferenceView']
type Data = components['schemas']['TargetPreferences']
type Scope = { target: string; epoch: string }
type Organization = Required<Omit<Data, 'tags' | 'tagAssignments'>> & TagData
const empty: Organization = { pins: [], hidden: [], manualOrder: [], seen: {}, tags: [], tagAssignments: {} }
const key = (scope: Scope) => JSON.stringify([scope.target, scope.epoch])

/** Per-mounted-user, per-target/epoch CAS. No browser storage of server session IDs. */
export function useCentralPreferences() {
  const records = ref<Record<string, View>>({})
  const notices = ref<Record<string, string>>({})
  const busy = ref<Record<string, boolean>>({})
  const reads = new Map<string, AbortController>()
  const revisions = new Map<string, number>()
  const normalized = new WeakMap<object, Organization>()
  let active = true
  const path = (scope: Scope) => '/api/v2/targets/' + encodeURIComponent(scope.target) + '/preferences'
  function data(scope: Scope): Organization {
    const value = records.value[key(scope)]?.data
    if (!value) return empty
    let result = normalized.get(value)
    if (!result) {
      result = {
        pins: value.pins ?? [],
        ...normalizeTagPreferences(value),
        manualOrder: value.manualOrder ?? [],
        seen: value.seen ?? {},
      }
      normalized.set(value, result)
    }
    return result
  }
  const loaded = (scope: Scope) => !!records.value[key(scope)]
  async function pull(scope: Scope, revision = 0, force = false) {
    const k = key(scope)
    if (!active || busy.value[k] || reads.has(k) || (!force && revisions.get(k) === revision)) return
    const ctl = new AbortController()
    reads.set(k, ctl)
    try {
      const result = await request<View>(path(scope), undefined, 'GET', ctl.signal)
      if (
        !active ||
        ctl.signal.aborted ||
        busy.value[k] ||
        result.targetId !== scope.target ||
        result.epoch !== scope.epoch
      )
        return
      // Unverified Codex account: no persisted IDs, keep only in-memory choices.
      const previous = records.value[k]
      records.value[k] =
        !result.writable && previous && !previous.writable ? { ...result, data: previous.data } : result
      revisions.set(k, revision)
      notices.value[k] = result.writable ? '' : '账户不可核验，偏好仅本次连接有效。'
    } catch (e) {
      if (!active || ctl.signal.aborted) return
      notices.value[k] = e instanceof Error ? e.message : '偏好暂不可用'
    } finally {
      if (reads.get(k) === ctl) reads.delete(k)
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
      ...normalizeTagPreferences(previous),
      manualOrder: [...previous.manualOrder],
      seen: { ...previous.seen },
    }
    apply(next)
    if (JSON.stringify(next) === JSON.stringify(data(scope))) return true
    if (!current.writable || !current.scope) {
      records.value[k] = { ...current, data: next }
      return true
    }
    busy.value[k] = true
    try {
      const result = await request<View>(
        path(scope),
        { connectionEpoch: scope.epoch, scope: current.scope, revision: current.revision, data: next },
        'PATCH',
      )
      if (
        !active ||
        records.value[k] !== current ||
        result.targetId !== scope.target ||
        result.epoch !== scope.epoch ||
        result.scope !== current.scope
      )
        return false
      records.value[k] = result
      notices.value[k] = ''
      return true
    } catch (e) {
      if (!active || !records.value[k]) return false
      notices.value[k] =
        e instanceof ApiError && e.status === 409
          ? '其他设备已更新偏好，请重新操作。'
          : e instanceof Error
            ? e.message
            : '偏好未保存'
      return false
    } finally {
      delete busy.value[k]
      // Fresh read after a CAS conflict; never repeat the user's change automatically.
      if (active && notices.value[k]?.includes('其他设备')) {
        await pull(scope, 0, true)
        if (records.value[k]) notices.value[k] = '其他设备已更新偏好，已刷新，请重新应用本次修改。'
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
      revisions.delete(k)
      delete records.value[k]
      delete notices.value[k]
      delete busy.value[k]
    }
  }
  onBeforeUnmount(() => {
    active = false
    prune([])
  })
  return { data, loaded, notices, busy, pull, change, prune, key }
}
