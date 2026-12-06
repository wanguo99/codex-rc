import type { EnvironmentVersions } from '../domain/scope'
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
  function connect() {
    if (!active) return
    const stream = new WebSocket(
      (location.protocol === 'https:' ? 'wss:' : 'ws:') + '//' + location.host + tabApiPath(path),
      protocols,
    )
    socket = stream
    stream.onmessage = (event) => {
      if (!active || socket !== stream) return
      try {
        const versions = parse(JSON.parse(event.data))
        if (versions) listener({ kind: 'versions', versions })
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
  return () => {
    active = false
    clearTimeout(timer)
    socket?.close()
    socket = null
  }
}
