import { onBeforeUnmount, onMounted, ref } from 'vue'
import { logoutDevice, logoutKey, logoutRecord } from './browserStorage'

type Phase = 'sending' | 'unknown' | 'active' | 'replaced'

export function useLogout(lock: () => void, finish: (replaced: boolean) => void) {
  const pending = ref<string | null>(null)
  try {
    pending.value = logoutDevice(JSON.parse(sessionStorage.getItem(logoutKey) ?? 'null'))
  } catch {
    /* Private browsing can disable storage. */
  }
  const busy = ref(false)
  const phase = ref<Phase>('unknown')
  const lifetime = new AbortController()

  function complete(replaced = false) {
    if (lifetime.signal.aborted || !pending.value) return
    pending.value = null
    try {
      sessionStorage.removeItem(logoutKey)
    } catch {
      /* The in-memory lock still applies. */
    }
    finish(replaced)
  }

  async function exchange(device: string, write: boolean) {
    const endpoint = '/api/v2/auth/' + (write ? 'logout' : 'session')
    const response = await fetch(endpoint, {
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
    const device = pending.value
    if (!device || busy.value || lifetime.signal.aborted) return
    busy.value = true
    try {
      if (write) {
        phase.value = 'sending'
        try {
          await exchange(device, true)
          complete()
          return
        } catch {
          /* A lost response can follow a committed logout. Only retry the read. */
        }
      }
      const result = await exchange(device, false)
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
    pending.value = device
    try {
      sessionStorage.setItem(logoutKey, logoutRecord(device))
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
