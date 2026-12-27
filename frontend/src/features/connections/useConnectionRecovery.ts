import { computed, ref } from 'vue'
import type { ConnectionPort, ManagedTarget } from '../../ports/connections'
import type { useConnectionStatus } from './useConnectionStatus'

const changed = '连接已变化，请刷新后重新确认。'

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
  const canReconnect = computed(
    () =>
      !canDisconnect.value ||
      (connectionState.value === 'connecting' && status.value?.progress === 'waiting'),
  )
  const canExtend = computed(() => status.value?.state === 'online' && !!status.value.connectionEpoch)

  async function reconnect(event: MouseEvent) {
    if (!canReconnect.value) return
    const target = props.target.id
    const trigger = event.currentTarget
    const failure = await operate(port.reconnect, publishStatus)
    if (failure?.needsCredentials && props.target.id === target) openDetails(trigger)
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
    return operate(port.status, (current) => {
      publishStatus(current)
      if (!current.connectionEpoch || !['online', 'connecting'].includes(current.state))
        throw new Error(changed)
      disconnectEpoch.value = current.connectionEpoch
    })
  }
  function disconnect() {
    const epoch = disconnectEpoch.value
    if (!epoch) return
    disconnectEpoch.value = null
    return operate(
      (id, signal) => port.disconnect(id, epoch, signal),
      (reply) => {
        if (
          reply.state !== 'offline' ||
          reply.manuallyDisconnected === false ||
          (reply.connectionEpoch && reply.connectionEpoch !== epoch)
        )
          throw new Error(changed)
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
