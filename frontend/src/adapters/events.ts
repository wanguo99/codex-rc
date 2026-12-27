import type { EnvironmentVersions } from '../domain/scope'
import type { ConnectionIssue, WorkspaceEvent, WorkspaceEvents } from '../ports/realtime'
import { createTranscriptSubscription } from './events/transcript'

const PROBE_TIMEOUT_MS = 2000
const CONNECT_TIMEOUT_MS = 10000
const RETRY_MS = 2000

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
): WorkspaceEvents {
  let active = true
  let socket: WebSocket | null = null
  let timer: number | undefined
  let probeTimer: number | undefined
  let probeSequence = 0
  const transcript = createTranscriptSubscription((message) => {
    if (socket?.readyState === WebSocket.OPEN) socket.send(message)
  }, listener)
  function cancelProbe() {
    clearTimeout(probeTimer)
    probeTimer = undefined
  }
  function disconnect(stream: WebSocket, immediate: boolean, issue: ConnectionIssue = 'network') {
    if (!active || socket !== stream) return
    // Invalidate the old callbacks before close. A suspended socket can deliver
    // queued messages and a late close after its replacement is already usable.
    socket = null
    transcript.disconnected()
    clearTimeout(renewal)
    clearTimeout(timer)
    cancelProbe()
    stream.close()
    listener({ kind: 'disconnected', issue })
    if (!active) return
    if (immediate) connect()
    else timer = window.setTimeout(connect, RETRY_MS)
  }
  function foreground() {
    if (!active || document.visibilityState !== 'visible') return
    const stream = socket
    if (!stream) return connect()
    if (stream.readyState === WebSocket.CONNECTING) return
    if (stream.readyState !== WebSocket.OPEN) return disconnect(stream, true)
    if (probeTimer !== undefined) return
    // OPEN may describe a connection that disappeared while the tab was frozen.
    // Check the authenticated transport without replaying the transcript or a write.
    listener({ kind: 'probing' })
    probeTimer = window.setTimeout(() => disconnect(stream, true), PROBE_TIMEOUT_MS)
    try {
      stream.send(JSON.stringify({ type: 'workbench.ping', sequence: ++probeSequence }))
    } catch {
      disconnect(stream, true)
    }
  }
  let renewal: number | undefined
  function report(visible = document.visibilityState === 'visible') {
    clearTimeout(renewal)
    if (!active || socket?.readyState !== WebSocket.OPEN) return
    socket.send(JSON.stringify({ type: 'workbench.visibility', visible }))
    if (visible) renewal = window.setTimeout(report, 20000)
  }
  function pageHidden() {
    report(false)
  }
  function clearNotices() {
    if (document.visibilityState === 'visible') navigator.serviceWorker?.controller?.postMessage('rc-clear')
  }
  function visibilityChanged() {
    clearNotices()
    report()
    if (document.visibilityState === 'visible') foreground()
    else cancelProbe()
  }
  function pageShown(event: PageTransitionEvent) {
    if (event.persisted) visibilityChanged()
  }
  function connect() {
    if (!active || socket) return
    clearTimeout(timer)
    const stream = new WebSocket(
      (location.protocol === 'https:' ? 'wss:' : 'ws:') + '//' + location.host + path,
      protocols,
    )
    socket = stream
    timer = window.setTimeout(() => disconnect(stream, false), CONNECT_TIMEOUT_MS)
    stream.onopen = () => {
      if (active && socket === stream) {
        if (document.visibilityState === 'visible') report()
      }
    }
    stream.onmessage = (event) => {
      if (!active || socket !== stream) return
      try {
        const value = JSON.parse(event.data)
        if (value?.type === 'service.updating' && value.schemaVersion === 2)
          return disconnect(stream, false, 'update')
        if (value?.type === 'mutes.changed') {
          if (value.schemaVersion === 2 && Number.isSafeInteger(value.revision) && value.revision > 0)
            listener({ kind: 'mutes', revision: value.revision })
          return
        }
        if (value?.type === 'workbench.pong') {
          if (probeTimer !== undefined && value.schemaVersion === 2 && value.sequence === probeSequence) {
            cancelProbe()
            listener({ kind: 'responsive' })
          }
          return
        }
        if (value?.type === 'transcript.live') return transcript.receive(value)
        const versions = parse(value)
        if (versions) {
          clearTimeout(timer)
          transcript.targetsChanged(
            versions,
            value.schemaVersion === 2 && value.transcriptRecoveryV1 === true,
          )
        }
      } catch {
        /* malformed event is not authoritative */
      }
    }
    stream.onclose = (event) => {
      disconnect(
        stream,
        probeTimer !== undefined && event.code !== 1008 && event.code !== 1013,
        event.code === 1012 ? 'restart' : 'network',
      )
    }
  }
  connect()
  clearNotices()
  document.addEventListener('visibilitychange', visibilityChanged)
  window.addEventListener('pageshow', pageShown)
  window.addEventListener('pagehide', pageHidden)
  window.addEventListener('online', foreground)
  return {
    selectTranscript: transcript.selectTranscript,
    close() {
      if (!active) return
      active = false
      document.removeEventListener('visibilitychange', visibilityChanged)
      window.removeEventListener('pageshow', pageShown)
      window.removeEventListener('pagehide', pageHidden)
      clearTimeout(renewal)
      window.removeEventListener('online', foreground)
      clearTimeout(timer)
      cancelProbe()
      socket?.close()
      socket = null
      transcript.disconnected()
    },
  }
}
