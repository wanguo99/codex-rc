import { computed, nextTick, ref, watch, type Ref } from 'vue'
import type { LifecyclePort } from '../adapters/ports'
import {
  lifecycleEligible,
  type LifecycleAction,
  type QuickLifecycleAction,
  type LifecycleCommand,
  type LifecycleRecord,
} from '../domain/lifecycle'
import type { CommandControl } from '../domain/operation'
import type { EnvironmentScope, SessionRef } from '../domain/scope'
import { terminalResumeCommand } from '../terminalResume'
import { copyText } from '../clipboard'
import { PriorLifecycleOperationError, type useLifecycle } from './lifecycleStore'
import { rowKey, type SessionRowRef as Row } from './sessionCatalogStore'

type Options = {
  lifecycle: Pick<ReturnType<typeof useLifecycle>, 'busy' | 'pendingFor' | 'submit' | 'inspect'>
  archived: Readonly<Ref<boolean>>
  batchBusy: Readonly<Ref<boolean>>
  selected: Readonly<Ref<SessionRef | null>>
  current: Readonly<Ref<Row | undefined>>
  currentRow: (scope: SessionRef) => Row | undefined
  lifecycleScopeAvailable: (scope: EnvironmentScope) => boolean
  lifecycleCurrent: (scope: EnvironmentScope) => boolean
  canManage: () => boolean
  canDelete: () => boolean
  closeQuickActions: () => void
  identityCurrent: (signal?: AbortSignal) => boolean
  verifyClipboard: (signal: AbortSignal) => Promise<boolean>
  readResumeSocket: LifecyclePort['readResumeSocket']
  readDirectories: LifecyclePort['readDirectories']
  createTargets: Readonly<Ref<(EnvironmentScope & { label: string })[]>>
  selectedEnvironment: Readonly<Ref<string>>
  environmentLabels: () => boolean
  applyLifecycleResult: (scope: SessionRef, action: LifecycleAction) => void
  openLifecycleResult: (scope: EnvironmentScope, result: LifecycleRecord, threadId?: string) => void
  sameSelection: (scope: SessionRef) => boolean
  control: Readonly<Ref<CommandControl | null>>
  refreshCommandControl: (force: boolean) => Promise<void>
  schedule: () => void
  toast: Ref<string>
  showToast: (message: string) => void
}

