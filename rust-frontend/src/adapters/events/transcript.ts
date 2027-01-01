import { currentScope, sessionRefKey, type EnvironmentVersions, type SessionRef } from '../../domain/scope'
import { matchesLiveScope, nextLivePosition, parseLiveTranscript } from './frames'
import type { LivePosition } from '../../domain/liveTranscript'
import type { WorkspaceEvent } from '../../ports/realtime'

type Selection = { subscription: number; scope: SessionRef | null; activity: boolean }
const key = (scope: SessionRef | null) => (scope ? sessionRefKey(scope) : '')

/** One workspace choice survives a reconnect. Capabilities and stream positions belong to a single socket. */
export function createTranscriptSubscription(
  send: (text: string) => void,
  listener: (event: WorkspaceEvent) => void,
) {
  let selection: Selection | undefined
  let serial = 0
  let versions: EnvironmentVersions | undefined
  let recovery: boolean | undefined
  let awaitingReset = false
  let position: LivePosition | undefined

  function sendSelection() {
    if (!selection || recovery === undefined) return
    const { subscription, scope, activity } = selection
    send(
      JSON.stringify({
        type: 'transcript.subscribe',
        subscription,
        scope,
        ...(activity && { activity }),
        ...(recovery && { transcriptRecoveryV1: true }),
      }),
    )
  }

  function selectTranscript(scope: SessionRef | null, includeActivity: boolean, force = false) {
    // Do not let a pending HTTP read or a delayed repair select a revoked target.
    if (scope && versions && !currentScope(scope, versions)) scope = null
    const activity = !!scope && includeActivity
    const same = key(scope) === key(selection?.scope ?? null) && activity === !!selection?.activity
    if (same && (!force || awaitingReset || !scope)) return
    awaitingReset = !!scope && force
    position = undefined
    selection = {
      subscription: ++serial,
      scope: scope ? { target: scope.target, epoch: scope.epoch, threadId: scope.threadId } : null,
      activity,
    }
    sendSelection()
  }

  function targetsChanged(next: EnvironmentVersions, supportsRecovery: boolean) {
    versions = next
    if (selection?.scope && !currentScope(selection.scope, next)) {
      // Retire the old scope before the UI's asynchronous watcher runs. A fresh
      // connection has nothing to unsubscribe, an established one needs a clear.
      if (recovery === undefined) selection = undefined
      else selectTranscript(null, false)
    }
    listener({ kind: 'versions', versions: next })
    // The listener may have selected a different thread or closed the socket.
    if (versions === next && recovery === undefined) {
      recovery = supportsRecovery
      sendSelection()
    }
  }

  function receive(value: unknown) {
    if (recovery === undefined || !selection?.scope) return
    const { subscription, scope, activity } = selection
    if (!matchesLiveScope(value, subscription, scope)) return
    const live = parseLiveTranscript(value, subscription, scope)
    if (!live) return selectTranscript(scope, activity, true)
    if (awaitingReset && !live.reset) return
    const next = recovery && nextLivePosition(position, value, live)
    if (next === 'skip') return
    if (next === 'resubscribe') return selectTranscript(scope, activity, true)
    if (next && next.resetReason) live.resetReason = next.resetReason
    awaitingReset = false
    listener({ kind: 'transcript', ...live })
    // The consumer may synchronously reject a delta or close the stream.
    if (next && recovery && subscription === selection.subscription) position = next
  }

  function disconnected() {
    if (!selection?.scope) selection = undefined
    versions = undefined
    recovery = undefined
    position = undefined
    awaitingReset = false
  }

  return { selectTranscript, targetsChanged, receive, disconnected }
}
