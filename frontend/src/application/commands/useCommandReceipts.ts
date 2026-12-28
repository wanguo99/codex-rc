import { computed, ref, watch, type Ref } from 'vue'
import {
  operationBlocked,
  operationKey,
  previousWins,
  sameOperationId,
  type CommandControl,
  type CommandRecord,
} from '../../domain/operation'
import type { IdentityContext, SessionRef } from '../../domain/scope'
import type { CommandPort } from '../../ports/commands'
import { receiptKey, useOperationJournal } from './operationJournal'
import { useReceiptChecks } from './receiptChecks'

export type CommandSubject = Pick<SessionRef, 'target' | 'threadId'>

// A popup may vanish while a write is in flight. The workspace keeps one
// journal and one serial receipt reader for each scoped operation.
export function useCommandReceipts(
  adapter: Pick<CommandPort, 'readCommand'>,
  identity: IdentityContext,
  selected: Ref<SessionRef | null>,
  control: Ref<CommandControl | null>,
  eligibleScope: (scope: SessionRef) => boolean,
  identityCurrent: (signal: AbortSignal) => boolean,
  changed: () => void,
  updated: (record: CommandRecord, subject: CommandSubject & { epoch?: string }) => void,
) {
  const journal = useOperationJournal(identity, 'command')
  const checks = useReceiptChecks()
  const error = ref('')
  const refusal = ref(false)
  function remember(scope: SessionRef, id: string, action: string) {
    journal.remember([{ ...scope, id, action }])
    journal.record(scope, { id, state: 'submitting' })
  }
  function resolve(scope: CommandSubject, result: CommandRecord) {
    const origin = journal.pendingFor(scope).find((item) => sameOperationId(item.id, result.id))
    if (journal.record(scope, result)) {
      if (origin) checks.cancel(receiptKey(origin))
      if (
        origin &&
        selected.value?.target === scope.target &&
        selected.value.threadId === scope.threadId &&
        (!origin.epoch || origin.epoch === selected.value.epoch)
      ) {
        refusal.value = result.state === 'rejected'
        error.value = refusal.value ? '操作未执行。' : ''
      }
    }
    // Publish the journal's accepted state, including a lost receipt. A stale
    // read or an operation for a different action cannot settle a preview.
    if (origin) {
      const current = journal.recordedFor(scope).find((item) => sameOperationId(item.id, origin.id))
      if (current) updated(current, { ...scope, epoch: origin.epoch })
    }
  }
  function checkLater(scope: SessionRef, id: string, failure?: unknown) {
    const origin = journal.pendingFor(scope).find((item) => sameOperationId(item.id, id))
    if (!origin) return
    const eligible = () => eligibleScope(scope) && journal.pendingFor(scope).includes(origin)
    if (!eligible()) return
    checks.start(
      receiptKey(origin),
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
    const prior = journal.recordedFor(scope).find((item) => sameOperationId(item.id, record.id))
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
  for (const entry of journal.pending.value) {
    const { target, threadId, epoch, id } = entry
    if (!epoch || !threadId) continue
    const scope = { target, epoch, threadId }
    const available = () => eligibleScope(scope)
    if (available()) checkLater(scope, id)
    else watch(available, () => checkLater(scope, id), { once: true })
  }

  return {
    journal,
    error,
    refusal,
    remember,
    resolve,
    checkLater,
    actual,
    pending,
    records,
    reviewKnown,
    blocked,
  }
}
