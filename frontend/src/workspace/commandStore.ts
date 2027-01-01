import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { ApiError, definitelyNotSent } from '../api'
import type { Answer, GoalChange, Pending } from '../domain/session'
import {
  canDismissAsync,
  InteractionChanged,
  interactionIssue,
  sameAnswerRequest,
  UNKNOWN_INTERACTION,
  validContextVersion,
} from '../interactionWindows'
import type { CommandPort } from '../adapters/ports'
import type { LiveCollaboration } from '../liveTranscript'
import {
  operationBlocked,
  operationKey,
  previousWins,
  sameOperationId,
  type CommandControl,
  type CommandRecord,
  type SessionCommand,
} from '../domain/operation'
import { sessionRefKey as key, type IdentityContext, type SessionRef } from '../domain/scope'
import { useOperationJournal } from './operationJournal'
import { receiptKey, useReceiptChecks } from './receiptChecks'
import { planRequestKind, type PlanRequest } from './planMode'

type CommandSubject = Pick<SessionRef, 'target' | 'threadId'>
type ControlRead = { controller: AbortController; modeHint?: LiveCollaboration }

function modeDiffers(control: CommandControl | null, hint: LiveCollaboration) {
  const thread = control?.thread
  return (thread?.collaborationMode ?? null) !== hint.mode || (thread?.modeRevision ?? null) !== hint.revision
}

export type SubmissionPreview = {
  planUpdate?: PlanRequest
  submitted: (id: string, turn?: string | null) => void
  refused: (inputChanged?: boolean) => void
}
class MessageInputChanged extends Error {}
const PREFLIGHT_CHANGED = '连接或会话状态已变化，请重新操作。'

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

// Only a peer's still-submitting message can be queued behind. Locally
// unresolved operations, unknown receipts and non-message writes stay blocking.
function blocksSubmission(records: CommandRecord[], serial?: boolean) {
  return operationBlocked(
    serial ? records.filter((op) => op.action !== 'message' || op.state !== 'submitting') : records,
    null,
  )
}

function messageReady(control: CommandControl) {
  const t = control.thread
  if (!t.canSend) return false
  if (t.status === 'active') return !!t.activeTurnId
  if (t.blockingAttention ?? t.needsAttention) return false
  if (t.status === 'systemError') return t.activeTurnId === null
  return t.status === 'idle'
}

