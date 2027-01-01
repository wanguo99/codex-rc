import { ref, type Ref } from 'vue'
import type { EnvironmentScope, EnvironmentVersions, SessionRef } from '../../domain/scope'
import type { ConnectionIssue } from '../../ports/realtime'
import type { RecoveryPort } from '../../ports/recovery'
import type { useWorkspaceRuntime } from './useWorkspaceRuntime'

type Options = {
  versions: Readonly<Ref<EnvironmentVersions | null>>
  runtime: Pick<ReturnType<typeof useWorkspaceRuntime>, 'cancel' | 'schedule' | 'scheduleLive'>
  selected(): SessionRef | null
  writeReady(): boolean
  degraded(): void
  invalidateControl(): void
  refreshControl(): void
  disconnectPending(keep: boolean): void
  refreshPending(scope: EnvironmentScope): void
  interrupted(updating: boolean): void
  reconnected(): void
  connected(): void
}

// HTTP health and the authenticated event connection recover independently.
// A matching pong proves liveness. It cannot authorize an old control snapshot.
export function useWorkspaceRecovery(port: RecoveryPort, options: Options) {
  const { versions, runtime } = options
  const streamIssue = ref<ConnectionIssue | null>(null)
  const probing = ref(false)
  const recovering = ref(false)
  let missedRefresh = false

  function observe(signal: AbortSignal, retryReading: () => void) {
    // Browser connectivity can wake a pending bookmark, but only an authenticated
    // response clears the degraded state. Both subscriptions end with the workspace.
    window.addEventListener('online', retryReading, { signal })
    port.observeReads(
      signal,
      () => {
        recovering.value = true
        options.degraded()
      },
      () => {
        recovering.value = false
        retryReading()
      },
    )
  }
  function defer() {
    probing.value = true
    missedRefresh = true
  }
  function refreshPending(scope: EnvironmentScope) {
    if (document.visibilityState === 'visible') options.refreshPending(scope)
  }
  function verifyForeground() {
    if (!probing.value || document.visibilityState === 'hidden') return
    options.disconnectPending(true)
    options.invalidateControl()
    probing.value = false
    if (missedRefresh) {
      missedRefresh = false
      runtime.schedule()
    }
    const scope = options.selected()
    if (scope && versions.value?.[scope.target]?.epoch === scope.epoch) options.refreshControl()
    for (const [target, { epoch }] of Object.entries(versions.value ?? {})) refreshPending({ target, epoch })
  }
  const events = {
    refreshPending,
    responsive: verifyForeground,
    probing() {
      probing.value = true
    },
    connected() {
      verifyForeground()
      if (streamIssue.value) {
        // A second outage can invalidate the identity during a slow read.
        if (!options.writeReady()) runtime.cancel()
        options.reconnected()
      }
      streamIssue.value = null
      options.connected()
    },
    disconnected(issue: ConnectionIssue) {
      if (!streamIssue.value || issue === 'update') streamIssue.value = issue
      options.interrupted(issue === 'update')
      options.disconnectPending(probing.value)
      options.degraded()
    },
    schedule(connectionChanged: boolean) {
      if (document.visibilityState === 'hidden') return defer()
      if (connectionChanged) runtime.schedule()
      else runtime.scheduleLive(Object.keys(versions.value ?? {}).length)
    },
  }
  return { streamIssue, probing, recovering, observe, defer, events }
}
