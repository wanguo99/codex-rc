import { nextTick, ref } from 'vue'
import { useSecretCopy } from '../../shared/browser/useSecretCopy'
import type { AdministrationContext } from './context'

// A successful issuance alone is insufficient to display the credential.
// Recheck the exact owner, panel and authority before making it visible.
export function useSecretDelivery(
  props: AdministrationContext,
  current: (signal: AbortSignal) => boolean,
  ownerSignal: () => AbortSignal,
  report: (message: string) => void,
) {
  const { secret, copied, copySecret } = useSecretCopy(() => current(ownerSignal()))
  const secretIsLink = ref(false)
  const secretExpiry = ref<number | null>(null)
  async function showSecret(
    owner: AbortSignal,
    value: string,
    isLink = false,
    expiresAt: number | null = null,
  ) {
    const signal = AbortSignal.any([owner, AbortSignal.timeout(10000)])
    if (!current(signal)) return
    const verified = await props.verifySensitive(props.identity, signal)
    await nextTick()
    if (!current(owner)) return
    if (!verified || !current(signal)) {
      report('无法核验当前管理员，凭据未显示，请核对操作结果。')
      return
    }
    secret.value = value
    secretIsLink.value = isLink
    secretExpiry.value = expiresAt
    copied.value = false
  }
  async function shareLink() {
    const value = secret.value
    const signal = ownerSignal()
    if (!value || !current(signal)) return
    if (typeof navigator.share !== 'function') return copySecret()
    try {
      await navigator.share({ title: 'Codex RC 注册邀请', url: value })
    } catch (e) {
      if (e instanceof Error && e.name === 'AbortError') return
      if (current(signal) && value === secret.value) await copySecret()
    }
  }

  function hideSecret() {
    secret.value = ''
    secretIsLink.value = copied.value = false
    secretExpiry.value = null
  }
  return { secret, secretIsLink, secretExpiry, copied, showSecret, hideSecret, copySecret, shareLink }
}
