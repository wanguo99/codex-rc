import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { ApiError, definitelyNotSent } from '../../shared/requestFailure'
import type { Answer, GoalChange, Pending } from '../../domain/session'
import {
  canDismissAsync,
  InteractionChanged,
  interactionIssue,
  sameAnswerRequest,
  UNKNOWN_INTERACTION,
  validContextVersion,
} from '../../domain/interactionWindows'
import type { CommandPort } from '../../ports/commands'
import type { LiveCollaboration } from '../../domain/liveTranscript'
import {
  operationBlocked,
  sameOperationId,
  type CommandControl,
  type CommandRecord,
  type SessionCommand,
} from '../../domain/operation'
import {
  operationScopeChanged,
  sessionRefKey as key,
  type IdentityContext,
  type SessionRef,
} from '../../domain/scope'
import { useCommandReceipts, type CommandSubject } from './useCommandReceipts'
import type { PlanRequest } from '../../domain/planRequest'
import {
  blocksSubmission,
  messageReady,
  prepareMessage,
  MessageInputChanged,
} from '../../domain/commandPreflight'

const SCOPE_CHANGED = '连接或会话状态已变化，请重新操作。'

type ControlRead = {
  controller: AbortController
  modeHint?: LiveCollaboration
  catalogTurn?: string | null
  catalogCwd?: string
}

function modeDiffers(control: CommandControl | null, hint: LiveCollaboration) {
  const thread = control?.thread
  return (thread?.collaborationMode ?? null) !== hint.mode || (thread?.modeRevision ?? null) !== hint.revision
}

export type SubmissionPreview = {
  planUpdate?: PlanRequest
  retired?: () => boolean
  submitted: (id: string, turn?: string | null) => void
  refused: (inputChanged?: boolean) => void
}

export function requireCurrentInteraction(
  displayed: Pending,
  answer: Answer,
  pending: Pending[],
  messagePermitted: boolean,
  ready: boolean,
) {
  const request = pending.find((item) => item.key === displayed.key)
  const version = answer.dismiss ? 'dismissVersion' : 'contextVersion'
  const token = displayed[version]
  if (ready && request && request[version] !== token) throw new InteractionChanged()
  if (
    !ready ||
    !request ||
    !validContextVersion(token) ||
    (answer.dismiss ? !canDismissAsync(request) : !!interactionIssue(request)) ||
    request.submitted ||
    (request.method === 'agentMessage/asyncQuestion' && !messagePermitted)
  )
    throw new Error('请求已处理或内容已变化，请重新核对。')
  if (answer.dismiss !== undefined) {
    if (
      answer.dismiss !== true ||
      answer.answers !== undefined ||
      answer.choice !== undefined ||
      !canDismissAsync(displayed) ||
      displayed.submitted ||
      JSON.stringify(request.questions) !== JSON.stringify(displayed.questions)
    )
      throw new InteractionChanged()
  } else if (
    request.responseDisabled ||
    !sameAnswerRequest(request, displayed) ||
    (answer.choice === undefined
      ? !answer.answers || !request.questions?.length
      : !!answer.answers ||
        !request.options.includes(answer.choice) ||
        (request.contextIncomplete && ['accept', 'acceptForSession', 'acceptAlways'].includes(answer.choice)))
  )
    throw new Error('请求已处理或内容已变化，请重新核对。')
  return token
}

type CommandEditor = {
  previewAnswer?: (scope: SessionRef, request: Pending, answer: Answer) => SubmissionPreview | undefined
  unverified?: (scope: SessionRef, denied?: boolean) => void
  unknownMessage?: (scope: SessionRef, id: string) => { readonly reviewed?: boolean } | undefined
  held?: Readonly<Ref<boolean>>
}

