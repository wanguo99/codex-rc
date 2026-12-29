import { computed, onScopeDispose, ref, watch, type Ref } from 'vue'
import type { EnvironmentSummary } from '../../domain/environment'
import type { SessionRef } from '../../domain/scope'

type Source<T> = Readonly<Ref<T>>
type Context = { target: string; threadId?: string }

/** Coordinate transitions into history. Receipts and server checks stay in operationHistory. */
export function useOperationPanel(options: {
  environments: Source<readonly EnvironmentSummary[]>
  active: () => boolean
  selected: Source<SessionRef | null>
  archived: Source<boolean>
  refreshCommands: () => void
  closeCreation: () => void
  management: Source<{ scope: SessionRef } | null>
  closeManagement: (restoreFocus: boolean) => void
  checkManagement: () => Promise<void>
  managementPending: Source<readonly unknown[]>
}) {
  const recordContext = ref<Context | null>(null)
  const operationTargets = computed(() => options.environments.value.filter((env) => env.manageable))
  let disposed = false
  const authorizedOperationTarget = (id: string) =>
    !disposed && options.active() && operationTargets.value.some((env) => env.target === id)

  function closeRecords() {
    recordContext.value = null
  }
  watch([options.selected, options.archived], closeRecords)
  onScopeDispose(() => {
    disposed = true
    closeRecords()
  })

  function openCommandRecords() {
    const scope = options.selected.value
    if (!scope || !authorizedOperationTarget(scope.target)) return
    recordContext.value = { target: scope.target, threadId: scope.threadId }
    options.refreshCommands()
  }
  function openCreationRecords(target?: string) {
    if (!target || !authorizedOperationTarget(target)) return
    options.closeCreation()
    recordContext.value = { target }
  }
  function openManagementRecords() {
    const entry = options.management.value
    if (!entry || !authorizedOperationTarget(entry.scope.target)) return
    const { target, threadId } = entry.scope
    options.closeManagement(false)
    recordContext.value = { target, threadId }
  }
  async function checkPendingManagement() {
    const entry = options.management.value
    if (!entry || !authorizedOperationTarget(entry.scope.target)) return
    await options.checkManagement()
    if (entry === options.management.value && options.managementPending.value.length) openManagementRecords()
  }
  return {
    recordContext,
    operationTargets,
    authorizedOperationTarget,
    closeRecords,
    openCommandRecords,
    openCreationRecords,
    openManagementRecords,
    checkPendingManagement,
  }
}
