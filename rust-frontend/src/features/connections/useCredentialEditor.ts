import { ref, shallowRef, type Ref } from 'vue'
import type {
  ConnectionPort,
  ConnectionStatus,
  Credential,
  CredentialPort,
  CredentialState,
} from '../../ports/connections'
import { useSshInput } from './useSshInput'

type Failure = ReturnType<ConnectionPort['failure']>
type ConnectionAction = <T>(
  work: (id: string, signal: AbortSignal) => Promise<T>,
  apply: (value: T) => void,
  refreshCredentials?: boolean,
) => Promise<Failure | undefined>

export function useCredentialEditor(
  port: CredentialPort,
  operate: ConnectionAction,
  connected: (value: ConnectionStatus) => void,
  editable: () => boolean,
  error: Ref<string>,
) {
  const credentialsLoaded = ref(false)
  let methodChosen = false
  const method = ref<Exclude<Credential['method'], 'candidate'>>('password')
  const key = shallowRef<CredentialState['active']>(null)
  const candidate = shallowRef<CredentialState['candidate']>(null)
  const savedPassword = shallowRef<CredentialState['savedPassword']>(null)
  const canRememberPassword = ref(false)
  const publicInput = ref<string | null>(null)
  const secret = useSshInput(() => editable() && method.value === 'private_key', error)
  const { clearSecrets, password, privateKey, rememberPassword } = secret

  function chooseMethod() {
    methodChosen = true
    clearSecrets()
  }
  function clear() {
    clearSecrets()
    rememberPassword.value = canRememberPassword.value = credentialsLoaded.value = methodChosen = false
    method.value = 'password'
    key.value = candidate.value = savedPassword.value = publicInput.value = null
  }
  function accept(state: CredentialState) {
    key.value = state.active
    candidate.value = state.candidate
    savedPassword.value = state.savedPassword
    canRememberPassword.value = state.canRememberPassword
    const saved = state.savedPassword && state.canRememberPassword
    if (!credentialsLoaded.value && !methodChosen && !password.value) {
      if (saved) method.value = 'saved_password'
      else if (state.active?.hasPrivateKey) method.value = 'dedicated'
    }
    if (method.value === 'saved_password' && !saved) method.value = 'password'
    credentialsLoaded.value = true
  }

  function authenticate(input: Credential) {
    return operate((id, signal) => port.connect(id, input, signal), connected)
  }
  function connect() {
    switch (method.value) {
      case 'password':
      case 'private_key':
        if (method.value === 'password' ? password.value : privateKey.value)
          return authenticate(secret.take(method.value, canRememberPassword.value))
        break
      case 'saved_password':
        if (savedPassword.value && canRememberPassword.value)
          return authenticate({ method: 'saved_password', revision: savedPassword.value.revision })
        break
      case 'dedicated':
        if (key.value?.hasPrivateKey)
          return authenticate({ method: 'dedicated', revision: key.value.revision })
    }
  }
  function forgetPassword() {
    const saved = savedPassword.value
    if (!saved || !window.confirm('删除此连接保存的加密 SSH 密码？当前连接不受影响。')) return
    return operate(
      (id, signal) => port.forget(id, saved.revision, signal),
      () => {
        savedPassword.value = null
        if (method.value === 'saved_password') method.value = 'password'
      },
      true,
    )
  }
  function generate(register = false) {
    const value = register ? publicInput.value : null
    if (key.value || (register && !value)) return
    return operate(
      (id, signal) => port.generate(id, value, signal),
      (result) => {
        key.value = result
        publicInput.value = null
      },
      true,
    )
  }
  function prepare() {
    const active = key.value
    if (!active || candidate.value) return
    return operate(
      (id, signal) => port.prepare(id, active.revision, signal),
      (result) => {
        candidate.value = result
      },
      true,
    )
  }
  function verifyCandidate() {
    const next = candidate.value
    if (next) return authenticate({ method: 'candidate', candidateId: next.id, revision: next.revision })
  }
  function discard() {
    const next = candidate.value
    if (!next) return
    return operate(
      (id, signal) => port.discard(id, next.id, signal),
      () => {
        candidate.value = null
      },
      true,
    )
  }
  return {
    secret,
    method,
    key,
    candidate,
    savedPassword,
    canRememberPassword,
    credentialsLoaded,
    publicInput,
    accept,
    clear,
    chooseMethod,
    connect,
    forgetPassword,
    generate,
    prepare,
    verifyCandidate,
    discard,
  }
}
