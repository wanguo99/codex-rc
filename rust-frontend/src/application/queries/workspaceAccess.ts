import type { Ref } from 'vue'
import type { PreferencePort } from '../../domain/preferences'
import { currentScope, scopeKey, type EnvironmentScope, type EnvironmentVersions } from '../../domain/scope'
import type { UsageReadPort } from '../../ports/usage'

type Access = {
  versions: Readonly<Ref<EnvironmentVersions | null>>
  identityCurrent(signal?: AbortSignal): boolean
  writeReady(): boolean
  currentRowScope(scope: EnvironmentScope): boolean
  observeInputAccount(scope: EnvironmentScope, account: string | null): void
}

const accessChanged = () => new Error('身份或连接已变化。')

// Reads return within the lifetime of the identity that requested them.
// A multi-target order is a single operation. Check every participant both
// before dispatch and after completion, without replaying a late write.
export function workspaceAccess(
  source: PreferencePort & UsageReadPort,
  { identityCurrent, writeReady, currentRowScope, versions, observeInputAccount }: Access,
) {
  const current = (scope: EnvironmentScope, signal: AbortSignal) =>
    identityCurrent(signal) && currentRowScope(scope)

  async function writeForTargets<T>(targets: EnvironmentScope[], send: () => Promise<T>) {
    if (!writeReady() || !targets.every(currentRowScope)) throw accessChanged()
    const result = await send()
    if (!identityCurrent() || !targets.every(currentRowScope)) throw accessChanged()
    return result
  }

  const preferences: PreferencePort = {
    async readPreferences(scope, signal) {
      if (!identityCurrent(signal)) throw new Error('身份已变化，请重新登录。')
      const snapshot = await source.readPreferences(scope, signal)
      if (!identityCurrent(signal)) throw new Error('身份已变化，请重新登录。')
      if (
        scopeKey(snapshot) === scopeKey(scope) &&
        currentRowScope(scope) &&
        (!versions.value || currentScope(scope, versions.value))
      )
        observeInputAccount(scope, snapshot.scope)
      return snapshot
    },
    writePreferences: (scope, data) => writeForTargets([scope], () => source.writePreferences(scope, data)),
    writeSessionOrder: (pinned, order) =>
      writeForTargets([...order.keys()], () => source.writeSessionOrder(pinned, order)),
  }

  const readLimits: UsageReadPort['readLimits'] = async (scope, signal, onFirstDispatch) => {
    if (!identityCurrent(signal)) throw new Error('身份已变化。')
    const result = await source.readLimits(scope, signal, onFirstDispatch)
    if (!current(scope, signal)) throw accessChanged()
    return result
  }
  function preferenceRevision({ target, epoch }: EnvironmentScope) {
    const version = versions.value?.[target]
    if (version?.epoch === epoch) return version.preferencesRevision
  }
  return { preferences, preferenceRevision, current, readLimits }
}
