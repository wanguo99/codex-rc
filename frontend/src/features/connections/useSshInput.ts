import { onBeforeUnmount, ref, watch, type Ref } from 'vue'
import type { SshInput } from '../../ports/enrollment'
import { readSshKeyFile } from './sshKeyFile'

export function useSshInput(acceptsKey: () => boolean, error: Ref<string>) {
  const password = ref('')
  const privateKey = ref('')
  const passphrase = ref('')
  const rememberPassword = ref(false)
  let revision = 0
  let readError = ''
  function invalidateRead() {
    revision++
    if (readError && error.value === readError) error.value = ''
    readError = ''
  }
  // Manual edits also supersede an in-flight file read.
  watch(privateKey, invalidateRead, { flush: 'sync' })
  function clearSecrets() {
    invalidateRead()
    password.value = privateKey.value = passphrase.value = ''
  }
  async function readKey(event: Event) {
    const input = event.target as HTMLInputElement
    const version = ++revision
    const current = () => revision === version && acceptsKey() && input.isConnected
    try {
      const content = await readSshKeyFile(input)
      if (content !== undefined && current()) {
        invalidateRead()
        privateKey.value = content
      }
    } catch (cause) {
      if (current()) error.value = readError = (cause as Error).message
    }
  }
  function take(method: SshInput['method'], canRemember: boolean): SshInput {
    const input =
      method === 'password'
        ? { method, password: password.value, remember: canRemember && rememberPassword.value }
        : { method, privateKey: privateKey.value, passphrase: passphrase.value || null }
    clearSecrets()
    return input
  }
  onBeforeUnmount(clearSecrets)
  return { password, privateKey, passphrase, rememberPassword, clearSecrets, readKey, take }
}
