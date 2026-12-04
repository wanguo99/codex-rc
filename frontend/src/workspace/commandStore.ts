import { computed, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { ApiError } from '../api'
import type { WorkspaceReader } from '../adapters/ports'
import {
  operationBlocked,
  type CommandControl,
  type CommandRecord,
  type SessionCommand,
} from '../domain/operation'
import { sessionKey, type IdentityContext, type SessionRef } from '../domain/scope'

const key = (scope: SessionRef) => sessionKey(scope.target, scope.epoch, scope.threadId)
const recordKey = (scope: Pick<SessionRef, 'target' | 'threadId'>) =>
  JSON.stringify([scope.target, scope.threadId])
type Unresolved = { target: string; threadId: string; id: string }

export function useCommands(
  adapter: WorkspaceReader,
  identity: IdentityContext,
  selected: Ref<SessionRef | null>,
  archived: Ref<boolean>,
  verified: (signal: AbortSignal) => Promise<boolean>,
  changed: () => void,
  resolved: (record: CommandRecord) => void,
) {
  const control = ref<CommandControl | null>(null)
  const error = ref('')
  const busy = ref(false)
  const checking = ref(false)
  const storageKey =
    'codex-rc.unified.operations.' +
    JSON.stringify([identity.mode, identity.principalId, identity.workspaceId, identity.deviceId])
  const unresolved = ref<Unresolved[]>([])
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
    if (!unresolved.value.some((item) => item.id === id && recordKey(item) === recordKey(scope))) {
      unresolved.value.push({ target: scope.target, threadId: scope.threadId, id })
      persist()
    }
  }
  function resolve(scope: SessionRef, record: CommandRecord) {
    if (
      record.state !== 'confirmed' &&
      record.state !== 'rejected' &&
      !(record.state === 'unknown' && record.reviewed)
    )
      return
    unresolved.value = unresolved.value.filter(
      (item) => !(item.id === record.id && item.target === scope.target && item.threadId === scope.threadId),
    )
    persist()
    resolved(record)
  }
  const pending = computed(() =>
    selected.value
      ? unresolved.value.filter(
          (item) => item.target === selected.value?.target && item.threadId === selected.value?.threadId,
        )
      : [],
  )
  const blocked = computed(
    () => pending.value.length > 0 || operationBlocked(control.value?.operations ?? [], null),
  )
  const thread = computed(() => control.value?.thread)
  const available = computed(
    () => !!control.value?.permitted && !archived.value && !busy.value && !checking.value && !blocked.value,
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
  function allowed(command: SessionCommand) {
    return command.kind === 'message'
      ? canSend.value
      : command.kind === 'interrupt'
        ? canInterrupt.value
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
      const common =
        fresh.permitted && t.attached && !t.pendingUncertain && !operationBlocked(fresh.operations, null)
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
    blocked,
    canSend,
    canInterrupt,
    canQueue,
    refresh,
    submit,
  }
}
