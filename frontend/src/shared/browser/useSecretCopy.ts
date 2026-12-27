import { onBeforeUnmount, ref, watch } from 'vue'
import { copyText } from '../../clipboard'

// Only a secret still displayed by this view is eligible for a fallback copy.
// A write already submitted to the browser cannot be revoked.
export function useSecretCopy(available: () => boolean = () => true) {
  const secret = ref('')
  const copied = ref(false)
  let revision = 0
  watch(
    secret,
    () => {
      ++revision
      copied.value = false
    },
    { flush: 'sync' },
  )
  onBeforeUnmount(() => {
    secret.value = ''
  })

  async function copySecret() {
    if (!secret.value || !available()) return
    const attempt = ++revision
    const current = () => attempt === revision && !!secret.value && available()
    const ok = await copyText(secret.value, current)
    if (current()) copied.value = ok
  }

  return { secret, copied, copySecret }
}
