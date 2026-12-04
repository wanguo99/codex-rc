import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { ApiError } from '../api'
import type { Answer, Pending } from '../domain/session'
import type { CommandPort } from '../adapters/ports'
import {
  operationBlocked,
  type CommandControl,
  type CommandRecord,
  type OperationHistoryItem,
  type SessionCommand,
} from '../domain/operation'
import { sessionKey, type IdentityContext, type SessionRef } from '../domain/scope'

const key = (scope: SessionRef) => sessionKey(scope.target, scope.epoch, scope.threadId)
const recordKey = (scope: Pick<SessionRef, 'target' | 'threadId'>) =>
  JSON.stringify([scope.target, scope.threadId])
type CommandSubject = Pick<SessionRef, 'target' | 'threadId'>
type Unresolved = { target: string; threadId: string; id: string }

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
  verified: (signal: AbortSignal) => Promise<boolean>,
  changed: () => void,
  resolved: (record: CommandRecord, subject: CommandSubject) => void,
) {
  const control = ref<CommandControl | null>(null)
  const error = ref('')
  const busy = ref(false)
  const checking = ref(false)
  const storageKey =
    'codex-rc.unified.operations.' +
    JSON.stringify([identity.mode, identity.principalId, identity.workspaceId, identity.deviceId])
  const unresolved = ref<Unresolved[]>([])
  const history = ref<(CommandRecord & { target: string; threadId: string })[]>([])
  function record(scope: Pick<SessionRef, 'target' | 'threadId'>, item: CommandRecord) {
    history.value = [
      ...history.value.filter((old) => old.id !== item.id || recordKey(old) !== recordKey(scope)),
      { ...item, target: scope.target, threadId: scope.threadId },
    ].slice(-100)
  }
  let active = true
  let read: AbortController | undefined
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey) || '[]')
    if (Array.isArray(saved))
      unresolved.value = saved
        .slice(0, 100)
        .filter(
          (item) =>
            item &&
            typeof item.target === 'string' &&
            typeof item.threadId === 'string' &&
            typeof item.id === 'string',
        )
  } catch {
    /* memory fallback */
  }
  function persist() {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(unresolved.value))
    } catch {
      /* memory fallback */
    }
  }
  function remember(scope: SessionRef, id: string) {
    record(scope, { id, state: 'submitting' })
    if (!unresolved.value.some((item) => item.id === id && recordKey(item) === recordKey(scope))) {
      unresolved.value.push({ target: scope.target, threadId: scope.threadId, id })
      persist()
    }
  }
  function resolve(scope: Pick<SessionRef, 'target' | 'threadId'>, result: CommandRecord) {
    record(scope, result)
    if (
      result.state !== 'confirmed' &&
      result.state !== 'rejected' &&
      !(result.state === 'unknown' && result.reviewed)
    )
      return
    unresolved.value = unresolved.value.filter(
      (item) => !(item.id === result.id && item.target === scope.target && item.threadId === scope.threadId),
    )
    persist()
    resolved(result, scope)
  }
  const pending = computed(() =>
    selected.value
      ? unresolved.value.filter(
          (item) => item.target === selected.value?.target && item.threadId === selected.value?.threadId,
        )
      : [],
  )
  const records = computed(() => {
    const scope = selected.value
    if (!scope) return []
    const rows = new Map(
      history.value
        .filter((item) => item.target === scope.target && item.threadId === scope.threadId)
        .map((item) => [item.id, item as CommandRecord]),
    )
    for (const item of control.value?.operations ?? []) rows.set(item.id, item)
    for (const item of pending.value)
      if (!rows.has(item.id)) rows.set(item.id, { id: item.id, state: 'unknown' })
    return [...rows.values()].reverse()
  })
  function operationHistory(target: string, threadId?: string): OperationHistoryItem[] {
    const items = new Map<string, OperationHistoryItem>()
    for (const item of history.value) {
      if (item.target === target && (!threadId || item.threadId === threadId))
        items.set(JSON.stringify([item.threadId, item.id]), item)
    }
    for (const entry of unresolved.value) {
      const key = JSON.stringify([entry.threadId, entry.id])
      if (entry.target === target && (!threadId || entry.threadId === threadId) && !items.has(key))
        items.set(key, { ...entry, state: 'unknown' })
    }
    return [...items.values()]
  }
  function reviewKnown(scope: Pick<SessionRef, 'target' | 'threadId'>, result: CommandRecord) {
    if (
      history.value.some((item) => item.id === result.id && recordKey(item) === recordKey(scope)) ||
      unresolved.value.some((item) => item.id === result.id && recordKey(item) === recordKey(scope))
    )
      resolve(scope, result)
  }
  const blocked = computed(
    () => pending.value.length > 0 || operationBlocked(control.value?.operations ?? [], null),
  )
  const thread = computed(() => control.value?.thread)
  const available = computed(
    () => !!control.value?.permitted && !archived.value && !busy.value && !blocked.value,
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
  const canQueue = computed(
    () => available.value && !!thread.value?.attached && !thread.value.pendingUncertain,
  )
  const canSettings = computed(
    () =>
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
        : command.kind === 'settings' || command.kind === 'permissions'
          ? canSettings.value
          : canQueue.value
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
      if (!same(scope) || signal.aborted || !(await verified(signal)) || !same(scope)) return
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
    if (!scope || unresolved.value.length >= 100 || !allowed(command)) return
    read?.abort()
    read = undefined
    checking.value = false
    busy.value = true
    error.value = ''
    // Revalidate the turn against a fresh authoritative read before issuing a single mutation.
    const signal = AbortSignal.timeout(15000)
    let id: string | undefined
    let confirmed = false
    try {
      const fresh = await adapter.readCommandControl(scope, signal)
      if (!same(scope) || !(await verified(signal)) || !same(scope)) return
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
            : command.kind === 'queue_start'
              ? t.status === 'idle' && !t.needsAttention
              : settings
                ? !t.needsAttention && ['idle', 'active'].includes(t.status)
                : true)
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
          id && unresolved.value.some((item) => item.id === id)
            ? '操作结果待核对，请勿重复提交。'
            : (e as Error).message
    } finally {
      if (active) {
        busy.value = false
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
    const entries = unresolved.value.filter(
      (item) => item.target === scope.target && item.threadId === scope.threadId,
    )
    const records = await Promise.all(
      entries.map(async (entry) => {
        try {
          return await adapter.readCommand(scope, entry.id, signal)
        } catch {
          return { id: entry.id, state: 'unknown' as const }
        }
      }),
    )
    if (!active || signal.aborted || !stillCurrent() || !(await verified(signal)) || !stillCurrent())
      throw new Error('交互请求作用域已变化。')
    for (const result of [...operations, ...records]) resolve(scope, result)
    return (
      operationBlocked([...operations, ...records], null) ||
      unresolved.value.some((item) => item.target === scope.target && item.threadId === scope.threadId)
    )
  }
  async function respond(scope: SessionRef, displayed: Pending, answer: Answer, stillCurrent: () => boolean) {
    if (!active || busy.value || unresolved.value.length >= 100 || !stillCurrent())
      throw new Error('请先核对当前操作。')
    read?.abort()
    read = undefined
    checking.value = false
    busy.value = true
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
        stillCurrent() && fresh.permitted && fresh.attached && !fresh.pendingUncertain,
      )
      const result = await adapter.submitInteraction(scope, displayed.key, answer, (operationId) => {
        id = operationId
        remember(scope, operationId)
      })
      if (active) resolve(scope, result)
      if (result.state === 'rejected') throw new Error('交互请求未执行。')
    } catch (e) {
      if (
        active &&
        id &&
        e instanceof ApiError &&
        [400, 401, 403, 404, 405, 413, 422, 429].includes(e.status)
      )
        resolve(scope, { id, state: 'rejected' })
      throw e
    } finally {
      if (active) {
        busy.value = false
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
    checking,
    pending,
    records,
    blocked,
    canSend,
    canInterrupt,
    canQueue,
    canSettings,
    refresh,
    operationHistory,
    reviewKnown,
    submit,
    inspectInteractions,
    respond,
  }
}