export function useCommands(
  adapter: CommandPort,
  identity: IdentityContext,
  selected: Ref<SessionRef | null>,
  archived: Ref<boolean>,
  writeReady: (signal?: AbortSignal) => boolean,
  identityCurrent: (signal: AbortSignal) => boolean,
  changed: (sent?: SessionRef) => void,
  updated: (record: CommandRecord, subject: CommandSubject & { epoch?: string }) => void,
  authorized?: (scope: SessionRef) => boolean,
  { previewAnswer, unverified, unknownMessage, held }: CommandEditor = {},
) {
  const control = ref<CommandControl | null>(null)
  function invalidateControl() {
    control.value = null
  }
  const submission = ref<{ kind: SessionCommand['kind'] | 'interaction' | 'goal'; scope: SessionRef } | null>(
    null,
  )
  const busy = computed(() => submission.value !== null)
  const sendingMessage = computed(() => submission.value?.kind === 'message' && same(submission.value.scope))
  const checking = ref(false)
  const mayRead = authorized ?? same
  let active = true
  let read: ControlRead | undefined
  let preflight: AbortController | undefined
  // Selection changes retire reads only. Once dispatched the command
  // remains in its original journal, independent of the visible editor.
  function cancelReads() {
    read?.controller.abort()
    read = undefined
    checking.value = false
    preflight?.abort(new Error(SCOPE_CHANGED))
  }
  const {
    journal,
    error: operationError,
    refusal,
    remember,
    resolve,
    checkLater,
    actual,
    pending,
    records,
    reviewKnown,
    blocked,
  } = useCommandReceipts(
    adapter,
    identity,
    selected,
    control,
    (scope) => active && writeReady() && mayRead(scope),
    identityCurrent,
    changed,
    updated,
  )
  // A failed control read temporarily covers the operation's own result.
  // Its recovery can leave that operation unresolved or explicitly refused.
  const controlError = ref('')
  const error = computed({
    get: () => controlError.value || operationError.value,
    set(message: string) {
      controlError.value = ''
      operationError.value = message
    },
  })
  const thread = computed(() => control.value?.thread)
  const available = computed(
    () => writeReady() && !!control.value?.permitted && !archived.value && !busy.value,
  )
  const canSend = computed(
    () =>
      available.value &&
      !pending.value.length &&
      !blocksSubmission(records.value, control.value?.serialMessages) &&
      !!control.value?.thread.attached &&
      !control.value.thread.pendingUncertain &&
      messageReady(control.value),
  )
  const canInterrupt = computed(
    () =>
      available.value &&
      !blocked.value &&
      !!thread.value?.attached &&
      !thread.value.pendingUncertain &&
      thread.value.status === 'active' &&
      !!thread.value.activeTurnId,
  )
  const canSettings = computed(
    () =>
      writeReady() &&
      !!control.value?.settingsPermitted &&
      !archived.value &&
      !busy.value &&
      !blocked.value &&
      !!thread.value?.attached &&
      !thread.value.pendingUncertain &&
      !thread.value.needsAttention &&
      ['idle', 'active'].includes(thread.value.status),
  )
  function allowed(command: SessionCommand) {
    return command.kind === 'message'
      ? canSend.value
      : command.kind === 'interrupt'
        ? canInterrupt.value
        : canSettings.value
  }
  function same(scope: SessionRef) {
    return active && !!selected.value && key(selected.value) === key(scope) && !archived.value
  }
  async function checkMessage(scope: SessionRef, id: string) {
    const selection = selected.value
    const original = unknownMessage?.(scope, id)
    const current = () =>
      selected.value === selection &&
      same(scope) &&
      mayRead(scope) &&
      (!unknownMessage || (!!original && unknownMessage(scope, id) === original)) &&
      (journal.knows(scope, id) || original?.reviewed)
    const signal = AbortSignal.timeout(15000)
    if (!current() || !identityCurrent(signal)) return
    try {
      const result = await adapter.readCommand(scope, id, signal)
      signal.throwIfAborted()
      if (
        !current() ||
        !identityCurrent(signal) ||
        result.action !== 'message' ||
        !sameOperationId(id, result.id)
      )
        return
      if (journal.knows(scope, id)) {
        reviewKnown(scope, result)
        const accepted = journal.recordedFor(scope).find((item) => sameOperationId(item.id, id))
        if (accepted?.action === 'message') updated(accepted, scope)
      } else if (result.state === 'confirmed' || result.state === 'rejected') {
        // A reviewed bubble can outlive the bounded recent list. Only a
        // final receipt can supersede it. Do not recreate a pending write.
        updated(result, scope)
      }
      void refresh()
    } catch (e) {
      if (current() && identityCurrent(new AbortController().signal)) error.value = (e as Error).message
    }
  }
  function syncMode(scope: SessionRef, hint: LiveCollaboration) {
    if (!same(scope)) return
    // A first load or a local write may already be verifying this exact
    // change. Check its response before publishing instead of cancelling it.
    if (read) read.modeHint = hint
    if ((!read || control.value) && modeDiffers(control.value, hint)) void refresh(!!read)
  }
  async function refresh(
    force = false,
    catalogTurn?: string | null,
    catalogCwd?: string,
  ): Promise<CommandControl | undefined> {
    const scope = selected.value
    if (!scope || archived.value || busy.value) return
    if (read && !force) {
      // Only a directory that arrived during this GET can supersede it.
      // A null turn is a real transition to idle. Never adopt the hint as control.
      if (catalogTurn !== undefined) read.catalogTurn = catalogTurn
      if (catalogCwd !== undefined) read.catalogCwd = catalogCwd
      return
    }
    read?.controller.abort()
    const ctl = new AbortController()
    const request: ControlRead = (read = { controller: ctl })
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(15000)])
    const current = () =>
      selected.value === scope && same(scope) && !signal.aborted && identityCurrent(signal)
    checking.value = true
    const entries = force ? [...pending.value] : []
    try {
      if (!identityCurrent(signal)) return
      const value = await adapter.readCommandControl(scope, signal)
      if (!current()) return
      const records = await Promise.all(
        entries.map(async (entry) => {
          try {
            return await adapter.readCommand(scope, entry.id, signal)
          } catch {
            return { id: entry.id, state: 'unknown' as const }
          }
        }),
      )
      if (!current()) return
      if (
        (request.modeHint && modeDiffers(value, request.modeHint)) ||
        (request.catalogTurn !== undefined && request.catalogTurn !== value.thread.activeTurnId) ||
        (request.catalogCwd !== undefined && request.catalogCwd !== value.thread.cwd)
      )
        return refresh(true)
      for (const record of [...value.operations, ...records]) reviewKnown(scope, record)
      control.value = value
      controlError.value = ''
      if (!blocked.value && !refusal.value) error.value = ''
      return value
    } catch (e) {
      if (selected.value === scope && same(scope) && !ctl.signal.aborted) {
        invalidateControl()
        controlError.value = (e as Error).message
      }
    } finally {
      if (read === request) {
        read = undefined
        checking.value = false
      }
    }
  }
  async function submit(command: SessionCommand, preview?: SubmissionPreview, lifetime?: AbortSignal) {
    const scope = selected.value
    if (!active || !scope || journal.exceedsLimit() || !allowed(command)) {
      error.value = journal.exceedsLimit() ? '待核对操作过多。' : '会话状态已变化，请重新核对。'
      preview?.refused()
      return
    }
    cancelReads()
    submission.value = { kind: command.kind, scope }
    refusal.value = false
    error.value = ''
    // Revalidate the turn against a fresh authoritative read before issuing a single mutation.
    const preparing = (preflight = new AbortController())
    const timeout = AbortSignal.timeout(15000)
    const signal = AbortSignal.any(
      lifetime ? [preparing.signal, timeout, lifetime] : [preparing.signal, timeout],
    )
    const revision = control.value?.targetRevision
    const mode = control.value?.thread.collaborationMode ?? null
    const modeChange = command.kind === 'settings' && 'collaborationMode' in command ? command : undefined
    let id: string | undefined
    let fresh: CommandControl | undefined
    let confirmed = false
    try {
      if (signal.aborted || !writeReady(signal)) throw operationScopeChanged()
      fresh = await adapter.readCommandControl(scope, signal)
      // Reopening the same ID starts a new editor. Discarded local inputs
      // must not survive a slow read, even when the connection is unchanged.
      if (
        !same(scope) ||
        signal.aborted ||
        selected.value !== scope ||
        preview?.retired?.() ||
        !writeReady(signal) ||
        fresh.targetRevision !== revision
      )
        throw new Error(SCOPE_CHANGED)
      const t = fresh.thread
      if (command.kind === 'message') command = prepareMessage(command, fresh, mode, preview?.planUpdate)
      const settings = command.kind === 'settings' || command.kind === 'permissions'
      const common =
        (settings ? fresh.settingsPermitted : fresh.permitted) &&
        t.attached &&
        !t.pendingUncertain &&
        !blocksSubmission(
          fresh.operations.map((item) => actual(scope, item)),
          command.kind === 'message' && command.followCurrent && fresh.serialMessages,
        )
      const valid =
        common &&
        (command.kind === 'message'
          ? t.activeTurnId === command.expectedTurnId && messageReady(fresh)
          : command.kind === 'interrupt'
            ? t.activeTurnId === command.expectedTurnId && t.status === 'active'
            : settings && !t.needsAttention && ['idle', 'active'].includes(t.status))
      if (!valid) throw new Error('会话状态已变化，请刷新后重新操作。')
      if (modeChange) {
        if (
          t.status !== 'idle' ||
          t.activeTurnId ||
          t.pendingCount ||
          t.flags.length ||
          modeChange.expectedModeRevision !== t.modeRevision ||
          modeChange.collaborationMode === t.collaborationMode ||
          (modeChange.expectedProposalRevision &&
            (t.proposalPending || modeChange.expectedProposalRevision !== t.proposalRevision))
        )
          throw new Error('会话模式或方案已变化，请重新核对。')
        const current = await adapter.readCollaboration(scope, signal)
        if (!current.supported) throw new Error('当前 Codex 暂不支持切换 Plan 模式。')
        if (
          signal.aborted ||
          !same(scope) ||
          !writeReady(signal) ||
          current.mode !== t.collaborationMode ||
          current.revision !== modeChange.expectedModeRevision
        )
          throw new Error('会话模式已变化，请重新核对。')
      }
      preflight = undefined
      const result = await adapter.submitCommand(scope, command, (operationId) => {
        id = operationId
        remember(scope, operationId, command.kind)
        preview?.submitted(operationId, t.activeTurnId)
      })
      if (!active) return
      resolve(scope, result)
      checkLater(scope, result.id)
      confirmed = result.state === 'confirmed'
      if (same(scope) && result.state !== 'confirmed') {
        if (modeChange && result.state === 'rejected')
          error.value = '未切换模式，请核对是否有活跃目标或待处理的交互。'
        else error.value = result.state === 'rejected' ? '操作未执行。' : '操作结果待核对。'
      }
    } catch (e) {
      if (!active) return
      if (!id) {
        // The next control read can stall. Suspend local previews as soon
        // as this editor loses verification, even if a refresh is starting.
        if (
          !preparing.signal.aborted &&
          selected.value === scope &&
          (!fresh?.permitted || !fresh.thread.attached || fresh.targetRevision !== revision)
        )
          unverified?.(scope, fresh?.targetDenied)
        preview?.refused(e instanceof MessageInputChanged)
      } else {
        resolve(scope, { id, state: definitelyNotSent(e) ? 'rejected' : 'unknown' })
        checkLater(scope, id, e)
      }
      refusal.value = !id || definitelyNotSent(e)
      if (same(scope))
        error.value =
          id && journal.pendingFor(scope).some((item) => item.id === id)
            ? UNKNOWN_INTERACTION
            : (e as Error).message
    } finally {
      preflight = undefined
      if (active) {
        submission.value = null
        invalidateControl()
        if (modeChange) {
          // Confirm this selection without refreshing all rows or the conversation.
          await refresh(true)
        } else {
          changed(confirmed && command.kind === 'message' ? scope : undefined)
          void refresh()
        }
      }
    }
    return confirmed
  }
  // Once dispatched, the receipt belongs to the session journal even when
  // the goal sheet closes. Only the operation locator survives a reload.
  async function changeGoal(
    scope: SessionRef,
    change: GoalChange,
    onId: (id: string) => void,
    dialog: AbortSignal,
  ) {
    if (
      dialog.aborted ||
      !same(scope) ||
      !mayRead(scope) ||
      !writeReady() ||
      busy.value ||
      blocked.value ||
      journal.exceedsLimit()
    )
      throw new Error('会话状态已变化，请先核对操作记录。')
    submission.value = { kind: 'goal', scope }
    let id: string | undefined
    // One receipt reader at a time. The open sheet offers a manual check.
    // Transfer unresolved receipts to the existing bounded reader on close.
    function track(operation: string, failure?: unknown) {
      if (!journal.pendingFor(scope).some((item) => sameOperationId(item.id, operation))) return
      const resume = () => checkLater(scope, operation, failure)
      if (dialog.aborted) resume()
      else dialog.addEventListener('abort', resume, { once: true })
    }
    try {
      const result = await adapter.changeGoal(scope, change, (operationId) => {
        id = operationId
        remember(scope, operationId, 'goal')
        onId(operationId)
      })
      if (active) {
        resolve(scope, result)
        track(result.id)
      }
      return result
    } catch (e) {
      if (active && id) {
        resolve(scope, { id, state: definitelyNotSent(e) ? 'rejected' : 'unknown' })
        track(id, e)
      }
      throw e
    } finally {
      submission.value = null
      if (active) void refresh()
    }
  }
  async function inspectInteractions(
    scope: SessionRef,
    operations: CommandRecord[],
    signal: AbortSignal,
    stillCurrent: () => boolean,
  ) {
    if (!active || !identityCurrent(signal) || !stillCurrent()) throw new Error('交互请求作用域已变化。')
    for (const result of operations) reviewKnown(scope, result)
    return (
      operationBlocked(
        operations.map((item) => actual(scope, item)),
        null,
      ) || journal.pendingFor(scope).length > 0
    )
  }
  async function respond(
    scope: SessionRef,
    displayed: Pending,
    answer: Answer,
    stillCurrent: () => boolean,
    uncertain: (id: string) => void,
  ) {
    if (!active || !writeReady() || busy.value || journal.exceedsLimit() || !stillCurrent())
      throw new Error('请先核对当前操作。')
    cancelReads()
    submission.value = { kind: 'interaction', scope }
    let id: string | undefined
    let preview: SubmissionPreview | undefined
    try {
      if (!answer.dismiss) preview = previewAnswer?.(scope, displayed, answer)
      const signal = AbortSignal.timeout(15000)
      const fresh = await adapter.readInteractions(scope, signal)
      if (await inspectInteractions(scope, fresh.operations, signal, stillCurrent))
        throw new Error('存在待核对操作。')
      const contextVersion = requireCurrentInteraction(
        displayed,
        answer,
        fresh.pending,
        fresh.messagePermitted,
        writeReady(signal) && stillCurrent() && fresh.permitted && fresh.attached && !fresh.pendingUncertain,
      )
      const result = await adapter.submitInteraction(
        scope,
        displayed.key,
        answer.dismiss ? { dismiss: true, contextVersion } : { ...answer, contextVersion },
        (operationId) => {
          id = operationId
          remember(scope, operationId, 'interaction')
          preview?.submitted(operationId)
        },
      )
      if (active) {
        resolve(scope, result)
        checkLater(scope, result.id)
      }
      if (result.state === 'rejected') throw new Error('交互请求未执行。')
      return result
    } catch (e) {
      if (active && !id) preview?.refused()
      if (active && id && journal.pendingFor(scope).some((item) => item.id === id)) {
        if (definitelyNotSent(e)) resolve(scope, { id, state: 'rejected' })
        else {
          resolve(scope, { id, state: 'unknown' })
          checkLater(scope, id, e)
          uncertain(id)
          throw new Error(UNKNOWN_INTERACTION)
        }
      }
      if (
        e instanceof ApiError &&
        e.code === 'INTERACTION_CHANGED' &&
        e.phase === 'before_dispatch' &&
        e.status === 409
      )
        throw new InteractionChanged()
      throw e
    } finally {
      if (active) {
        submission.value = null
        invalidateControl()
        changed()
        void refresh()
      }
    }
  }
  // A held locator keeps no write authority. Stop the preflight in the
  // invalidating tick, even if the replacement reuses the same thread ID.
  let heldScope: SessionRef | null = null
  if (held)
    watch(
      held,
      (value) => {
        if (value) {
          if (preflight && !preflight.signal.aborted) {
            preflight.abort(new Error(SCOPE_CHANGED))
            error.value = SCOPE_CHANGED
            refusal.value = true
          }
          invalidateControl()
        }
      },
      { flush: 'sync' },
    )
  watch([selected, archived, () => held?.value], ([, , holding], [previous]) => {
    // An ordinary control GET can finish without a selection. Its result
    // cannot authorize a replacement, and reselecting aborts it as usual.
    if (!holding) cancelReads()
    invalidateControl()
    // A configuration refresh immediately rebinds the same row. Retain the
    // neutral preflight warning only, never target errors or a previous epoch.
    const prior = previous ?? heldScope
    heldScope = holding ? prior : null
    if (error.value !== SCOPE_CHANGED || !prior || (!heldScope && !same(prior))) {
      error.value = ''
      refusal.value = false
    }
    void refresh()
  })
  onBeforeUnmount(() => {
    active = false
    cancelReads()
  })
  return {
    control,
    invalidateControl,
    error,
    busy,
    sendingMessage,
    checking,
    pending,
    pendingOperations: journal.pending,
    records,
    blocked,
    canSend,
    canInterrupt,
    canSettings,
    refresh,
    syncMode,
    operationHistory: journal.operationHistory,
    reviewKnown,
    checkMessage,
    submit,
    changeGoal,
    inspectInteractions,
    respond,
  }
}
