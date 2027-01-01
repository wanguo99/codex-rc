import { computed, ref } from 'vue'
import type { EnvironmentSummary } from '../../domain/environment'
import type { EnvironmentScope, EnvironmentVersions, IdentityContext } from '../../domain/scope'
import type { EnvironmentPort } from '../../ports/environment'

type Context = {
  adapter: EnvironmentPort
  identity: IdentityContext
  revalidateRecovery(
    identity: IdentityContext,
    signal: AbortSignal,
    stage?: 'disconnected-environments',
  ): Promise<boolean>
}

// The management list and the live epoch snapshot are independent. A saved
// draft may outlive a short outage, never a confirmed account/binding change.
export function useEnvironmentRuntime(
  props: Context,
  discard: (target: string) => void,
  forgetPreferences?: (target: string) => void,
  disconnected?: () => boolean,
) {
  const environments = ref<EnvironmentSummary[]>([])
  const environmentLoaded = ref(false)
  const versions = ref<EnvironmentVersions | null>(null)
  const onlineEnvironments = computed(() => environments.value.filter((env) => env.connection === 'online'))
  const accounts = new Map<string, string | null>()

  function forget(target: string) {
    accounts.delete(target)
    forgetPreferences?.(target)
    discard(target)
  }
  function observeAccount({ target }: EnvironmentScope, account: string | null) {
    const changed = accounts.has(target) && accounts.get(target) !== account
    if (changed) discard(target)
    accounts.set(target, account)
    return changed
  }
  function targetRevision({ target }: EnvironmentScope) {
    return environments.value.find((item) => item.target === target)?.configRevision
  }
  function manageableTargets() {
    return new Set(environments.value.filter((item) => item.manageable).map((item) => item.target))
  }
  async function refresh(signal: AbortSignal, current: () => boolean) {
    // During a service outage, probe with the existing device-bound GET.
    // Its result must still pass identity verification before publication.
    const stage = disconnected?.() ? 'disconnected-environments' : undefined
    if (signal.aborted || !(await props.revalidateRecovery(props.identity, signal, stage)) || !current())
      return
    const next = await props.adapter.listEnvironments(signal)
    if (!current() || !(await props.revalidateRecovery(props.identity, signal)) || !current()) return
    const membership = new Map(next.map((item) => [item.target, item]))
    const missed =
      !environmentLoaded.value && Object.keys(versions.value ?? {}).some((target) => !membership.has(target))
    for (const previous of environments.value) {
      const replacement = membership.get(previous.target)
      if (!replacement?.manageable || replacement.configRevision !== previous.configRevision)
        forget(previous.target)
    }
    environments.value = next
    environmentLoaded.value = true
    const manageable = manageableTargets()
    const allowed = new Set(
      next.filter((item) => item.manageable && item.connection === 'online').map((item) => item.target),
    )
    const scopeValid = (scope: EnvironmentScope) =>
      allowed.has(scope.target) && (!versions.value || versions.value[scope.target]?.epoch === scope.epoch)
    function authorizedVersions(scopes: EnvironmentScope[]) {
      const result: EnvironmentVersions = Object.create(null)
      for (const [target, version] of Object.entries(versions.value ?? {})) {
        if (allowed.has(target)) result[target] = version
      }
      for (const scope of scopes) {
        if (scopeValid(scope)) result[scope.target] = { epoch: scope.epoch, revision: 0 }
      }
      return result
    }
    return { allowed, manageable, missed, scopeValid, authorizedVersions }
  }
  return {
    environments,
    environmentLoaded,
    versions,
    onlineEnvironments,
    targetRevision,
    manageableTargets,
    refresh,
    observeAccount,
    forget,
    clearAccounts: () => accounts.clear(),
  }
}
