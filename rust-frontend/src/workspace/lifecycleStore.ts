import { onBeforeUnmount, ref, watch } from 'vue'
import type { LifecyclePort } from '../ports/lifecycle'
import { ApiError, definitelyNotSent } from '../shared/requestFailure'
import { opaqueId } from '../shared/browser/opaqueId'
import { connectionText } from '../connectionText'
import { operationBlocked, operationKey, sameOperationId } from '../domain/operation'
import {
  PriorLifecycleOperationError,
  batchItemSettled,
  lifecyclePermission,
  lifecycleSubject,
  type BatchLifecycleAction,
  type LifecycleBatch,
  type BatchReceipt,
  type LifecycleBatchResult,
  type LifecycleCommand,
  type LifecycleRecord,
  type LifecycleSubject,
} from '../domain/lifecycle'
import {
  operationScopeChanged,
  scopeKey,
  type EnvironmentScope,
  type IdentityContext,
  type SessionRef,
} from '../domain/scope'
import {
  receiptKey,
  useOperationJournal,
  useReceiptChecks,
  type WaitingOperation,
} from '../application/commands'

// Batch IDs are native identifiers. Keep the connection that issued them
// even when an explicit check later uses a newly authorised connection.
const batchKey = (scope: { target: string; epoch?: string }, batchId: string) =>
  JSON.stringify([scope.target, scope.epoch, batchId])

const unresolved = '操作结果待核对，请勿重复提交。'
class WaitingReceipt extends Error {}
const provisional = (
  batch: LifecycleBatch,
  state: 'submitting' | 'unknown' | 'rejected',
  message?: string,
): LifecycleBatchResult[] =>
  batch.items.map(({ operationId: id, threadId }) => ({
    id,
    threadId,
    batchId: batch.batchId,
    state,
    message,
  }))

