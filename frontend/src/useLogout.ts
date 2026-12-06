import { onBeforeUnmount, onMounted, ref } from 'vue'
import type { DeploymentMode } from './domain/scope'
import { accountSlot, tabApiPath } from './tabSessions'

type Attempt = { mode: DeploymentMode; device: string }
type Phase = 'sending' | 'unknown' | 'active' | 'replaced'

function valid(value: unknown): value is Attempt {
  if (!value || typeof value !== 'object') return false
  const { mode, device } = value as Partial<Attempt>
  return (
    (mode === 'local' || mode === 'central') &&
    typeof device === 'string' &&
    /^[a-zA-Z0-9:_-]{1,128}$/.test(device)
  )
}

export function useLogout(
  mode: DeploymentMode,
  shared: boolean,
  lock: () => void,
  finish: (replaced: boolean) => void,
) {
  const key = 'codex-rc.logout.v1.' + (shared ? 'shared' : mode) + (accountSlot ? '.' + accountSlot : '')
  let saved: Attempt | null = null
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(key) ?? 'null')
    if (valid(value) && (shared || value.mode === mode)) saved = value
  } catch {
    /* Private browsing can disable storage. */
  }
  const pending = ref<Attempt | null>(saved)
  const busy = ref(false)
  const phase = ref<Phase>('unknown')
  const lifetime = new AbortController()

  function complete(replaced = false) {
    if (lifetime.signal.aborted || !pending.value) return
    pending.value = null
    try {
      sessionStorage.removeItem(key)
    } catch {
      /* The in-memory lock still applies. */
    }
    finish(replaced)
  }

  async function exchange(attempt: Attempt, write: boolean) {
    const linked = shared && attempt.mode === 'local' && attempt.device.startsWith('central:')
    const version = attempt.mode === 'central' || (linked && !write) ? 'v2' : 'v1'
    const device = linked && !write ? attempt.device.slice('central:'.length) : attempt.device
    const endpoint = '/api/' + version + '/auth/' + (write ? 'logout' : 'session')
    const response = await fetch(tabApiPath(endpoint), {
      method: write ? 'POST' : 'GET',
      credentials: 'same-origin',
      cache: 'no-store',
      signal: AbortSignal.any([lifetime.signal, AbortSignal.timeout(8000)]),
      ...(write
        ? { headers: { 'X-RC-Device': device, 'Content-Type': 'application/json' }, body: '{}' }
        : {}),
    })
    if (!response.ok) throw new Error('unconfirmed')
    const state = await response.json()
    if (state.authenticated === false) return 'ended'
    if (!write && state.authenticated === true && typeof state.deviceId === 'string') {
      return state.deviceId === device ? 'active' : 'replaced'
    }
    throw new Error('unconfirmed')
  }

  async function verify(write = false) {
    const attempt = pending.value
    if (!attempt || busy.value || lifetime.signal.aborted) return
    busy.value = true
    try {
      if (write) {
        phase.value = 'sending'
        try {
          await exchange(attempt, true)
          complete()
          return
        } catch {
          /* A lost response can follow a committed logout. Only retry the read. */
        }
      }
      const result = await exchange(attempt, false)
      if (result === 'ended') complete()
      else phase.value = result
    } catch {
      phase.value = 'unknown'
    } finally {
      busy.value = false
    }
  }

  function begin(device: string) {
    if (pending.value) return
    const attempt = { mode, device }
    pending.value = attempt
    try {
      sessionStorage.setItem(key, JSON.stringify(attempt))
    } catch {
      /* Keep this page locked. */
    }
    lock()
    void verify(true)
  }
  const check = () => void verify()
  onMounted(() => {
    window.addEventListener('online', check)
    if (pending.value) check()
  })
  onBeforeUnmount(() => {
    window.removeEventListener('online', check)
    lifetime.abort()
  })
  return {
    pending,
    phase,
    busy,
    begin,
    check,
    retry: () => verify(true),
    acceptNewIdentity: () => complete(true),
  }
}
