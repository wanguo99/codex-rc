import { computed, nextTick, ref, shallowRef, watch, type Ref } from 'vue'
import type { ModelChoice } from '../domain/usage'
import type { LifecyclePort } from '../adapters/ports'
import {
  lifecycleEligible,
  type DirectorySelection,
  type LifecycleAction,
  type MenuLifecycleAction,
  type QuickLifecycleAction,
  type LifecycleCommand,
  type LifecycleRecord,
} from '../domain/lifecycle'
import { confirmedCreation, type CommandControl } from '../domain/operation'
import type { EnvironmentScope, SessionRef } from '../domain/scope'
import { terminalResumeCommand } from '../terminalResume'
import { copyText } from '../clipboard'
import { PriorLifecycleOperationError, type useLifecycle } from './lifecycleStore'
import { rowKey, type SessionRowRef as Row } from '../features/catalog'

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
  readResumeEndpoint: LifecyclePort['readResumeEndpoint']
  readCreationModels: LifecyclePort['readCreationModels']
  applyModel: (settings: ModelChoice) => Promise<boolean | undefined>
  notSent: (error: unknown) => boolean
  readDirectories: LifecyclePort['readDirectories']
  createDirectory: LifecyclePort['createDirectory']
  browseDirectories: LifecyclePort['browseDirectories']
  createTargets: Readonly<Ref<(EnvironmentScope & { label: string })[]>>
  selectedEnvironment: Readonly<Ref<string>>
  applyLifecycleResult: (scope: SessionRef, action: LifecycleAction) => void
  openLifecycleResult: (scope: EnvironmentScope, result: LifecycleRecord, threadId?: string) => void
  sameSelection: (scope: SessionRef) => boolean
  control: Readonly<Ref<CommandControl | null>>
  refreshCommandControl: (force: boolean) => Promise<void>
  schedule: () => void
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
    readResumeEndpoint,
    readDirectories,
    createDirectory,
    browseDirectories,
    createTargets,
    selectedEnvironment,
    applyLifecycleResult,
    openLifecycleResult,
    sameSelection,
    control,
    refreshCommandControl,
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
  function guardedDirectoryRequest<Query, Page>(
    read: (scope: EnvironmentScope, query: Query, signal: AbortSignal) => Promise<Page>,
  ) {
    return async (scope: EnvironmentScope, query: Query, signal: AbortSignal) => {
      const current = () => !signal.aborted && lifecycleCurrent(scope) && identityCurrent(signal)
      if (!current()) throw new Error('连接或登录身份已变化。')
      const page = await read(scope, query, signal)
      if (!current()) throw new Error('连接或登录身份已变化。')
      return page
    }
  }
  const directorySource = computed(() => ({
    targets: createTargets.value,
    initialTarget: selectedEnvironment.value || selected.value?.target || '',
    async models(scope: EnvironmentScope, signal: AbortSignal) {
      const result = await options.readCreationModels(scope, signal)
      if (signal.aborted || !lifecycleCurrent(scope) || !identityCurrent(signal))
        throw new Error('连接或登录身份已变化。')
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
      if (!result?.resourceId) return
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
      if (confirmed) openLifecycleResult(scope, confirmed)
    },
  }))
  // A passive catalogue can still list a running thread while the workbench
  // is verifying it again. That read-only result is not an invitation to resume.
  const sessionSyncing = computed(() => {
    const row = current.value
    const snapshot = control.value
    return (
      !archived.value &&
      row?.loaded === true &&
      snapshot?.thread.attached === false &&
      (snapshot.attachmentPending || row.thread.attached)
    )
  })
  // Either projection may arrive first. Only a fresh unloaded catalogue row
  // can offer manual recovery while the old control snapshot is retiring.
  const releaseNote = computed(() => {
    const row = current.value
    if (archived.value || !row || row.loaded === false) return ''
    const thread = row.thread.planReleasePending ? row.thread : control.value?.thread
    return thread?.planReleasePending ? thread.attachNote || '等待 Codex 卸载，随后请手动恢复会话。' : ''
  })
  const sessionEntry = computed(() => {
    const row = current.value
    if (!row || archived.value || releaseNote.value || sessionSyncing.value || !lifecycleCurrent(row))
      return null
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
      const confirmed = results.find((item) => item.action === 'resume' && item.state === 'confirmed')
      if (confirmed) openLifecycleResult(scope, confirmed, scope.threadId)
      else schedule()
    } catch (e) {
      if (sameSelection(scope)) lifecycleError.value = (e as Error).message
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
    directorySource,
    sessionEntry,
    sessionSyncing,
    releaseNote,
    lifecyclePending,
    enterSession,
    checkLifecycle,
  }
}
