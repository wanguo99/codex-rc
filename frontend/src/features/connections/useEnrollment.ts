import { computed, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import type {
  Approval,
  EnrollmentPort,
  Pending,
  Registration,
  SshInput,
  SshPlatform,
} from '../../ports/enrollment'
import { useHostConfirmation } from './useHostConfirmation'
import { useSshInput } from './useSshInput'

function blank(): Registration {
  return { label: '', address: '', linuxUser: '', port: 22, socketPath: '' }
}
function defaultSocket(user: string) {
  return /^[a-zA-Z_][a-zA-Z0-9_.-]{0,63}$/.test(user)
    ? `/home/${user}/.codex/app-server-control/app-server-control.sock`
    : ''
}
function defaultLabel(user: string, address: string) {
  return user && address ? `${user}@${address}` : ''
}

export function useEnrollment(
  props: { enroll?: boolean; locked: boolean; port: EnrollmentPort },
  open: Ref<boolean>,
  changed: () => void,
  fail: (error: unknown) => void,
) {
  const { port } = props
  const ready = ref('')
  const createFirst = ref(false)
  const busy = ref(false)
  const selfService = ref(false)
  const windowsAvailable = ref(false)
  const firstUseAvailable = ref(false)
  const platform = ref<SshPlatform>('linux')
  const directForm = computed(() => selfService.value || platform.value === 'windows')
  const policyReady = ref(false)
  const canRememberPassword = ref(false)
  const requestsUnavailable = ref(false)
  const method = ref<'password' | 'private_key'>('password')
  const notice = ref('')
  const formError = ref('')
  const secret = useSshInput(() => open.value && !busy.value && method.value === 'private_key', formError)
  const { clearSecrets, rememberPassword } = secret
  const { hostConfirmation, choice, confirmHost, inspect } = useHostConfirmation(port)
  const approvals = ref<Approval[]>([])
  const pending = ref<Pending[]>([])
  const form = ref(blank())
  let attempt: AbortController | undefined
  let read: AbortController | undefined
  let active = true
  let dispatched = false

  function stopAttempt() {
    attempt?.abort()
    attempt = undefined
    dispatched = false
    busy.value = false
    confirmHost(false)
    clearSecrets()
    formError.value = ''
    rememberPassword.value = false
  }
  function closeForm() {
    if (props.locked || hostConfirmation.value || (busy.value && !directForm.value)) return
    // Aborting the local wait cannot establish whether the host was enrolled.
    if (dispatched) notice.value = '已停止等待。验证请求可能已送达，请刷新连接列表核对结果。'
    stopAttempt()
    open.value = false
  }
  function openForm() {
    stopAttempt()
    form.value = blank()
    platform.value = 'linux'
    method.value = 'password'
    ready.value = notice.value = ''
    open.value = true
  }
  function usePending({ address, label, port, linuxUser, socketPath }: Pending) {
    stopAttempt()
    platform.value = 'linux'
    form.value = { address, label, port, linuxUser, socketPath }
    open.value = true
  }
  watch(
    () => [form.value.linuxUser, form.value.address] as const,
    ([user, address], [previous, host]) => {
      if (!form.value.socketPath || form.value.socketPath === defaultSocket(previous))
        form.value.socketPath = defaultSocket(user)
      if (!form.value.label || form.value.label === defaultLabel(previous, host))
        form.value.label = defaultLabel(user, address)
    },
  )
  watch(() => [form.value.address, form.value.linuxUser, form.value.port, platform.value], stopAttempt, {
    flush: 'sync',
  })

  async function refresh() {
    read?.abort()
    const { signal } = (read = new AbortController())
    try {
      const result = await port.directory(signal)
      if (signal.aborted) return
      approvals.value = result.approvals
      pending.value = result.pending
      requestsUnavailable.value = result.requestsUnavailable
      selfService.value = result.selfService
      windowsAvailable.value = result.windowsAvailable
      firstUseAvailable.value = result.firstUseAvailable
      if (!windowsAvailable.value) platform.value = 'linux'
      canRememberPassword.value = result.canRememberPassword
      if (!policyReady.value && props.enroll) open.value = true
      policyReady.value = true
    } catch (cause) {
      if (!signal.aborted) fail(cause)
    }
  }

  async function action(work: (signal: AbortSignal) => Promise<boolean | void>) {
    if (!active || busy.value || props.locked) return
    const { signal } = (attempt = new AbortController())
    busy.value = true
    formError.value = ''
    try {
      if ((await work(signal)) === false || signal.aborted) return
      await refresh()
      if (!signal.aborted) changed()
    } catch (cause) {
      if (signal.aborted) return
      const failure = port.failure(cause)
      if (failure.expired) fail(cause)
      else formError.value = failure.message
    } finally {
      if (!signal.aborted) busy.value = dispatched = false
    }
  }

  async function direct(signal: AbortSignal) {
    const { label, address, port: sshPort, linuxUser } = form.value
    const endpoint = { address, port: sshPort, linuxUser }
    const selection =
      (firstUseAvailable.value || windowsAvailable.value) && selfService.value
        ? await inspect(endpoint, signal)
        : { platform: platform.value }
    if (!selection || signal.aborted) return false
    const credential: SshInput =
      method.value === 'password'
        ? {
            method: 'password',
            password: secret.password.value,
            remember: canRememberPassword.value && rememberPassword.value,
          }
        : {
            method: 'private_key',
            privateKey: secret.privateKey.value,
            passphrase: secret.passphrase.value || null,
          }
    clearSecrets()
    dispatched = true
    const result = await port.enroll({ label, ...endpoint, ...selection, credential }, signal)
    if (signal.aborted) return false
    if (result.ready) {
      createFirst.value = result.createFirst
      ready.value = result.ready
    } else notice.value = '已添加连接，请在连接管理中查看状态。'
    return true
  }

  function submit() {
    void action(async (signal) => {
      notice.value = ready.value = ''
      if (directForm.value) {
        if (!(await direct(signal))) return false
      } else {
        const approval = await port.register({ ...form.value }, signal)
        if (signal.aborted) return false
        if (approval) await port.claim(approval, signal)
        else notice.value = '登记申请已提交，等待部署者核准。'
      }
      if (!signal.aborted) open.value = false
    })
  }
  onMounted(refresh)
  onBeforeUnmount(() => {
    active = false
    read?.abort()
    stopAttempt()
  })

  return {
    ...secret,
    ready,
    createFirst,
    busy,
    notice,
    formError,
    requestsUnavailable,
    selfService,
    windowsAvailable,
    firstUseAvailable,
    platform,
    policyReady,
    directForm,
    canRememberPassword,
    method,
    hostConfirmation,
    choice,
    confirmHost,
    approvals,
    pending,
    form,
    defaultLabel,
    defaultSocket,
    refresh,
    closeForm,
    openForm,
    usePending,
    submit,
    claim: (id: string) => action((signal) => port.claim(id, signal)),
    cancel: (id: string) => action((signal) => port.cancel(id, signal)),
  }
}
