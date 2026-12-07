import { onBeforeUnmount, ref } from 'vue'
import type { LifecyclePort } from '../adapters/ports'
import { ApiError, opaqueId } from '../api'
import { operationBlocked, type OperationHistoryItem } from '../domain/operation'
import {
  lifecyclePermission,
  lifecycleSubject,
  type BatchLifecycleAction,
  type LifecycleBatchResult,
  type LifecycleCommand,
  type LifecycleRecord,
  type LifecycleSubject,
} from '../domain/lifecycle'
import { scopeKey, type IdentityContext, type SessionRef } from '../domain/scope'
import { lifecycleFailure } from '../threadLifecycle'

export class PriorLifecycleOperationError extends Error {
  constructor() {
    super('请先核对上次会话操作。')
  }
}

type Unresolved = LifecycleSubject & { id: string }
const sameSubject = (a: LifecycleSubject, b: LifecycleSubject) =>
  a.target === b.target && a.threadId === b.threadId
const terminal = (record: LifecycleRecord) =>
  record.state === 'confirmed' || record.state === 'rejected' || record.reviewed

export function useLifecycle(
  adapter: LifecyclePort,
  identity: IdentityContext,
  writeReady: (signal?: AbortSignal) => boolean,
  identityCurrent: (signal: AbortSignal) => boolean,
) {
  const storageKey =
    'codex-rc.lifecycle.' +
    JSON.stringify([identity.mode, identity.principalId, identity.workspaceId, identity.deviceId])
  const waiting = ref<Unresolved[]>([])
  const recent = ref<OperationHistoryItem[]>([])
  const busy = ref(false)
  const lifetime = new AbortController()
  const pendingFor = (subject: LifecycleSubject) =>
    waiting.value.filter((entry) => sameSubject(entry, subject))
  try {
    const data = JSON.parse(sessionStorage.getItem(storageKey) ?? '[]')
    if (Array.isArray(data))
      waiting.value = data
        .slice(0, 100)
        .filter(
          (entry) =>
            entry &&
            typeof entry.target === 'string' &&
            typeof entry.id === 'string' &&
            (entry.threadId === null || typeof entry.threadId === 'string'),
        )
  } catch {
    /* memory fallback */
  }
  function persist() {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(waiting.value))
    } catch {
      /* memory fallback */
    }
  }
  function forget(subject: LifecycleSubject, id: string) {
    waiting.value = waiting.value.filter((entry) => !(sameSubject(entry, subject) && entry.id === id))
    persist()
  }
  function record(subject: LifecycleSubject, result: LifecycleRecord, action?: string) {
    const existing = recent.value.find((item) => item.id === result.id && sameSubject(item, subject))
    recent.value = [
      {
        ...existing,
        target: subject.target,
        threadId: subject.threadId,
        ...result,
        action: action ?? existing?.action,
      },
      ...recent.value.filter((item) => item.id !== result.id || !sameSubject(item, subject)),
    ].slice(0, 100)
    if (terminal(result)) forget(subject, result.id)
  }
  function operationHistory(target: string, threadId?: string): OperationHistoryItem[] {
    const entries = recent.value.filter(
      (item) => item.target === target && (!threadId || item.threadId === threadId),
    )
    return [
      ...entries,
      ...waiting.value
        .filter(
          (item) =>
            item.target === target &&
            (!threadId || item.threadId === threadId) &&
            !entries.some((entry) => entry.id === item.id && sameSubject(entry, item)),
        )
        .map((item) => ({ ...item, state: 'unknown' as const })),
    ]
  }
  function reviewKnown(subject: LifecycleSubject, result: LifecycleRecord) {
    if (
      pendingFor(subject).some((item) => item.id === result.id) ||
      recent.value.some((item) => item.id === result.id && sameSubject(item, subject))
    )
      record(subject, result)
  }
  async function reconcile(subject: LifecycleSubject, signal: AbortSignal, current: () => boolean) {
    const records = await adapter.readLifecycleOperations(subject, signal)
    const known = new Map(records.map((record) => [record.id.replaceAll('-', ''), record]))
    const pending = await Promise.all(
      pendingFor(subject).map(async ({ id }): Promise<LifecycleRecord> => {
        const existing = known.get(id.replaceAll('-', ''))
        if (existing) return { ...existing, id }
        try {
          return await adapter.readLifecycleOperation(subject, id, signal)
        } catch (error) {
          if (!(error instanceof ApiError && error.status === 404)) throw error
          return { id, state: 'unknown' }
        }
      }),
    )
    if (!identityCurrent(signal) || !current()) throw new Error('运行环境或登录身份已变化。')
    for (const result of pending) record(subject, result)
    return { records, pending }
  }
  async function inspect(subject: LifecycleSubject, current: () => boolean) {
    if (busy.value) return []
    busy.value = true
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    try {
      if (!current() || !identityCurrent(signal)) throw new Error('运行环境或登录身份已变化。')
      const result = await reconcile(subject, signal, current)
      if (!current() || !identityCurrent(signal)) throw new Error('运行环境或登录身份已变化。')
      return result.pending
    } finally {
      busy.value = false
    }
  }
  async function submit(command: LifecycleCommand, current: () => boolean, eligible = current) {
    if (busy.value) throw new Error('正在处理会话操作。')
    busy.value = true
    const subject = lifecycleSubject(command)
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    let id: string | undefined
    try {
      if (!current() || !eligible() || !writeReady(signal))
        throw new Error('运行环境、会话或登录身份已变化。')
      const allowed = await adapter.readLifecyclePermissions(command.scope, signal)
      if (!allowed[lifecyclePermission(command.kind)]) throw new Error('当前设备没有此操作权限。')
      const { records, pending } = await reconcile(subject, signal, current)
      if (operationBlocked([...records, ...pending], null)) throw new PriorLifecycleOperationError()
      if (waiting.value.length >= 100) throw new Error('待核对操作过多。')
      if (!writeReady(signal) || !current() || !eligible())
        throw new Error('运行环境、会话或登录身份已变化。')
      const result = await adapter.submitLifecycle(command, (operationId) => {
        id = operationId
        waiting.value.push({ ...subject, id })
        persist()
        record(subject, { id, state: 'submitting' }, command.kind)
      })
      record(subject, result, command.kind)
      if (result.state === 'rejected')
        throw new Error(
          result.message ??
            (command.kind === 'delete'
              ? 'Codex 未删除该会话。请核对会话是否仍在运行、被其他进程占用或存在关联会话。'
              : '后台未执行此操作，请刷新会话状态。'),
        )
      if (result.state !== 'confirmed') throw new Error('操作结果待核对，请勿重复提交。')
      if (lifetime.signal.aborted || !current()) return null
      return result
    } catch (error) {
      if (id && error instanceof ApiError && [400, 401, 403, 404, 405, 413, 422, 429].includes(error.status))
        record(subject, { id, state: 'rejected' }, command.kind)
      else if (id && pendingFor(subject).some((entry) => entry.id === id))
        record(subject, { id, state: 'unknown' }, command.kind)
      throw error
    } finally {
      busy.value = false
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
      throw new Error('请选择同一已授权环境内的可用会话。')
    if (!current() || rows.some((row) => !eligible(row) || pendingFor(row).length))
      throw new Error('会话状态或操作记录已变化，请重新选择。')

    if (adapter.submitLifecycleBatch) {
      busy.value = true
      const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
      try {
        if (waiting.value.length + rows.length > 100) throw new Error('待核对操作过多。')
        if (!writeReady(signal) || !current()) throw new Error('运行环境或登录身份已变化。')
        const allowed = await adapter.readLifecyclePermissions(first, signal)
        if (
          !allowed[lifecyclePermission(action)] ||
          !writeReady(signal) ||
          !current() ||
          rows.some((row) => !eligible(row))
        )
          throw new Error('权限、会话或运行环境已变化。')
        const pending = rows.map(({ target, threadId }) => ({ target, threadId, id: opaqueId() }))
        waiting.value.push(...pending)
        persist()
        for (const entry of pending) record(entry, { id: entry.id, state: 'submitting' }, action)
        try {
          const results = await adapter.submitLifecycleBatch(
            first,
            action,
            pending.map(({ threadId, id }) => ({ threadId, operationId: id, archived })),
          )
          for (const result of results) {
            if (!result.id) continue
            const subject = { target: first.target, threadId: result.threadId }
            if (result.state === 'skipped') {
              recent.value = recent.value.filter(
                (item) => !sameSubject(item, subject) || item.id !== result.id,
              )
              forget(subject, result.id)
            } else record(subject, { id: result.id, state: result.state }, action)
          }
          return results
        } catch {
          for (const entry of pending) record(entry, { id: entry.id, state: 'unknown' }, action)
          return pending.map(({ threadId, id }) => ({
            threadId,
            id,
            state: 'unknown',
            message: '请核对原操作。',
          }))
        }
      } finally {
        busy.value = false
      }
    }

    const results: LifecycleBatchResult[] = []
    let stop = false
    for (const row of rows) {
      if (stop || !current() || !eligible(row)) {
        results.push({ threadId: row.threadId, state: 'skipped', message: '状态已变化或此前操作需要核对。' })
        continue
      }
      const command =
        action === 'delete'
          ? ({ kind: action, scope: row, archived, confirmId: row.threadId } as const)
          : ({ kind: action, scope: row } as const)
      try {
        const result = await submit(command, current, () => eligible(row))
        stop = !result
        results.push({ threadId: row.threadId, state: result ? 'confirmed' : 'unknown', id: result?.id })
      } catch (error) {
        const outcome = lifecycleFailure(error)
        const pending = pendingFor(row)
        const id = error instanceof ApiError ? error.operationId : pending[0]?.id
        if (outcome.state === 'rejected' && id) record(row, { id, state: 'rejected' }, action)
        const state = outcome.state === 'unknown' && pending.length ? 'unknown' : 'rejected'
        results.push({ threadId: row.threadId, id, state, message: outcome.message })
        stop = state === 'unknown' || outcome.stop || !current()
      }
    }
    return results
  }
  onBeforeUnmount(() => lifetime.abort())
  return { submit, submitBatch, inspect, pendingFor, operationHistory, reviewKnown, busy }
}