export function useCommands(
  adapter: CommandPort,
  identity: IdentityContext,
  selected: Ref<SessionRef | null>,
  archived: Ref<boolean>,
  writeReady: (signal?: AbortSignal) => boolean,
  identityCurrent: (signal: AbortSignal) => boolean,
  changed: (sent?: SessionRef) => void,
  updated: (record: CommandRecord, subject: SessionRef) => void,
  authorized?: (scope: SessionRef) => boolean,
  previewAnswer?: (scope: SessionRef, request: Pending, answer: Answer) => SubmissionPreview | undefined,
  unverified?: (scope: SessionRef) => void,
) {
  const control = ref<CommandControl | null>(null)
  // A transient control read must not overwrite a refusal that is still relevant.
  const commandError = ref('')
  const controlReadError = ref('')
  const error = computed({
    get: () => controlReadError.value || commandError.value,
    set(message: string) {
      controlReadError.value = ''
      commandError.value = message
    },
  })
  const submission = ref<{ kind: SessionCommand['kind'] | 'interaction' | 'goal'; scope: SessionRef } | null>(
    null,
  )
  const busy = computed(() => submission.value !== null)
  const sendingMessage = computed(() => submission.value?.kind === 'message' && same(submission.value.scope))
  const checking = ref(false)
  const journal = useOperationJournal(identity, 'command')
  const mayRead = authorized ?? same
  const checks = useReceiptChecks()
  let active = true
  let refusal: boolean | 'rebind' = false
  let read: ControlRead | undefined
  function remember(scope: SessionRef, id: string, action: string) {
    journal.remember([{ ...scope, id, action }])
    journal.record(scope, { id, state: 'submitting' })
  }
  function resolve(scope: CommandSubject, result: CommandRecord) {
    const origin = journal.pendingEntry(scope, result.id)
    if (journal.record(scope, result)) {
      checks.cancel(receiptKey(scope, result.id))
      if (
        origin &&
        selected.value?.target === scope.target &&
        selected.value.threadId === scope.threadId &&
        (!origin.epoch || origin.epoch === selected.value.epoch)
      ) {
        refusal = result.state === 'rejected'
        error.value = refusal ? '操作未执行。' : ''
      }
    }
    // Publish the journal's accepted state, including a lost receipt. A stale
    // read or an operation for a different action cannot settle a preview.
    if (origin?.epoch) {
      const current = journal.recorded(scope, origin.id)
      if (current) updated(current, { ...scope, epoch: origin.epoch })
    }
  }
  function checkLater(scope: SessionRef, id: string, failure?: unknown) {
    const eligible = () => active && writeReady() && mayRead(scope) && !!journal.pendingEntry(scope, id)
    if (!eligible()) return
    checks.start(
      receiptKey(scope, id),
      eligible,
      async (signal) => {
        const result = await adapter.readCommand(scope, id, signal)
        if (identityCurrent(signal) && eligible()) {
          resolve(scope, result)
          if (!journal.pendingFor(scope).length) changed()
        }
      },
      failure,
    )
  }
  function actual(scope: CommandSubject, record: CommandRecord) {
    const prior = journal.recorded(scope, record.id)
    return prior && previousWins(prior, record) ? prior : record
  }
  const pending = computed(() => (selected.value ? journal.pendingFor(selected.value) : []))
  const records = computed(() => {
    const scope = selected.value
    if (!scope) return []
    const rows = new Map<string, CommandRecord>(
      journal
        .recordedFor(scope)
        .reverse()
        .map((item) => [operationKey(item.id), item]),
    )
    for (const item of control.value?.operations ?? []) rows.set(operationKey(item.id), actual(scope, item))
    for (const item of pending.value)
      if (!rows.has(operationKey(item.id))) rows.set(operationKey(item.id), { id: item.id, state: 'unknown' })
    return [...rows.values()].reverse()
  })
  function reviewKnown(scope: CommandSubject, result: CommandRecord) {
    if (journal.knows(scope, result.id)) resolve(scope, result)
  }
  const blocked = computed(() => pending.value.length > 0 || operationBlocked(records.value, null))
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
    const signal = AbortSignal.timeout(15000)
    if (!same(scope) || !mayRead(scope) || !identityCurrent(signal) || !journal.knows(scope, id)) return
    try {
      const result = await adapter.readCommand(scope, id, signal)
      if (
        !same(scope) ||
        !mayRead(scope) ||
        !identityCurrent(signal) ||
        result.action !== 'message' ||
        !sameOperationId(id, result.id)
      )
        return
      reviewKnown(scope, result)
      const accepted = journal.recorded(scope, id)
      if (accepted?.action === 'message') updated(accepted, scope)
      void refresh()
    } catch (e) {
      if (same(scope)) error.value = (e as Error).message
    }
  }
  function syncMode(scope: SessionRef, hint: LiveCollaboration) {
    if (!same(scope)) return
    // A first load or a local write may already be verifying this exact
    // change. Check its response before publishing instead of cancelling it.
    if (read) read.modeHint = hint
    if ((!read || control.value) && modeDiffers(control.value, hint)) void refresh(!!read)
  }
  async function refresh(force = false): Promise<CommandControl | undefined> {
    const scope = selected.value
    if (!scope || archived.value || busy.value || (read && !force)) return
    read?.controller.abort()
    const ctl = new AbortController()
    const request: ControlRead = (read = { controller: ctl })
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(15000)])
    checking.value = true
    const entries = force ? [...pending.value] : []
    try {
      if (!identityCurrent(signal)) return
      const value = await adapter.readCommandControl(scope, signal)
      if (!same(scope) || signal.aborted) return
      const records = await Promise.all(
        entries.map(async (entry) => {
          try {
            return await adapter.readCommand(scope, entry.id, signal)
          } catch {
            return { id: entry.id, state: 'unknown' as const }
          }
        }),
      )
      if (!same(scope) || signal.aborted || !identityCurrent(signal)) return
      if (request.modeHint && modeDiffers(value, request.modeHint)) return refresh(true)
      for (const record of [...value.operations, ...records]) reviewKnown(scope, record)
      control.value = value
      controlReadError.value = ''
      if (!blocked.value && !refusal) error.value = ''
      return value
    } catch (e) {
      if (same(scope) && !ctl.signal.aborted) {
        control.value = null
        controlReadError.value = (e as Error).message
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
    if (!scope || journal.exceedsLimit() || !allowed(command)) {
      error.value = journal.exceedsLimit() ? '待核对操作过多。' : '会话状态已变化，请重新核对。'
      preview?.refused()
      return
    }
    read?.controller.abort()
    read = undefined
    checking.value = false
    submission.value = { kind: command.kind, scope }
    refusal = false
    error.value = ''
    // Revalidate the turn against a fresh authoritative read before issuing a single mutation.
    const timeout = AbortSignal.timeout(15000)
    const signal = lifetime ? AbortSignal.any([lifetime, timeout]) : timeout
    const revision = control.value?.targetRevision
    const mode = control.value?.thread.collaborationMode ?? null
    const modeChange = command.kind === 'settings' && 'collaborationMode' in command ? command : undefined
    let id: string | undefined
    let confirmed = false
    let revisionChanged = false
    try {
      if (!writeReady(signal)) throw new Error('连接或登录身份已变化。')
      const fresh = await adapter.readCommandControl(scope, signal)
      const t = fresh.thread
      const attached = fresh.permitted && t.attached
      // The next control read can take time. Suspend local previews immediately
      // if preflight itself invalidated this session's input binding.
      revisionChanged = fresh.targetRevision !== revision
      if (!attached || revisionChanged) unverified?.(scope)
      if (!same(scope) || !writeReady(signal) || revisionChanged) throw new Error(PREFLIGHT_CHANGED)
      // A peer may have ended the discussion. Never adopt another turn's
      // input version across a mode change, even if steering is supported.
      if (command.kind === 'message' && mode !== (t.collaborationMode ?? null))
        throw new MessageInputChanged('Plan 模式已变化，请核对后再发送。')
      if (preview?.planUpdate && preview.planUpdate !== planRequestKind(fresh))
        throw new MessageInputChanged('会话状态已变化，请核对后再更新计划。')
      // Only an ordinary send may follow a running turn at preflight. A
      // stale idle view must never silently start a new turn after a fast reply.
      if (
        command.kind === 'message' &&
        command.followCurrent &&
        fresh.serialMessages &&
        t.activeTurnId &&
        (!command.expectedTurnId || command.expectedTurnId === t.activeTurnId) &&
        fresh.inputVersion
      )
        command = { ...command, expectedTurnId: t.activeTurnId, inputVersion: fresh.inputVersion }
      if (
        command.kind === 'message' &&
        attached &&
        (command.expectedTurnId !== t.activeTurnId ||
          command.inputVersion !== (fresh.inputVersion ?? undefined))
      )
        throw new MessageInputChanged(
          command.inputVersion && !fresh.inputVersion
            ? '无法核对输入版本，请刷新后再发送。'
            : '该会话已有新输入或新一轮，请核对后再发送。',
        )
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
      if (!id) preview?.refused(e instanceof MessageInputChanged)
      else {
        resolve(scope, { id, state: definitelyNotSent(e) ? 'rejected' : 'unknown' })
        checkLater(scope, id, e)
      }
      if (same(scope)) {
        refusal =
          revisionChanged && command.kind === 'message' && selected.value === scope
            ? 'rebind'
            : !id || definitelyNotSent(e)
        error.value = id && journal.pendingEntry(scope, id) ? UNKNOWN_INTERACTION : (e as Error).message
      }
    } finally {
      if (active) {
        submission.value = null
        control.value = null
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
      if (!journal.pendingEntry(scope, operation)) return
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
    read?.controller.abort()
    read = undefined
    checking.value = false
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
      if (active && id && journal.pendingEntry(scope, id)) {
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
        control.value = null
        changed()
        void refresh()
      }
    }
  }
  watch([selected, archived], (_, [previous]) => {
    read?.controller.abort()
    read = undefined
    checking.value = false
    control.value = null
    // A catalog refresh after preflight can rebind the same session before
    // the user sees the refusal. Carry only the generic notice across once.
    refusal = refusal === 'rebind' && !!previous && same(previous)
    error.value = refusal ? PREFLIGHT_CHANGED : ''
    void refresh()
  })
  for (const entry of journal.pending.value) {
    const { target, threadId, epoch, id } = entry
    if (!epoch || !threadId) continue
    const scope = { target, epoch, threadId }
    const available = () => mayRead(scope) && writeReady()
    if (available()) checkLater(scope, id)
    else watch(available, () => checkLater(scope, id), { once: true })
  }
  onBeforeUnmount(() => {
    active = false
    read?.controller.abort()
  })
  return {
    control,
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
