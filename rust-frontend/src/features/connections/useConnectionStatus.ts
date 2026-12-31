import { onBeforeUnmount, ref, shallowRef, watch, type Ref } from 'vue'
import type { ManagedTarget, ConnectionPort, ConnectionStatus } from '../../ports/connections'
import { useCredentialEditor } from './useCredentialEditor'

export const connectionChanged = '连接已变化，请刷新后重新确认。'

type ConnectionContext = { target: ManagedTarget; port: ConnectionPort; open: boolean; locked: boolean }

export function useConnectionStatus(
  props: ConnectionContext,
  changed: (value: ConnectionStatus) => void,
  fail: (error: unknown) => void,
) {
  const { port } = props
  const status = shallowRef<ConnectionStatus | null>(null)
  const busy = ref(false)
  const error = ref('')
  const readError = ref('')
  const credentialError = ref('')
  const editor = useCredentialEditor(port, operate, connected, () => props.open && !busy.value, error)
  let lifetime: AbortController | undefined
  let timer: ReturnType<typeof setTimeout> | undefined
  let credentialRead: AbortController | undefined
  let credentialReadAt = -Infinity

  function failure(cause: unknown, notice: Ref<string>) {
    const info = port.failure(cause)
    if (info.expired || info.missing) fail(cause)
    notice.value = info.message
    return info
  }
  function cancel() {
    clearTimeout(timer)
    lifetime?.abort()
    credentialRead = undefined
  }
  function begin() {
    cancel()
    lifetime = new AbortController()
    return lifetime.signal
  }
  function reset(keepStatus = false) {
    cancel()
    editor.clear()
    error.value = readError.value = credentialError.value = ''
    busy.value = false
    credentialReadAt = -Infinity
    if (!keepStatus) status.value = null
    else if (status.value?.state === 'connecting') schedule(begin())
  }

  // Only state and verification time affect the directory. Operation changes
  // require a new credential snapshot once the connection has settled.
  function publishStatus(value: ConnectionStatus) {
    const previous = status.value
    status.value = value
    readError.value = ''
    if (
      value.state !== (previous?.state ?? props.target.connectionState) ||
      value.lastVerifiedAt !== (previous?.lastVerifiedAt ?? props.target.lastVerifiedAt)
    )
      changed(value)
    return (
      !!previous &&
      value.state !== 'connecting' &&
      (value.state !== previous.state || value.operationId !== previous.operationId)
    )
  }
  function schedule(signal: AbortSignal) {
    if (signal.aborted || (!props.open && status.value?.state !== 'connecting')) return
    timer = setTimeout(() => void refreshStatus(signal), status.value?.state === 'connecting' ? 750 : 10000)
  }
  async function refreshStatus(signal: AbortSignal) {
    const deadline = AbortSignal.any([signal, AbortSignal.timeout(12000)])
    try {
      const value = await port.status(props.target.id, deadline)
      if (signal.aborted) return
      const changed = publishStatus(value)
      if (changed || Date.now() - credentialReadAt >= 30000) void refreshKeys(signal, changed)
    } catch (cause) {
      if (!signal.aborted) failure(cause, readError)
    } finally {
      schedule(signal)
    }
  }
  async function refreshKeys(signal: AbortSignal, force = false) {
    if (signal.aborted || !props.open || (credentialRead && !force)) return
    credentialRead?.abort()
    const controller = (credentialRead = new AbortController())
    credentialReadAt = Date.now()
    const current = () => !controller.signal.aborted && !signal.aborted
    try {
      const deadline = AbortSignal.any([signal, controller.signal, AbortSignal.timeout(12000)])
      const value = await port.credentials(props.target.id, deadline)
      if (!current()) return
      editor.accept(value)
      credentialError.value = ''
    } catch (cause) {
      if (current()) failure(cause, credentialError)
    } finally {
      if (credentialRead === controller) credentialRead = undefined
    }
  }

  function connected(value: ConnectionStatus) {
    publishStatus(value)
    if (lifetime && value.state !== 'connecting') void refreshKeys(lifetime.signal)
  }
  async function operate<T>(
    work: (id: string, signal: AbortSignal) => Promise<T>,
    apply: (result: T) => void,
    refreshCredentials = false,
  ) {
    if (busy.value || props.locked) return
    const signal = begin()
    error.value = ''
    busy.value = true
    try {
      const value = await work(props.target.id, signal)
      if (!signal.aborted) apply(value)
    } catch (cause) {
      if (!signal.aborted) return failure(cause, error)
    } finally {
      if (!signal.aborted) {
        busy.value = false
        schedule(signal)
        if (refreshCredentials || !editor.credentialsLoaded.value) void refreshKeys(signal)
      }
    }
  }
  onBeforeUnmount(() => reset())
  // A card can keep its target ID while the server replaces its configuration.
  // Retire the old reads and actions before any late result reaches the new card.
  const scope = [() => props.target.id, () => props.target.configRevision] as const
  watch(
    scope,
    ([id], [previous]) => {
      const interrupted = id === previous && busy.value
      reset()
      if (interrupted) error.value = connectionChanged
    },
    { flush: 'sync' },
  )
  watch(
    [() => props.open, ...scope] as const,
    ([open], [wasOpen]) => {
      if (!open) {
        if (wasOpen) reset(true)
        // H079 alone explains why a previously verified target stayed offline.
        else if (props.target.lastVerifiedAt && (props.target.connectionState ?? 'offline') === 'offline')
          void refreshStatus(begin())
        return
      }
      const signal = begin()
      void refreshKeys(signal)
      void refreshStatus(signal)
    },
    { immediate: true },
  )
  return { status, editor, busy, readError, credentialError, error, publishStatus, operate }
}
