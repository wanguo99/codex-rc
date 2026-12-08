import type { EnvironmentVersions, SessionRef } from '../domain/scope'
import { sessionKey } from '../domain/scope'
import { parseLiveTranscript } from '../liveTranscript'
import type { WorkspaceEvent } from './ports'
import { tabApiPath } from '../tabSessions'

export function parseVersions(value: unknown): EnvironmentVersions | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null
  const result: EnvironmentVersions = Object.create(null)
  for (const [target, item] of Object.entries(value)) {
    if (
      !target ||
      !item ||
      typeof item.epoch !== 'string' ||
      !item.epoch ||
      !Number.isInteger(item.revision) ||
      item.revision < 0
    )
      return null
    result[target] = { epoch: item.epoch, revision: item.revision }
    for (const key of ['preferencesRevision', 'catalogRevision'] as const)
      if (Number.isInteger(item[key]) && item[key] >= 0) result[target][key] = item[key]
  }
  return result
}

export function subscribeEvents(
  path: string,
  protocols: string[],
  parse: (value: unknown) => EnvironmentVersions | null,
  listener: (event: WorkspaceEvent) => void,
) {
  let active = true
  let socket: WebSocket | null = null
  let timer: number | undefined
  let selected: SessionRef | null = null
  let activity = false
  let subscription = 0
  const key = (scope: SessionRef | null) =>
    scope ? sessionKey(scope.target, scope.epoch, scope.threadId) : ''
  function sendSelection() {
    if (!socket || socket.readyState !== WebSocket.OPEN || !subscription) return
    socket.send(
      JSON.stringify({
        type: 'transcript.subscribe',
        subscription,
        scope: selected,
        ...(activity && { activity }),
      }),
    )
  }
  function selectTranscript(scope: SessionRef | null, includeActivity: boolean, force = false) {
    if (!force && key(scope) === key(selected) && includeActivity === activity) return
    selected = scope ? { target: scope.target, epoch: scope.epoch, threadId: scope.threadId } : null
    activity = includeActivity
    subscription++
    sendSelection()
  }
  function connect() {
    if (!active) return
    const stream = new WebSocket(
      (location.protocol === 'https:' ? 'wss:' : 'ws:') + '//' + location.host + tabApiPath(path),
      protocols,
    )
    socket = stream
    stream.onopen = () => {
      if (active && socket === stream) sendSelection()
    }
    stream.onmessage = (event) => {
      if (!active || socket !== stream) return
      try {
        const value = JSON.parse(event.data)
        const live = parseLiveTranscript(value, subscription, selected)
        if (live) listener({ kind: 'transcript', ...live })
        else {
          const versions = parse(value)
          if (versions) listener({ kind: 'versions', versions })
        }
      } catch {
        /* malformed event is not authoritative */
      }
    }
    stream.onclose = () => {
      if (!active || socket !== stream) return
      listener({ kind: 'disconnected' })
      timer = window.setTimeout(connect, 2000)
    }
  }
  connect()
  return {
    selectTranscript,
    close() {
      active = false
      clearTimeout(timer)
      socket?.close()
      socket = null
    },
  }
}
