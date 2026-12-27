import type { Ref } from 'vue'
import type { ConnectionIssue, WorkspaceEvent } from '../../ports/realtime'
import type { EnvironmentCatalogResult } from '../../domain/environment'
import {
  currentScope,
  type EnvironmentScope,
  type EnvironmentVersions,
  type SessionRef,
} from '../../domain/scope'

export type SyncOptions = {
  versions: Ref<EnvironmentVersions | null>
  catalog: Ref<EnvironmentCatalogResult[]>
  selected: Readonly<Ref<SessionRef | null>>
  identityCurrent: () => boolean
  initialReadInFlight: () => boolean
  resetSelection: () => void
  refreshMutes: (revision: number) => void
  receiveTranscript: (event: Extract<WorkspaceEvent, { kind: 'transcript' }>) => void
  applyPendingVersions: (versions: EnvironmentVersions, previous: EnvironmentVersions | null) => void
  refreshPending: (scope: EnvironmentScope) => void
  pruneEnvironmentData: (versions: EnvironmentVersions, scopes: EnvironmentScope[]) => void
  disconnected: (issue: ConnectionIssue) => void
  connected: () => void
  probing: () => void
  responsive: () => void
  schedule: (connectionChanged: boolean) => void
}

export function createWorkspaceEventHandler(options: SyncOptions) {
  const { versions, catalog } = options
  return (event: WorkspaceEvent) => {
    if (!options.identityCurrent()) return
    if (event.kind === 'mutes') return options.refreshMutes(event.revision)
    if (event.kind === 'probing') return options.probing()
    if (event.kind === 'responsive') return options.responsive()
    if (event.kind === 'transcript') {
      options.receiveTranscript(event)
      return
    }
    if (event.kind === 'disconnected') {
      versions.value = null
      options.disconnected(event.issue)
      options.schedule(true)
      return
    }

    const previous = versions.value
    const next = event.versions
    const coveredByInitialRead = !previous && options.initialReadInFlight()
    versions.value = next
    if (!previous) options.connected()
    const selected = options.selected.value
    if (selected && !currentScope(selected, next)) options.resetSelection()
    options.applyPendingVersions(next, previous)
    catalog.value = catalog.value.filter((entry) => entry.kind !== 'ready' || currentScope(entry.page, next))
    const scopes = Object.entries(next).map(([target, { epoch }]) => ({ target, epoch }))
    options.pruneEnvironmentData(next, scopes)
    let connectionChanged = !previous || Object.keys(previous).length !== scopes.length
    for (const scope of scopes) {
      const before = previous?.[scope.target]
      if (before?.epoch !== scope.epoch) connectionChanged = true
      else if (before.revision < next[scope.target].revision) options.refreshPending(scope)
    }
    if (!coveredByInitialRead) options.schedule(connectionChanged)
  }
}
