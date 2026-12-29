import { onBeforeUnmount, ref } from 'vue'
import type { AccountPort } from '../../ports/account'

// One owner per mounted form. A late reply cannot complete a replacement form.
// A stopped write may already have reached the server. Never retry it here.
export function useAccountForm(port: AccountPort, clear: () => void, expired?: () => void) {
  const busy = ref(false)
  const error = ref('')
  const owner = new AbortController()
  onBeforeUnmount(() => {
    owner.abort()
    clear()
  })

  async function run<T>(
    dispatch: (signal: AbortSignal) => Promise<T>,
    commit: (result: T) => void,
    timeout?: number,
    kind: 'read' | 'write' | 'password' = 'write',
  ) {
    if (busy.value) return
    busy.value = true
    let keep = false
    error.value = ''
    const signal = timeout ? AbortSignal.any([owner.signal, AbortSignal.timeout(timeout)]) : owner.signal
    try {
      const result = await dispatch(signal)
      signal.throwIfAborted()
      commit(result)
    } catch (cause) {
      if (owner.signal.aborted) return
      const failure = port.failure(cause)
      // Only an explicit rejection of an in-place password change permits correction.
      // Expiry, unmount and unverified replies must still clear all three fields.
      keep = kind === 'password' && failure.rejected
      error.value = signal.aborted && kind !== 'read' ? '等待超时，请核对操作结果。' : failure.message
      if (failure.expired) expired?.()
    } finally {
      if (!keep) clear()
      busy.value = false
    }
  }

  return { busy, error, run }
}
