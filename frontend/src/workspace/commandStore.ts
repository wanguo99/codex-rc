import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { ApiError } from '../api'
import type { Answer, Pending } from '../domain/session'
import type { CommandPort } from '../adapters/ports'
import {
  operationBlocked,
  type CommandControl,
  type CommandRecord,
  type SessionCommand,
} from '../domain/operation'
import { sessionKey, type IdentityContext, type SessionRef } from '../domain/scope'
import { useOperationJournal } from './operationJournal'

const key = (scope: SessionRef) => sessionKey(scope.target, scope.epoch, scope.threadId)
type CommandSubject = Pick<SessionRef, 'target' | 'threadId'>

export function requireCurrentInteraction(
  displayed: Pending,
  answer: Answer,
  pending: Pending[],
  messagePermitted: boolean,
  ready: boolean,
) {
  const request = pending.find((item) => item.key === displayed.key)
  if (
    !ready ||
    !request ||
    request.submitted ||
    request.responseDisabled ||
    JSON.stringify(request) !== JSON.stringify(displayed) ||
    (request.method === 'agentMessage/asyncQuestion' && !messagePermitted) ||
    (answer.choice !== undefined &&
      (!request.options.includes(answer.choice) ||
        (request.contextIncomplete && ['accept', 'acceptForSession'].includes(answer.choice))))
  )
    throw new Error('请求已处理或内容已变化，请重新核对。')
}