export function useLifecycle(
  adapter: LifecyclePort,
  identity: IdentityContext,
  writeReady: (signal?: AbortSignal) => boolean,
  identityCurrent: (signal: AbortSignal) => boolean,
  authorized: (scope: EnvironmentScope) => boolean,
  changed: () => void,
  currentScope: (target: string) => EnvironmentScope | undefined,
) {
  const journal = useOperationJournal(identity, 'lifecycle')
  const { pendingFor, record, operationHistory } = journal
  const busy = ref(false)
  const lifetime = new AbortController()
  const checks = useReceiptChecks()
  const batches = ref(new Map<string, BatchReceipt>())
  const available = (scope: EnvironmentScope) => !lifetime.signal.aborted && authorized(scope) && writeReady()
  const pendingEntry = (subject: LifecycleSubject, id: string) =>
    pendingFor(subject).find((item) => sameOperationId(item.id, id))

  function reviewKnown(subject: LifecycleSubject, result: LifecycleRecord) {
    const origin = result.action === 'create' ? { target: subject.target, threadId: null } : subject
    if (!journal.knows(origin, result.id)) return false
    const entry = pendingEntry(origin, result.id)
    if (entry?.action && result.action && entry.action !== result.action) return false
    const receipt = entry?.batchId ? batches.value.get(batchKey(entry, entry.batchId)) : undefined
    // An individual history record cannot verify the original batch or release its lock.
    if (receipt?.checking || receipt?.unverifiable) return false
    const settled = record(origin, result)
    if (settled && receipt) {
      const item = receipt.results.find(
        (item) => item.threadId === origin.threadId && sameOperationId(item.id, result.id),
      )
      if (item && !batchItemSettled(item)) {
        item.state = result.state
        item.reviewed = result.reviewed
      }
    }
    if (settled && entry) checks.cancel(receiptKey(entry))
    return settled
  }
  function checkLater(
    entry: WaitingOperation,
    onConfirmed?: (result: LifecycleRecord) => void,
    failure?: unknown,
  ) {
    const { target, epoch, id } = entry
    if (!epoch) return
    const eligible = () => available({ target, epoch }) && !!pendingEntry(entry, id)
    checks.start(
      receiptKey(entry),
      eligible,
      async (signal) => {
        const result = await adapter.readLifecycleOperation(entry, id, signal)
        if (!identityCurrent(signal) || !eligible()) return
        if (reviewKnown(entry, result)) {
          changed()
          if (result.state === 'confirmed') onConfirmed?.(result)
        }
      },
      failure,
    )
  }
  async function reconcile(subject: LifecycleSubject, signal: AbortSignal, current: () => boolean) {
    // Permission, summary and exact receipt reads are separate awaits.
    // Stop before the next request when identity or target changed meanwhile.
    function verify() {
      if (!identityCurrent(signal) || !current()) throw operationScopeChanged()
    }
    verify()
    const records = await adapter.readLifecycleOperations(subject, signal)
    verify()
    const known = new Map(records.map((record) => [operationKey(record.id), record]))
    const pending = await Promise.all(
      pendingFor(subject).map(async (entry): Promise<LifecycleRecord> => {
        const { id, action, batchId } = entry
        if (batchId) {
          const key = batchKey(entry, batchId)
          const batch = batches.value.get(key)
          if (!batch) return { id, state: 'unknown' }
          await checkBatch(key)
          if (batch.checking || batch.unverifiable) return { id, state: 'unknown' }
          const member = batch.results.find(
            (item) => item.threadId === entry.threadId && sameOperationId(item.id, id),
          )
          if (
            !member ||
            !batchItemSettled(member) ||
            member.state === 'pending' ||
            member.state === 'skipped'
          )
            return { id, state: 'unknown' }
          return { id, state: member.state, action, reviewed: member.reviewed }
        }
        try {
          const value =
            known.get(operationKey(id)) ?? (await adapter.readLifecycleOperation(subject, id, signal))
          if (action && value.action !== action) return { id, state: 'unknown' }
          return { ...value, id }
        } catch (error) {
          if (!(error instanceof ApiError && error.status === 404)) throw error
          return { id, state: 'unknown' }
        }
      }),
    )
    verify()
    for (const result of pending) reviewKnown(subject, result)
    return { records, pending }
  }
  async function inspect(subject: LifecycleSubject, current: () => boolean) {
    if (busy.value) return []
    busy.value = true
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    try {
      const result = await reconcile(subject, signal, current)
      if (!current() || !identityCurrent(signal)) throw operationScopeChanged()
      return result.pending
    } finally {
      busy.value = false
    }
  }
  async function submit(
    command: LifecycleCommand,
    current: () => boolean,
    eligible = current,
    onConfirmed?: (result: LifecycleRecord) => void,
  ) {
    if (busy.value) throw new Error('正在处理会话操作。')
    busy.value = true
    const subject = lifecycleSubject(command)
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    let entry: WaitingOperation | undefined
    try {
      if (!current() || !eligible() || !writeReady(signal)) throw new Error('连接、会话或登录身份已变化。')
      const allowed = await adapter.readLifecyclePermissions(command.scope, signal)
      if (!allowed[lifecyclePermission(command.kind)]) throw new Error('当前设备没有此操作权限。')
      const { records, pending } = await reconcile(subject, signal, current)
      if (pending.length || operationBlocked(records, null)) throw new PriorLifecycleOperationError()
      if (journal.exceedsLimit()) throw new Error('待核对操作过多。')
      if (!writeReady(signal) || !current() || !eligible()) throw new Error('连接、会话或登录身份已变化。')
      const result = await adapter.submitLifecycle(command, (id) => {
        entry = { ...subject, id, epoch: command.scope.epoch, action: command.kind }
        journal.remember([entry])
        record(subject, { id, state: 'submitting' }, command.kind)
      })
      record(subject, result, command.kind)
      if (result.state === 'rejected')
        throw new Error(
          result.message
            ? connectionText(result.message)
            : command.kind === 'delete'
              ? 'Codex 未删除该会话。请核对会话是否仍在运行、被其他进程占用或存在关联会话。'
              : command.kind === 'create' && command.directoryToken
                ? '未创建会话，请重新浏览并核对工作目录是否可用。'
                : '后台未执行此操作，请刷新会话状态。',
        )
      if (result.state !== 'confirmed') throw new WaitingReceipt(unresolved)
      if (lifetime.signal.aborted || !current()) return null
      return result
    } catch (error) {
      if (entry && pendingEntry(entry, entry.id)) {
        if (definitelyNotSent(error)) record(subject, { id: entry.id, state: 'rejected' }, command.kind)
        else {
          if (!(error instanceof WaitingReceipt))
            record(subject, { id: entry.id, state: 'unknown' }, command.kind)
          checkLater(
            entry,
            (result) => {
              if (current()) onConfirmed?.(result)
            },
            error,
          )
          throw new Error(unresolved)
        }
      }
      throw error
    } finally {
      busy.value = false
    }
  }

  function registerBatch(batch: LifecycleBatch, state: 'unknown' | 'submitting') {
    const key = batchKey(batch, batch.batchId)
    batches.value.set(key, {
      batch,
      results: provisional(batch, state),
      checking: false,
      error: '',
    })
    return batches.value.get(key)!
  }
  function applyBatch(receipt: BatchReceipt, items: LifecycleBatchResult[]) {
    const { batch } = receipt
    receipt.results = items.map((item, i) => {
      const previous = receipt.results[i]
      if (
        batchItemSettled(previous) &&
        !(previous.reviewed && (item.state === 'confirmed' || item.state === 'rejected'))
      )
        return previous
      const subject = { target: batch.target, threadId: item.threadId }
      if (item.state === 'skipped') journal.discard(subject, item.id)
      else
        record(
          subject,
          {
            id: item.id,
            state: item.state === 'pending' ? 'submitting' : item.state,
            reviewed: item.reviewed,
          },
          batch.action,
        )
      return item
    })
    if (receipt.results.every(batchItemSettled)) checks.cancel(batchKey(batch, batch.batchId))
  }
  async function readBatch(
    receipt: BatchReceipt,
    signal: AbortSignal,
    access: EnvironmentScope = receipt.batch,
  ) {
    if (receipt.checking) return
    receipt.checking = true
    const { batch } = receipt
    try {
      const items = await adapter.readLifecycleBatch(batch, signal)
      if (!identityCurrent(signal) || !authorized(access)) return
      receipt.error = ''
      receipt.unverifiable = false
      const updated = items.some(
        (item, i) => item.state === 'confirmed' && item.state !== receipt.results[i].state,
      )
      applyBatch(receipt, items)
      if (updated) changed()
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.status === 404 &&
        identityCurrent(signal) &&
        authorized(access)
      ) {
        // Preserve the original pending manifest for manual reconciliation only.
        receipt.unverifiable = true
        receipt.error = '无法核实批次，请人工核对'
        checks.cancel(batchKey(batch, batch.batchId))
        return
      }
      throw error
    } finally {
      receipt.checking = false
    }
  }
  function checkBatchLater(receipt: BatchReceipt, failure?: unknown) {
    const { batch } = receipt
    if (receipt.results.every(batchItemSettled)) return
    checks.start(
      batchKey(batch, batch.batchId),
      () => available(batch) && !receipt.results.every(batchItemSettled),
      (signal) => readBatch(receipt, signal),
      failure,
    )
  }
  async function checkBatch(key: string) {
    const receipt = batches.value.get(key)
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    if (!receipt || !identityCurrent(signal)) return
    try {
      if (authorized(receipt.batch)) return await readBatch(receipt, signal)
      // A reconnect invalidates the original authorization. Only an explicit
      // check can authorize a read under the new connection. The manifest,
      // including its original epoch, is never changed or posted again.
      const scope = currentScope(receipt.batch.target)
      if (!scope || scope.target !== receipt.batch.target || !authorized(scope)) return
      const permissions = await adapter.readLifecyclePermissions(scope, signal)
      if (
        !permissions[lifecyclePermission(receipt.batch.action)] ||
        !identityCurrent(signal) ||
        !authorized(scope)
      )
        return
      await readBatch(receipt, signal, scope)
    } catch {
      if (!lifetime.signal.aborted && !receipt.unverifiable)
        receipt.error = '暂时无法核对原批次，请稍后再试。'
    }
  }
  async function submitBatch(
    rows: SessionRef[],
    action: BatchLifecycleAction,
    archived: boolean,
    current: () => boolean,
    eligible: (row: SessionRef) => boolean,
  ): Promise<LifecycleBatchResult[]> {
    const first = rows[0]
    if (
      busy.value ||
      !first ||
      rows.length > adapter.lifecycleBatchLimit ||
      rows.some((row) => scopeKey(row) !== scopeKey(first)) ||
      new Set(rows.map((row) => row.threadId)).size !== rows.length
    )
      throw new Error('请选择同一已授权连接内的可用会话。')
    if (!current() || rows.some((row) => !eligible(row) || pendingFor(row).length))
      throw new Error('会话状态或操作记录已变化，请重新选择。')
    busy.value = true
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    try {
      if (journal.exceedsLimit(rows.length)) throw new Error('待核对操作过多。')
      if (!writeReady(signal) || !current()) throw operationScopeChanged()
      const allowed = await adapter.readLifecyclePermissions(first, signal)
      if (
        !allowed[lifecyclePermission(action)] ||
        !writeReady(signal) ||
        !current() ||
        rows.some((row) => !eligible(row))
      )
        throw new Error('权限、会话或连接已变化。')
      const { target, epoch } = first
      const batchId = opaqueId()
      const items = rows.map(({ threadId }) => ({ threadId, operationId: opaqueId() }))
      const batch = { target, epoch, batchId, action, items }
      const entries = items.map(({ threadId, operationId: id }) => ({
        target,
        epoch,
        batchId,
        threadId,
        id,
        action,
      }))
      journal.remember(entries)
      for (const entry of entries) record(entry, { id: entry.id, state: 'submitting' }, action)
      for (const [key, previous] of batches.value)
        if (previous.results.every(batchItemSettled)) batches.value.delete(key)
      const receipt = registerBatch(batch, 'submitting')
      let failure: unknown
      let results: LifecycleBatchResult[]
      try {
        results = await adapter.submitLifecycleBatch(batch, archived)
      } catch (error) {
        failure = error
        results = definitelyNotSent(error)
          ? provisional(batch, 'rejected', (error as Error).message)
          : provisional(batch, 'unknown', unresolved)
      }
      applyBatch(receipt, results)
      checkBatchLater(receipt, failure)
      return receipt.results
    } finally {
      busy.value = false
    }
  }

  // Reconstruct ordered manifests from the locator-only tab journal. Check
  // them only after this identity has authorized the original connection.
  const restored = new Map<string, LifecycleBatch>()
  function onceAvailable(scope: EnvironmentScope, start: () => void) {
    if (available(scope)) start()
    else watch(() => available(scope), start, { once: true })
  }
  for (const entry of journal.pending.value) {
    const { target, epoch, batchId, threadId, action, id } = entry
    if (!epoch) continue
    if (!batchId) {
      onceAvailable({ target, epoch }, () => checkLater(entry))
    } else if (threadId && (action === 'archive' || action === 'delete' || action === 'unarchive')) {
      const key = batchKey(entry, batchId)
      let batch = restored.get(key)
      if (!batch) {
        batch = { target, epoch, action, batchId, items: [] }
        restored.set(key, batch)
      }
      batch.items.push({ threadId, operationId: id })
    }
  }
  for (const batch of restored.values()) {
    const receipt = registerBatch(batch, 'unknown')
    onceAvailable(batch, () => checkBatchLater(receipt))
  }
  onBeforeUnmount(() => lifetime.abort())
  return {
    submit,
    submitBatch,
    inspect,
    pendingFor,
    pendingOperations: journal.pending,
    operationHistory,
    reviewKnown,
    busy,
    batches,
    checkBatch,
  }
}
