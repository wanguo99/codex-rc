import type { IdentityContext } from '../../domain/scope'
import type { RealtimePort, WorkspaceEvents } from '../../ports/realtime'
import type { useTranscriptSubscription } from './useTranscriptSubscription'
import { createWorkspaceEventHandler, type SyncOptions } from './workspaceSync'

// One workbench connection per mounted identity. A change in conversation
// updates the existing subscription without reopening the socket.
export function useWorkspaceRealtime(
  port: RealtimePort,
  identity: IdentityContext,
  transcript: ReturnType<typeof useTranscriptSubscription>,
  options: Omit<SyncOptions, 'receiveTranscript'>,
) {
  let stream: WorkspaceEvents | undefined
  let stopped = false
  const handle = createWorkspaceEventHandler({ ...options, receiveTranscript: transcript.receive })
  function start() {
    if (stream || stopped || !options.identityCurrent()) return
    const connection = port.subscribe(identity, (event) => {
      if (!stopped) handle(event)
    })
    if (stopped || !options.identityCurrent()) return connection.close()
    stream = connection
    transcript.attach((scope, activity, force) => {
      // The view watcher may run after the identity changed in the same tick.
      if (!options.identityCurrent()) return stop()
      connection.selectTranscript(scope, activity, force)
    })
  }
  function stop() {
    stopped = true
    transcript.attach()
    stream?.close()
    stream = undefined
  }
  return { start, stop }
}
