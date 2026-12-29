import { ref } from 'vue'
import type { Endpoint, EnrollmentPort, SshPlatform } from '../../ports/enrollment'

export function useHostConfirmation(port: EnrollmentPort) {
  const hostConfirmation = ref<{ address: string; fingerprint: string; detected: string } | null>(null)
  const choice = ref<SshPlatform | ''>('')
  let finish: ((value: SshPlatform | null) => void) | undefined

  function confirmHost(accepted: boolean) {
    const host = hostConfirmation.value
    const selected = host?.detected === 'unknown' ? choice.value : host?.detected
    hostConfirmation.value = null
    finish?.(accepted && (selected === 'linux' || selected === 'windows') ? selected : null)
    finish = undefined
  }
  async function inspect(endpoint: Endpoint, signal: AbortSignal) {
    const result = await port.inspect(endpoint, signal)
    if (signal.aborted) return
    if (!('confirmationId' in result)) return { platform: result.platform }
    choice.value = ''
    hostConfirmation.value = {
      address: endpoint.address + ':' + endpoint.port,
      fingerprint: result.fingerprint,
      detected: result.platform,
    }
    const platform = await new Promise<SshPlatform | null>((resolve) => {
      finish = resolve
    })
    if (!signal.aborted && platform)
      return { platform, confirmationId: result.confirmationId, fingerprint: result.fingerprint }
  }
  return { hostConfirmation, choice, confirmHost, inspect }
}
