import { ref, type Ref } from 'vue'
import type { EnvironmentCatalogResult } from '../../domain/environment'
import type { CommandControl } from '../../domain/operation'
import type { EnvironmentScope, EnvironmentVersions } from '../../domain/scope'

type Resources = {
  retryMutes(): void
  transcriptSync: { poll(): void }
  schedule(): void
  quotaRecovery: Readonly<Ref<CommandControl['quotaRecovery']>>
  commands: { refresh(): void }
  pullUsage(): void
  catalog: Readonly<Ref<EnvironmentCatalogResult[]>>
  versions: Readonly<Ref<EnvironmentVersions | null>>
  prefs: { pull(scope: EnvironmentScope, revision: number, force: boolean): void }
  cancelPendingReads(): void
  cancelPagination(): void
  usage: { prune(scopes: EnvironmentScope[]): void }
  reader: { reset(): void }
  realtime: { stop(): void }
}

// The scheduler starts after all subscribers exist. Its stop path aborts the
// active read before releasing them, including when an identity expires.
export function useWorkspaceLifetime(resources: () => Resources) {
  const toast = ref('')
  let timer: number | undefined
  let released = false

  function showToast(message: string) {
    if (released) return
    if (timer !== undefined) clearTimeout(timer)
    toast.value = message
    timer = window.setTimeout(() => {
      timer = undefined
      toast.value = ''
    }, 2400)
  }
  function pollWorkspace() {
    if (released) return
    const owners = resources()
    owners.retryMutes()
    owners.transcriptSync.poll()
    owners.schedule()
    if (owners.quotaRecovery.value) {
      void owners.commands.refresh()
      owners.pullUsage()
    }
    for (const result of owners.catalog.value)
      if (
        result.kind === 'ready' &&
        owners.versions.value?.[result.page.target]?.preferencesRevision === undefined
      )
        void owners.prefs.pull(result.page, 0, true)
  }
  function releaseWorkspace() {
    if (released) return
    released = true
    const owners = resources()
    owners.cancelPendingReads()
    owners.cancelPagination()
    owners.usage.prune([])
    owners.reader.reset()
    owners.realtime.stop()
    clearTimeout(timer)
  }
  return { showToast, toast, pollWorkspace, releaseWorkspace }
}
