import { ref } from 'vue'
import { request } from './api'

export interface QuotaWindow {
  kind: string
  usedPercent: number
  durationMinutes?: number | null
  resetsAt?: number | null
}
export interface Limits {
  available: boolean
  items: { id: string; label: string; windows: QuotaWindow[]; plan?: string }[]
  updatedAt?: number
}

export const QUOTA_REFRESH_MS = 30_000
// Account-scoped memory cache survives switching chat components, never persisted.
export const quotaSnapshot = ref<Limits | null>(null)
export const quotaStale = ref(false)
export const quotaRefreshing = ref(false)
let scope: string | undefined
let generation = 0
let lastAttempt = -Infinity
let inFlight: Promise<void> | null = null
export function resetQuota() {
  generation++
  scope = undefined
  lastAttempt = -Infinity
  inFlight = null
  quotaSnapshot.value = null
  quotaStale.value = false
  quotaRefreshing.value = false
}
export async function refreshQuota(epoch: string | undefined, connected: boolean, force = false) {
  const next = epoch ?? 'initial'
  if (scope !== next) {
    resetQuota()
    scope = next
  }
  if (!connected) {
    quotaStale.value = !!quotaSnapshot.value
    return
  }
  if (inFlight) return inFlight
  if (!force && Date.now() - lastAttempt < QUOTA_REFRESH_MS) return
  lastAttempt = Date.now()
  const before = generation
  quotaRefreshing.value = true
  const promise = (async () => {
    try {
      const result = await request<Limits>('/api/v1/account/limits' + (force ? '?refresh=true' : ''))
      if (before !== generation) return
      if (result.available && result.items.some((group) => group.windows.length)) {
        quotaSnapshot.value = result
        quotaStale.value = false
      } else quotaStale.value = !!quotaSnapshot.value
    } catch {
      if (before === generation) quotaStale.value = !!quotaSnapshot.value
    } finally {
      if (before === generation) {
        quotaRefreshing.value = false
        inFlight = null
      }
    }
  })()
  inFlight = promise
  return promise
}