/** Lifecycle presentation and confirmation orchestration. Native operations remain in useLifecycle. */
export function useSessionManagement(options: Options) {
  const {
    lifecycle,
    archived,
    batchBusy,
    selected,
    current,
    currentRow,
    lifecycleScopeAvailable,
    lifecycleCurrent,
    identityCurrent,
    verifyClipboard,
    readResumeSocket,
    readDirectories,
    createTargets,
    selectedEnvironment,
    applyLifecycleResult,
    openLifecycleResult,
    sameSelection,
    control,
    refreshCommandControl,
    schedule,
    toast,
    showToast,
  } = options
  const lifecycleBusy = lifecycle.busy
  let managementFocus: HTMLElement | null = null
  const lifecycleError = ref('')
  const management = ref<{ scope: SessionRef; archived: boolean } | null>(null)
  const managementAction = ref<LifecycleAction | null>(null)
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
  const managementActions = computed(() => {
    const row = managedRow.value
    if (!row) return []
    const actions: LifecycleAction[] = []
    if (options.canManage()) actions.push('rename', archived.value ? 'unarchive' : 'archive')
    if (options.canDelete()) actions.push('delete')
    return actions.map((kind) => ({
      kind,
      enabled: lifecycleScopeAvailable(row) && lifecycleEligible(row.thread, kind, archived.value),
    }))
  })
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
    if (!lifecycleScopeAvailable(row)) return
    const anchor = event instanceof MouseEvent ? event.currentTarget : event
    managementFocus = anchor instanceof HTMLElement ? anchor : null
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
    const focus = managementFocus
    managementFocus = null
    if (restoreFocus) void nextTick(() => focus?.isConnected && focus.focus({ preventScroll: true }))
  }
  watch(managedRow, (row) => {
    if (!row && management.value) closeManagement()
  })
  async function copyCurrentId() {
    const row = current.value
    if (!row || !lifecycleScopeAvailable(row)) return
    const isCurrent = () =>
      !!current.value && rowKey(current.value) === rowKey(row) && lifecycleScopeAvailable(row)
    try {
      if (!(await verifyClipboard(AbortSignal.timeout(12000))) || !isCurrent()) return
      const copied = await copyText(row.threadId)
      if (!isCurrent()) return
      if (!copied) {
        window.prompt('请手动复制会话 ID', row.threadId)
        return
      }
      showToast('已复制会话 ID')
    } catch (error) {
      if (isCurrent()) toast.value = (error as Error).message
    }
  }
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
        ? terminalResumeCommand(scope.threadId, await readResumeSocket(scope, signal))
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
  async function manageSession(name: string) {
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
          ? { kind, scope, archived: entry.archived, confirmId: scope.threadId }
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
  const directorySource = computed(() => ({
    targets: createTargets.value,
    initialTarget: selectedEnvironment.value || selected.value?.target || '',
    showTarget: options.environmentLabels(),
    async read(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal) {
      const current = () => lifecycleCurrent(scope)
      if (!current() || !identityCurrent(signal)) throw new Error('运行环境或登录身份已变化。')
      const page = await readDirectories(scope, cursor, signal)
      if (!identityCurrent(signal) || !current()) throw new Error('运行环境或登录身份已变化。')
      return page
    },
    async create(scope: EnvironmentScope, directoryId: string, current: () => boolean) {
      const result = await lifecycle.submit(
        { kind: 'create', scope, directoryId },
        () => current() && lifecycleCurrent(scope),
      )
      if (result) openLifecycleResult(scope, result)
    },
    pending: (scope: EnvironmentScope) =>
      lifecycle.pendingFor({ target: scope.target, threadId: null }).map((entry) => entry.id),
    async check(scope: EnvironmentScope, current: () => boolean) {
      const results = await lifecycle.inspect(
        { target: scope.target, threadId: null },
        () => current() && lifecycleCurrent(scope),
      )
      const confirmed = results.find((item) => item.state === 'confirmed')
      if (confirmed) openLifecycleResult(scope, confirmed)
    },
  }))
  const sessionEntry = computed(() => {
    const row = current.value
    if (!row || archived.value || !lifecycleCurrent(row)) return null
    if (row.loaded === true && control.value?.thread.attached === false)
      return { row, action: 'attach' as const }
    if (row.loaded === false && lifecycleEligible(row.thread, 'resume', false))
      return { row, action: 'resume' as const }
    return null
  })
  const lifecyclePending = computed(() => (selected.value ? lifecycle.pendingFor(selected.value) : []))
  watch([selected, archived], () => {
    lifecycleError.value = ''
  })
  async function enterSession() {
    const entry = sessionEntry.value
    if (!entry || lifecycleBusy.value || lifecyclePending.value.length) return
    const { row, action } = entry
    lifecycleError.value = ''
    const current = () => sameSelection(row) && lifecycleCurrent(row)
    const eligible = () => {
      const latest = sessionEntry.value
      return !!latest && latest.action === action && rowKey(latest.row) === rowKey(row)
    }
    try {
      const result = await lifecycle.submit({ kind: 'resume', scope: row }, current, eligible)
      if (result && action === 'attach') await refreshCommandControl(true)
      else if (result) openLifecycleResult(row, result, row.threadId)
    } catch (e) {
      if (sameSelection(row)) lifecycleError.value = (e as Error).message
    } finally {
      schedule()
    }
  }
  async function checkLifecycle() {
    const scope = selected.value
    if (!scope || lifecycleBusy.value) return
    lifecycleError.value = ''
    try {
      const results = await lifecycle.inspect(scope, () => sameSelection(scope) && lifecycleCurrent(scope))
      const confirmed = results.find((item) => item.state === 'confirmed')
      if (confirmed) openLifecycleResult(scope, confirmed, scope.threadId)
      else schedule()
    } catch (e) {
      if (sameSelection(scope)) lifecycleError.value = (e as Error).message
    }
  }

  return {
    lifecycleError,
    management,
    managementAction,
    managementNotice,
    managementError,
    managementNeedsReview,
    managementCopying,
    managedRow,
    managementActions,
    managementPending,
    quickActionAllowed,
    openQuickAction,
    openManagement,
    closeManagementAction,
    closeManagement,
    copyCurrentId,
    copyManaged,
    manageSession,
    checkManagement,
    directorySource,
    sessionEntry,
    lifecyclePending,
    enterSession,
    checkLifecycle,
  }
}
