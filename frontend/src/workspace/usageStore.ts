import { reactive } from 'vue'
import { scopeKey, type EnvironmentScope } from '../domain/scope'
import type { Limits } from '../domain/usage'
import { ApiError } from '../api'

export const USAGE_REFRESH_MS = 30_000
type Entry = { limits: Limits | null; stale: boolean; attemptedAt: number; controller?: AbortController }

// A workspace-local, environment/epoch scoped cache. Polls and in-flight reads
// are independent of chat selection and never clear a valid quota during refresh.
export function useUsage(read: (scope: EnvironmentScope, signal: AbortSignal) => Promise<Limits>) {
  const entries = reactive(new Map<string, Entry>())
  const empty = { limits: null, stale: false }
  function value(scope: EnvironmentScope | null) {
    return (scope && entries.get(scopeKey(scope))) || empty
  }
  function prune(scopes: EnvironmentScope[]) {
    const keep = new Set(scopes.map(scopeKey))
    for (const [key, entry] of entries) {
      if (!keep.has(key)) {
        entry.controller?.abort()
        entries.delete(key)
      }
    }
  }
  function disconnected() {
    for (const entry of entries.values()) {
      // A cancelled navigation can close the event stream during a quota
      // read. Only interrupted reads are due on the next authorized refresh.
      if (entry.controller) {
        entry.controller.abort()
        entry.controller = undefined
        entry.attemptedAt = -Infinity
      }
      entry.stale = !!entry.limits
    }
  }
  async function pull(scope: EnvironmentScope) {
    const key = scopeKey(scope)
    if (!entries.has(key)) entries.set(key, { limits: null, stale: false, attemptedAt: -Infinity })
    const entry = entries.get(key)!
    if (entry.controller || Date.now() - entry.attemptedAt < USAGE_REFRESH_MS) return
    const controller = new AbortController()
    entry.controller = controller
    entry.attemptedAt = Date.now()
    const current = () => entries.get(key) === entry && entry.controller === controller
    try {
      const result = await read(scope, AbortSignal.any([controller.signal, AbortSignal.timeout(12000)]))
      if (!current() || controller.signal.aborted) return
      if (result.available && result.items.some((item) => item.windows.length)) {
        entry.limits = result
        entry.stale = false
      } else entry.stale = !!entry.limits
    } catch (e) {
      if (current()) {
        if (e instanceof ApiError && [401, 403].includes(e.status)) entry.limits = null
        entry.stale = !!entry.limits
      }
    } finally {
      if (current()) entry.controller = undefined
    }
  }
  return { value, pull, prune, disconnected }
}
