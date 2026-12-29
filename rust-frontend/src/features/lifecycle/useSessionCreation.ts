import { computed, nextTick, type Ref } from 'vue'
import { operationScopeChanged, type EnvironmentScope } from '../../domain/scope'
import type { DirectorySelection } from '../../domain/lifecycle'
import type { ModelChoice } from '../../domain/usage'
import { confirmedCreation } from '../../domain/operation'
import type { SessionManagementOptions } from './sessionActions'

export function useSessionCreation(options: SessionManagementOptions, lifecycleError: Ref<string>) {
  const {
    lifecycle,
    lifecycleCurrent,
    identityCurrent,
    readDirectories,
    createDirectory,
    browseDirectories,
    createTargets,
    selectedEnvironment,
    selected,
    openLifecycleResult,
    sameSelection,
    refreshCommandControl,
    schedule,
  } = options
  function verify(scope: EnvironmentScope, signal: AbortSignal) {
    if (signal.aborted || !lifecycleCurrent(scope) || !identityCurrent(signal)) throw operationScopeChanged()
  }
  function guardedDirectoryRequest<Query, Page>(
    read: (scope: EnvironmentScope, query: Query, signal: AbortSignal) => Promise<Page>,
  ) {
    return async (scope: EnvironmentScope, query: Query, signal: AbortSignal) => {
      verify(scope, signal)
      const page = await read(scope, query, signal)
      verify(scope, signal)
      return page
    }
  }
  return computed(() => ({
    targets: createTargets.value,
    initialTarget: selectedEnvironment.value || selected.value?.target || '',
    async models(scope: EnvironmentScope, signal: AbortSignal) {
      verify(scope, signal)
      const result = await options.readCreationModels(scope, signal)
      verify(scope, signal)
      return result
    },
    notSent: options.notSent,
    read: guardedDirectoryRequest(readDirectories),
    mkdir: guardedDirectoryRequest(createDirectory),
    browse: guardedDirectoryRequest(browseDirectories),
    async create(
      scope: EnvironmentScope,
      choice: DirectorySelection,
      name: string,
      settings: ModelChoice | null,
      current: () => boolean,
    ) {
      const valid = () => current() && lifecycleCurrent(scope)
      const result = await lifecycle.submit({ kind: 'create', scope, ...choice }, valid, valid, (receipt) =>
        openLifecycleResult(scope, receipt),
      )
      if (!result?.resourceId || !valid()) return
      openLifecycleResult(scope, result)
      if (!name && !settings) return
      // Late creation receipts restore the thread without replaying settings or naming.
      const created = { target: scope.target, epoch: scope.epoch, threadId: result.resourceId }
      const active = () => sameSelection(created) && lifecycleCurrent(created)
      // Submit the explicit title before model initialization can delay or fail.
      if (name && active()) {
        try {
          await lifecycle.submit({ kind: 'rename', scope: created, name, archived: false }, active)
        } catch {
          if (active())
            lifecycleError.value = lifecycle.pendingFor(created).some((entry) => entry.action === 'rename')
              ? '会话已创建，名称待核对。请点击「核对命名操作」。'
              : '会话已创建，名称未设置。可从会话菜单重新命名。'
        } finally {
          schedule()
        }
      }
      if (settings && active()) {
        await nextTick()
        if (!active()) return
        await refreshCommandControl(true)
        if (!active()) return
        const applied = await options.applyModel(settings)
        if (!active()) return
        if (!applied) lifecycleError.value = '会话已创建，模型设置未确认。请在会话内核对，勿重复创建。'
      }
    },
    pending: (scope: EnvironmentScope) =>
      lifecycle.pendingFor({ target: scope.target, threadId: null }).map((entry) => entry.id),
    async check(scope: EnvironmentScope, id: string, current: () => boolean) {
      const results = await lifecycle.inspect(
        { target: scope.target, threadId: null },
        () => current() && lifecycleCurrent(scope),
      )
      const confirmed = confirmedCreation(results, id)
      if (confirmed && current() && lifecycleCurrent(scope)) openLifecycleResult(scope, confirmed)
    },
  }))
}
