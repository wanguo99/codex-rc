import type { Ref } from 'vue'
import type { CatalogQuery, EnvironmentCatalogResult } from '../../domain/environment'
import {
  scopeKey,
  sessionRefKey,
  type EnvironmentScope,
  type EnvironmentRef,
  type EnvironmentVersions,
  type SessionRef,
} from '../../domain/scope'
import type { PendingIndexSnapshot } from '../../ports/interactions'
import type { RecoveryPort } from '../../ports/recovery'
import type { useEnvironmentRuntime } from '../runtime/useEnvironmentRuntime'
import type { useWorkspaceNotifications } from '../runtime/useWorkspaceNotifications'

type Environment = Pick<ReturnType<typeof useEnvironmentRuntime>, 'environments' | 'versions' | 'refresh'>
type Access = NonNullable<Awaited<ReturnType<Environment['refresh']>>>
type ScopedCache = { prune(scopes: EnvironmentScope[]): void }
type Refresh = {
  environment: Environment
  projection: {
    catalog: Readonly<Ref<EnvironmentCatalogResult[]>>
    retainTargets(allowed: Set<string>): void
    stageTargets(allowed: Set<string>): void
    rememberInputTimes(live: ReadonlySet<string>): void
  }
  reader: { selected: Readonly<Ref<SessionRef | null>>; reset(): void; revoke(scope: SessionRef): void }
  recovery: Pick<RecoveryPort, 'confirmReadConnection'>
  notifications: Pick<ReturnType<typeof useWorkspaceNotifications>, 'target' | 'prune'>
  prefs: ScopedCache
  usage: ScopedCache
  drafts: { prune(versions: EnvironmentVersions, manageable: ReadonlySet<string>): void }
  pending: Ref<PendingIndexSnapshot[]>
  error: Ref<string>
  catalogQuery: Readonly<Ref<CatalogQuery>>
  targetFilter: Ref<string>
  readCatalog(
    access: Access,
    priority: string | undefined,
    signal: AbortSignal,
    current: () => boolean,
  ): Promise<{ pageFailures: string[]; completedDepths: ReadonlyMap<string, number> } | undefined>
  commitDepths(depths: ReadonlyMap<string, number>, live: ReadonlySet<string>): void
  identityCurrent(signal: AbortSignal): boolean
  pendingSession(): EnvironmentRef | null
  dismissOpenSession(): void
  retainOutgoing(keep: (scope: SessionRef) => boolean): void
  resetForReconnect(): void
  schedule(): void
  pruneSelection(): void
}

// The environment list gates publication of both catalogs and pending indices.
// A refresh may publish individual live targets as they become available. Only
// its still-current query may commit page depths and prune epoch-scoped caches.
export function workspaceRefresh(options: Refresh) {
  const { environment, projection, catalogQuery, targetFilter, pending, reader, notifications, drafts } =
    options
  const { selected } = reader
  return async function readWorkspace(signal: AbortSignal) {
    const requested = catalogQuery.value
    const current = () =>
      !signal.aborted &&
      options.identityCurrent(signal) &&
      requested.search === catalogQuery.value.search &&
      requested.archived === catalogQuery.value.archived
    const access = await environment.refresh(signal, current)
    if (!access || !current()) return
    const { allowed, manageable, scopeValid } = access
    const retained = (scope: EnvironmentScope, versions: EnvironmentVersions | null) =>
      allowed.has(scope.target) && (!versions?.[scope.target] || versions[scope.target].epoch === scope.epoch)
    if (access.missed) options.schedule()
    drafts.prune({}, manageable)
    projection.retainTargets(allowed)
    pending.value = pending.value.filter((index) => allowed.has(index.target))
    const chosen = selected.value
    // An offline environment may reconnect. Removal from the authorized
    // membership is final, so it cannot flush a bookmark or keep a locator.
    if (chosen && !manageable.has(chosen.target)) reader.revoke(chosen)
    else if (chosen && !retained(chosen, environment.versions.value)) options.resetForReconnect()
    const saved = options.pendingSession()
    if (saved && !manageable.has(saved.target)) options.dismissOpenSession()
    if (
      targetFilter.value &&
      !environment.environments.value.some((item) => item.target === targetFilter.value)
    )
      targetFilter.value = ''
    projection.stageTargets(allowed)

    // A fresh authorized environment list confirms the Web connection even
    // when an individual device is still waiting for its own native response.
    options.recovery.confirmReadConnection()
    const priority = options.pendingSession()?.target ?? notifications.target ?? selected.value?.target
    const result = await options.readCatalog(access, priority, signal, current)
    if (!result || !current()) return
    const { pageFailures, completedDepths } = result
    const scopes = projection.catalog.value.flatMap((item) => (item.kind === 'ready' ? [item.page] : []))
    options.prefs.prune(scopes)
    options.usage.prune([...scopes, ...pending.value].filter(scopeValid))
    const versions = access.authorizedVersions(scopes)
    options.retainOutgoing((item) => retained(item, versions))
    drafts.prune(versions, manageable)
    options.pruneSelection()
    const live = new Set(scopes.map(scopeKey))
    options.commitDepths(completedDepths, live)
    projection.rememberInputTimes(live)
    options.error.value = pageFailures.join(' · ')
    notifications.prune(manageable)
    if (
      chosen &&
      selected.value &&
      sessionRefKey(chosen) === sessionRefKey(selected.value) &&
      !retained(chosen, versions)
    ) {
      if (!manageable.has(chosen.target)) reader.revoke(chosen)
      else reader.reset()
    }
    return pageFailures.length === 0 && current()
  }
}
