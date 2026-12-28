import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import {
  lifecycleEligible,
  PriorLifecycleOperationError,
  type MenuLifecycleAction,
  type QuickLifecycleAction,
  type LifecycleCommand,
} from '../../domain/lifecycle'
import type { SessionRef } from '../../domain/scope'
import { terminalResumeCommand } from '../../domain/terminalResume'
import { copyText } from '../../clipboard'
import type { SessionRowRef as Row } from '../catalog'
import type { SessionManagementOptions } from './sessionActions'
import { useSessionCreation } from './useSessionCreation'
import { useSessionEntry } from './useSessionEntry'

/** Lifecycle presentation and confirmation orchestration. Native operations remain in useLifecycle. */
export function useSessionManagement(options: SessionManagementOptions) {
  const {
    lifecycle,
    archived,
    batchBusy,
    currentRow,
    lifecycleScopeAvailable,
    identityCurrent,
    verifyClipboard,
    readResumeEndpoint,
    applyLifecycleResult,
    schedule,
  } = options
  const lifecycleBusy = lifecycle.busy
  const managementAnchor = shallowRef<HTMLElement | null>(null)
  const lifecycleError = ref('')
  const management = ref<{ scope: SessionRef; archived: boolean } | null>(null)
  const managementAction = ref<MenuLifecycleAction | null>(null)
  const managementNotice = ref('')
  const managementError = ref('')
  const managementNeedsReview = ref(false)
  const managementQuickAction = ref(false)
  const managementCopying = ref(false)
  const managedRow = computed(() =>
    management.value && archived.value === management.value.archived
      ? currentRow(management.value.scope)
      : undefined,
  )
  function actionsFor(row?: Row) {
    if (!row) return []
    const actions: MenuLifecycleAction[] = []
    if (options.canManage()) {
      actions.push('rename')
      if (archived.value) actions.push('unarchive')
    }
    if (options.canDelete()) actions.push('delete')
    return actions.map((kind) => ({
      kind,
      enabled: lifecycleScopeAvailable(row) && lifecycleEligible(row.thread, kind, archived.value),
    }))
  }
  const managementActions = computed(() => actionsFor(managedRow.value))
  const managementPending = computed(() =>
    managedRow.value ? lifecycle.pendingFor(managedRow.value).map((entry) => entry.id) : [],
  )
  function quickActionAllowed(row: Row, kind: QuickLifecycleAction) {
    const latest = currentRow(row)
    return (
      (kind === 'rename' ? options.canManage() : options.canDelete() && !archived.value) &&
      !lifecycleBusy.value &&
      !batchBusy.value &&
      !!latest &&
      lifecycleScopeAvailable(latest) &&
      lifecycleEligible(latest.thread, kind, archived.value)
    )
  }
  function openQuickAction(row: Row, kind: QuickLifecycleAction, anchor: HTMLElement | null) {
    if (!quickActionAllowed(row, kind)) return
    options.closeQuickActions()
    openManagement(row, anchor)
    managementQuickAction.value = true
    managementAction.value = kind
    managementNeedsReview.value = managementPending.value.length > 0
  }
  function closeManagementAction() {
    if (managementQuickAction.value) closeManagement()
    else managementAction.value = null
  }
  function openManagement(row: Row, event: MouseEvent | HTMLElement | null) {
    if (!identityCurrent() || !currentRow(row)) return
    const anchor = event instanceof MouseEvent ? event.currentTarget : event
    managementAnchor.value = anchor instanceof HTMLElement ? anchor : null
    management.value = { scope: row, archived: archived.value }
    managementAction.value = null
    managementNeedsReview.value = false
    managementQuickAction.value = false
    managementError.value = ''
    managementNotice.value = ''
  }
  function closeManagement(restoreFocus = true) {
    management.value = null
    managementAction.value = null
    managementNeedsReview.value = false
    managementQuickAction.value = false
    managementError.value = ''
    managementNotice.value = ''
    const focus = managementAnchor.value
    managementAnchor.value = null
    if (restoreFocus) void nextTick(() => focus?.isConnected && focus.focus({ preventScroll: true }))
  }
  watch(managedRow, (row) => {
    if (!row && management.value) closeManagement()
  })
  async function copyManaged(resume: boolean) {
    const entry = management.value
    if (!entry || managementCopying.value) return
    const scope = entry.scope
    const signal = AbortSignal.timeout(12000)
    const current = () => management.value === entry && lifecycleScopeAvailable(scope)
    managementCopying.value = true
    managementError.value = ''
    managementNotice.value = ''
    try {
      if (!current() || !identityCurrent(signal)) return
      const value = resume
        ? terminalResumeCommand(scope.threadId, await readResumeEndpoint(scope, signal))
        : scope.threadId
      if (!current() || !(await verifyClipboard(signal)) || !current()) return
      const copied = await copyText(value)
      if (!current()) return
      const label = resume ? '终端恢复命令' : '会话 ID'
      if (copied) managementNotice.value = '已复制' + label
      else window.prompt('请手动复制' + label, value)
    } catch (error) {
      if (current()) managementError.value = (error as Error).message
    } finally {
      managementCopying.value = false
    }
  }
  async function manageSession(name: string, savedSideChatIds?: string[]) {
    const entry = management.value
    const kind = managementAction.value
    if (!entry || !kind) return false
    const scope = entry.scope
    const current = () => management.value === entry && lifecycleScopeAvailable(scope)
    const eligible = () => managementActions.value.some((item) => item.kind === kind && item.enabled)
    const command: LifecycleCommand =
      kind === 'rename'
        ? { kind, scope, name, archived: entry.archived }
        : kind === 'delete'
          ? { kind, scope, archived: entry.archived, confirmId: scope.threadId, savedSideChatIds }
          : { kind, scope }
    try {
      const result = await lifecycle.submit(command, current, eligible)
      if (!result) {
        schedule()
        return false
      }
      applyLifecycleResult(scope, kind)
      schedule()
      return true
    } catch (error) {
      if (
        management.value === entry &&
        (error instanceof PriorLifecycleOperationError || lifecycle.pendingFor(scope).length)
      ) {
        managementNeedsReview.value = true
        managementError.value = '操作结果待核对，请勿重复提交。'
      }
      throw error
    }
  }
  async function checkManagement() {
    const entry = management.value
    if (!entry) return
    const current = () => management.value === entry && lifecycleScopeAvailable(entry.scope)
    managementError.value = ''
    managementNotice.value = ''
    try {
      const records = await lifecycle.inspect(entry.scope, current)
      if (!current()) return
      if (!lifecycle.pendingFor(entry.scope).length) managementNeedsReview.value = false
      if (records.some((item) => item.state === 'confirmed')) managementNotice.value = '后台已确认操作。'
      if (records.some((item) => item.state === 'rejected')) managementError.value = '后台未执行该操作。'
      schedule()
    } catch (error) {
      if (current()) managementError.value = (error as Error).message
    }
  }
  return {
    lifecycleError,
    management,
    managementAnchor,
    managementAction,
    managementNotice,
    managementError,
    managementNeedsReview,
    managementCopying,
    managedRow,
    managementActions,
    actionsFor,
    managementPending,
    quickActionAllowed,
    openQuickAction,
    openManagement,
    closeManagementAction,
    closeManagement,
    copyManaged,
    manageSession,
    checkManagement,
    directorySource: useSessionCreation(options, lifecycleError),
    ...useSessionEntry(options, lifecycleError),
  }
}
