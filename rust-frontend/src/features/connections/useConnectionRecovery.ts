import { computed, ref, watch } from 'vue'
import type { ConnectionPort, ManagedTarget } from '../../ports/connections'
import { connectionChanged, type useConnectionStatus } from './useConnectionStatus'

export function useConnectionRecovery(
  props: { target: ManagedTarget; port: ConnectionPort },
  { status, operate, publishStatus }: ReturnType<typeof useConnectionStatus>,
  openDetails: (trigger: EventTarget | null) => void,
) {
  const { port } = props
  const disconnectEpoch = ref<string | null>(null)
  const connectionState = computed(() => props.target.connectionState ?? status.value?.state ?? 'offline')
  const canDisconnect = computed(
    () => connectionState.value === 'online' || connectionState.value === 'connecting',
  )
  // An offline interval invalidates a confirmation even if the same
  // configuration comes online again before the status request completes.
  let disconnectGeneration = 0
  watch(
    canDisconnect,
    () => {
      disconnectGeneration++
      disconnectEpoch.value = null
    },
    { flush: 'sync' },
  )
  const canReconnect = computed(
    () =>
      !canDisconnect.value ||
      (connectionState.value === 'connecting' && status.value?.progress === 'waiting'),
  )
  const canExtend = computed(() => status.value?.state === 'online' && !!status.value.connectionEpoch)

  async function reconnect(event: MouseEvent) {
    if (!canReconnect.value) return
    const { id, configRevision } = props.target
    const trigger = event.currentTarget
    const failure = await operate(port.reconnect, publishStatus)
    if (failure?.needsCredentials && props.target.id === id && props.target.configRevision === configRevision)
      openDetails(trigger)
  }

  function recoveryPolicy(event: Event) {
    const field = event.target as HTMLSelectElement
    const snapshot = status.value
    if (!snapshot?.recoveryPolicy) return
    const policy = field.value
    // Keep the last verified value visible until the versioned write succeeds.
    field.value = snapshot.recoveryPolicy
    const revision = snapshot.recoveryRevision
    if (revision === undefined || policy === snapshot.recoveryPolicy) return
    if (policy !== 'legacy' && policy !== 'disabled' && !(policy === 'enabled' && canExtend.value)) return
    return operate(
      (id, signal) => port.recovery(id, policy, revision, snapshot.connectionEpoch ?? null, signal),
      publishStatus,
    )
  }

  function askDisconnect() {
    if (!canDisconnect.value) return
    const generation = disconnectGeneration
    return operate(port.status, (current) => {
      if (generation !== disconnectGeneration) throw new Error(connectionChanged)
      publishStatus(current)
      if (!current.connectionEpoch || !['online', 'connecting'].includes(current.state))
        throw new Error(connectionChanged)
      disconnectEpoch.value = current.connectionEpoch
    })
  }
  function disconnect() {
    const epoch = disconnectEpoch.value
    if (!epoch || !canDisconnect.value) return
    const generation = disconnectGeneration
    disconnectEpoch.value = null
    return operate(
      (id, signal) => port.disconnect(id, epoch, signal),
      (reply) => {
        // The directory may report this very disconnect before its HTTP reply.
        const wentOffline = connectionState.value === 'offline' && disconnectGeneration === generation + 1
        if (
          (generation !== disconnectGeneration && !wentOffline) ||
          reply.state !== 'offline' ||
          reply.manuallyDisconnected === false ||
          (reply.connectionEpoch && reply.connectionEpoch !== epoch)
        )
          throw new Error(connectionChanged)
        publishStatus(reply)
      },
    )
  }

  return {
    connectionState,
    canDisconnect,
    canReconnect,
    canExtend,
    reconnect,
    recoveryPolicy,
    askDisconnect,
    disconnectEpoch,
    disconnect,
  }
}