export function useCommands(
  adapter: CommandPort,
  identity: IdentityContext,
  selected: Ref<SessionRef | null>,
  archived: Ref<boolean>,
  writeReady: (signal?: AbortSignal) => boolean,
  identityCurrent: (signal: AbortSignal) => boolean,
  changed: () => void,
  resolved: (record: CommandRecord, subject: CommandSubject) => void,
) {
  const control = ref<CommandControl | null>(null)
  const error = ref('')
  const submission = ref<{ kind: SessionCommand['kind'] | 'interaction'; scope: SessionRef } | null>(null)
  const busy = computed(() => submission.value !== null)
  const sendingMessage = computed(() => submission.value?.kind === 'message' && same(submission.value.scope))
  const checking = ref(false)
  const journal = useOperationJournal(identity, 'command')
  let active = true
  let read: AbortController | undefined
  function remember(scope: SessionRef, id: string) {
    journal.remember([{ ...scope, id }])
    journal.record(scope, { id, state: 'submitting' })
  }
  function resolve(scope: CommandSubject, result: CommandRecord) {
    if (journal.record(scope, result)) resolved(result, scope)
  }
  const pending = computed(() => (selected.value ? journal.pendingFor(selected.value) : []))
  const records = computed(() => {
    const scope = selected.value
    if (!scope) return []
    const rows = new Map<string, CommandRecord>(
      journal
        .recordedFor(scope)
        .reverse()
        .map((item) => [item.id, item]),
    )
    for (const item of control.value?.operations ?? []) rows.set(item.id, item)
    for (const item of pending.value)
      if (!rows.has(item.id)) rows.set(item.id, { id: item.id, state: 'unknown' })
    return [...rows.values()].reverse()
  })
  function reviewKnown(scope: CommandSubject, result: CommandRecord) {
    if (journal.knows(scope, result.id)) resolve(scope, result)
  }
  const blocked = computed(
    () => pending.value.length > 0 || operationBlocked(control.value?.operations ?? [], null),
  )
  const thread = computed(() => control.value?.thread)
  const available = computed(
    () => writeReady() && !!control.value?.permitted && !archived.value && !busy.value && !blocked.value,
  )
  const canSend = computed(
    () =>
      available.value &&
      !!thread.value?.attached &&
      thread.value.canSend &&
      !thread.value.pendingUncertain &&
      !(thread.value.blockingAttention ?? thread.value.needsAttention) &&
      (thread.value.status === 'idle' || (thread.value.status === 'active' && !!thread.value.activeTurnId)),
  )
  const canInterrupt = computed(
    () =>
      available.value &&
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
  async function refresh(force = false) {
    const scope = selected.value
    if (!scope || archived.value || busy.value || (read && !force)) return
    read?.abort()
    const ctl = (read = new AbortController())
    const signal = AbortSignal.any([ctl.signal, AbortSignal.timeout(15000)])
    checking.value = true
    const entries = [...pending.value]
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
      if (!same(scope) || !identityCurrent(signal)) return
      for (const record of [...value.operations, ...records]) resolve(scope, record)
      control.value = value
      if (!blocked.value && (force || !error.value.includes('操作未执行'))) error.value = ''
    } catch (e) {
      if (same(scope) && !ctl.signal.aborted) {
        control.value = null
        error.value = (e as Error).message
      }
    } finally {
      if (read === ctl) {
        read = undefined
        checking.value = false
      }
    }
  }
  async function submit(
    command: SessionCommand,
    onSubmitted?: (id: string) => void,
    onRejected?: () => void,
  ) {
    const scope = selected.value
    if (!scope || journal.exceedsLimit() || !allowed(command)) return
    read?.abort()
    read = undefined
    checking.value = false
    submission.value = { kind: command.kind, scope }
    error.value = ''
    // Revalidate the turn against a fresh authoritative read before issuing a single mutation.
    const signal = AbortSignal.timeout(15000)
    let id: string | undefined
    let confirmed = false
    try {
      if (!writeReady(signal)) return
      const fresh = await adapter.readCommandControl(scope, signal)
      if (!same(scope) || !writeReady(signal)) throw new Error('连接或会话状态已变化，请重新操作。')
      const t = fresh.thread
      const settings = command.kind === 'settings' || command.kind === 'permissions'
      const common =
        (settings ? fresh.settingsPermitted : fresh.permitted) &&
        t.attached &&
        !t.pendingUncertain &&
        !operationBlocked(fresh.operations, null)
      const valid =
        common &&
        (command.kind === 'message'
          ? t.activeTurnId === command.expectedTurnId &&
            t.canSend &&
            !(t.blockingAttention ?? t.needsAttention) &&
            (t.status === 'idle' || (t.status === 'active' && !!t.activeTurnId))
          : command.kind === 'interrupt'
            ? t.activeTurnId === command.expectedTurnId && t.status === 'active'
            : settings && !t.needsAttention && ['idle', 'active'].includes(t.status))
      if (!valid) throw new Error('会话状态已变化，请刷新后重新操作。')
      const result = await adapter.submitCommand(scope, command, (operationId) => {
        id = operationId
        remember(scope, operationId)
        onSubmitted?.(operationId)
      })
      if (!active) return
      resolve(scope, result)
      confirmed = result.state === 'confirmed'
      if (result.state === 'rejected') onRejected?.()
      if (same(scope) && result.state !== 'confirmed')
        error.value = result.state === 'rejected' ? '操作未执行。' : '操作结果待核对。'
    } catch (e) {
      if (!active) return
      // Definite pre-operation or validation rejections may restore the original draft.
      if (id && e instanceof ApiError && [400, 401, 403, 404, 405, 413, 422, 429].includes(e.status)) {
        resolve(scope, { id, state: 'rejected' })
        onRejected?.()
      }
      if (same(scope))
        error.value =
          id && journal.pendingFor(scope).some((item) => item.id === id)
            ? '操作结果待核对，请勿重复提交。'
            : (e as Error).message
    } finally {
      if (active) {
        submission.value = null
        control.value = null
        changed()
        void refresh()
      }
    }
    return confirmed
  }
  async function inspectInteractions(
    scope: SessionRef,
    operations: CommandRecord[],
    signal: AbortSignal,
    stillCurrent: () => boolean,
  ) {
    const entries = journal
      .pendingFor(scope)
      .filter((item) => !operations.some((record) => record.id === item.id))
    const records = await Promise.all(
      entries.map(async (entry) => {
        try {
          return await adapter.readCommand(scope, entry.id, signal)
        } catch {
          return { id: entry.id, state: 'unknown' as const }
        }
      }),
    )
    if (!active || !identityCurrent(signal) || !stillCurrent()) throw new Error('交互请求作用域已变化。')
    for (const result of [...operations, ...records]) resolve(scope, result)
    return operationBlocked([...operations, ...records], null) || journal.pendingFor(scope).length > 0
  }
  async function respond(
    scope: SessionRef,
    displayed: Pending,
    answer: Answer,
    stillCurrent: () => boolean,
    uncertain: () => void,
  ) {
    if (!active || !writeReady() || busy.value || journal.exceedsLimit() || !stillCurrent())
      throw new Error('请先核对当前操作。')
    read?.abort()
    read = undefined
    checking.value = false
    submission.value = { kind: 'interaction', scope }
    let id: string | undefined
    try {
      const signal = AbortSignal.timeout(15000)
      const fresh = await adapter.readInteractions(scope, signal)
      if (await inspectInteractions(scope, fresh.operations, signal, stillCurrent))
        throw new Error('存在待核对操作。')
      requireCurrentInteraction(
        displayed,
        answer,
        fresh.pending,
        fresh.messagePermitted,
        writeReady(signal) && stillCurrent() && fresh.permitted && fresh.attached && !fresh.pendingUncertain,
      )
      const result = await adapter.submitInteraction(scope, displayed.key, answer, (operationId) => {
        id = operationId
        remember(scope, operationId)
      })
      if (active) resolve(scope, result)
      if (result.state === 'rejected') throw new Error('交互请求未执行。')
      return result
    } catch (e) {
      if (
        active &&
        id &&
        e instanceof ApiError &&
        [400, 401, 403, 404, 405, 413, 422, 429].includes(e.status)
      )
        resolve(scope, { id, state: 'rejected' })
      else if (active && id && journal.pendingFor(scope).some((item) => item.id === id)) uncertain()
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
  watch([selected, archived], () => {
    read?.abort()
    read = undefined
    checking.value = false
    control.value = null
    error.value = ''
    void refresh()
  })
  onBeforeUnmount(() => {
    active = false
    read?.abort()
  })
  return {
    control,
    error,
    busy,
    sendingMessage,
    checking,
    pending,
    records,
    blocked,
    canSend,
    canInterrupt,
    canSettings,
    refresh,
    operationHistory: journal.operationHistory,
    reviewKnown,
    submit,
    inspectInteractions,
    respond,
  }
}
