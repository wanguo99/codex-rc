import type { Ref } from 'vue'
import type { OperationHistoryPort } from '../../ports/commands'
import { operationScopeChanged, type SessionRef } from '../../domain/scope'
import {
  operationSettled,
  type CommandRecord,
  type OperationHistoryItem,
  type OperationHistoryQuery,
} from '../../domain/operation'
import { restrictedReviewOrigin, type useCommands } from '../../application/commands'
import type { LifecycleRecord, LifecycleSubject } from '../../domain/lifecycle'

type HistoryFields = 'operationHistory' | 'pendingOperations' | 'reviewKnown'

/** Reconcile server receipts with both journals only while the original identity and target are valid. */
export function useOperationHistory({
  adapter,
  commands,
  lifecycle,
  selected,
  authorizedOperationTarget,
  identityCurrent,
  writeReady,
  schedule,
}: {
  adapter: OperationHistoryPort
  commands: Pick<ReturnType<typeof useCommands>, HistoryFields | 'records' | 'refresh'>
  lifecycle: Pick<ReturnType<typeof useCommands>, 'operationHistory' | 'pendingOperations'> & {
    reviewKnown(subject: LifecycleSubject, result: LifecycleRecord): void
  }
  selected: Ref<SessionRef | null>
  authorizedOperationTarget: (target: string) => boolean
  identityCurrent: (signal: AbortSignal) => boolean
  writeReady: (signal: AbortSignal) => boolean
  schedule: () => void
}) {
  function knownOperations(target: string, threadId?: string): OperationHistoryItem[] {
    const items = [
      ...commands.operationHistory(target, threadId),
      ...lifecycle.operationHistory(target, threadId),
    ]
    const scope = selected.value
    if (scope?.target === target && (!threadId || threadId === scope.threadId))
      items.unshift(
        ...commands.records.value.map((record) => ({ ...record, target, threadId: scope.threadId })),
      )
    return items
  }
  function applyReceipt(item: OperationHistoryItem, result: CommandRecord) {
    const origin =
      item.threadId === null && item.action !== 'create'
        ? restrictedReviewOrigin(item, result, [
            ...commands.pendingOperations.value,
            ...lifecycle.pendingOperations.value,
          ])
        : item
    if (!origin) return
    lifecycle.reviewKnown(origin, result)
    if (origin.threadId !== null)
      commands.reviewKnown({ target: origin.target, threadId: origin.threadId }, result)
  }
  async function loadOperationHistory(target: string, query: OperationHistoryQuery, signal: AbortSignal) {
    function ensureCurrent() {
      if (signal.aborted || !identityCurrent(signal) || !authorizedOperationTarget(target))
        throw operationScopeChanged()
    }
    ensureCurrent()
    const page = await adapter.readOperationHistory(target, query, signal)
    ensureCurrent()
    // Only the panel can validate the cursor against earlier accepted pages.
    // Discarded pages must never settle a pending command in either journal.
    function applyReceipts() {
      ensureCurrent()
      for (const item of page.items)
        if (
          operationSettled(item) &&
          (item.threadId !== null || item.action === 'create' || query.operationId)
        )
          applyReceipt(item, item)
    }
    return { ...page, applyReceipts }
  }
  async function reviewHistoryOperation(item: OperationHistoryItem, signal: AbortSignal) {
    const ready = () => !signal.aborted && authorizedOperationTarget(item.target) && writeReady(signal)
    if (!ready()) throw operationScopeChanged()
    const result = await adapter.reviewOperation(item, signal, ready)
    if (signal.aborted || !identityCurrent(signal) || !authorizedOperationTarget(item.target))
      throw operationScopeChanged()
    applyReceipt(item, result)
    void commands.refresh(true)
    schedule()
    return result
  }
  return { knownOperations, loadOperationHistory, reviewHistoryOperation }
}
