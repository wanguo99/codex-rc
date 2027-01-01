import { reactive } from 'vue'
import { scopeKey, type EnvironmentScope } from '../../domain/scope'
import type { Limits } from '../../domain/usage'
import type { UsageReadPort } from '../../ports/usage'
import { ApiError } from '../../shared/requestFailure'

export const USAGE_REFRESH_MS = 30_000
type Entry = {
  target: string
  limits: Limits | null
  stale: boolean
  unsupported: boolean
  attemptedAt: number
  controller?: AbortController
}

// A workspace-local, environment/epoch scoped cache. Polls and in-flight reads
// are independent of chat selection and never clear a valid quota during refresh.
export function useUsage(read: UsageReadPort['readLimits']) {
  const entries = reactive(new Map<string, Entry>())
  const empty = { limits: null, stale: false, unsupported: false }
  function value(scope: EnvironmentScope | null) {
    return (scope && entries.get(scopeKey(scope))) || empty
  }
  function retire(remove: (key: string, target: string) => boolean) {
    for (const [key, entry] of entries) {
      if (remove(key, entry.target)) {
        entry.controller?.abort()
        entries.delete(key)
      }
    }
  }
  function prune(scopes: EnvironmentScope[]) {
    const keep = new Set(scopes.map(scopeKey))
    retire((key) => !keep.has(key))
  }
  function forget(target: string) {
    retire((_, owner) => owner === target)
  }
  function disconnected() {
    for (const entry of entries.values()) {
      entry.controller?.abort()
      entry.controller = undefined
      entry.stale = !!entry.limits
    }
  }
  async function pull(scope: EnvironmentScope) {
    const key = scopeKey(scope)
    if (!entries.has(key)) entries.set(key, { ...empty, target: scope.target, attemptedAt: -Infinity })
    const entry = entries.get(key)!
    if (entry.controller || Date.now() - entry.attemptedAt < USAGE_REFRESH_MS) return
    const controller = new AbortController()
    entry.controller = controller
    entry.attemptedAt = Date.now()
    const current = () => entries.get(key) === entry && entry.controller === controller

    // A port may settle after its timeout. Release only this request, keeping
    // the refresh gate and rejecting late completions from the old controller.
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(12000)])
    const expire = () => {
      if (current()) {
        entry.stale = !!entry.limits
        entry.controller = undefined
      }
    }
    signal.addEventListener('abort', expire)
    try {
      // Keep the pull time if cancelled in the queue. Once a slot opens,
      // the first dispatch anchors the interval, including across disconnects.
      const result = await read(scope, signal, () => {
        if (current()) entry.attemptedAt = Date.now()
      })
      if (!current()) return
      entry.unsupported = false
      if (
        result.available &&
        result.items.some((item) => item.windows.length) &&
        result.items.every((item) => item.windows.every((w) => Number.isFinite(w.usedPercent)))
      ) {
        entry.limits = result
        entry.stale = false
      } else entry.stale = !!entry.limits
    } catch (error) {
      if (current()) {
        entry.unsupported = error instanceof ApiError && (error.stub || error.status === 501)
        if (entry.unsupported || (error instanceof ApiError && [401, 403].includes(error.status)))
          entry.limits = null
        entry.stale = !!entry.limits
      }
    } finally {
      signal.removeEventListener('abort', expire)
      if (current()) entry.controller = undefined
    }
  }
  return { value, pull, prune, disconnected, forget }
}
