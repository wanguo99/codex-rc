import { onBeforeUnmount, ref } from 'vue'
import type { LifecyclePort } from '../adapters/ports'
import { ApiError, opaqueId } from '../api'
import { operationBlocked } from '../domain/operation'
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

type Unresolved = LifecycleSubject & { id: string }
const sameSubject = (a: LifecycleSubject, b: LifecycleSubject) =>
  a.target === b.target && a.threadId === b.threadId
const terminal = (record: LifecycleRecord) =>
  record.state === 'confirmed' || record.state === 'rejected' || record.reviewed

export function useLifecycle(
  adapter: LifecyclePort,
  identity: IdentityContext,
  verified: (signal: AbortSignal) => Promise<boolean>,
) {
  const storageKey =
    'codex-rc.lifecycle.' +
    JSON.stringify([identity.mode, identity.principalId, identity.workspaceId, identity.deviceId])
  const waiting = ref<Unresolved[]>([])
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
  async function reconcile(subject: LifecycleSubject, signal: AbortSignal) {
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
    signal.throwIfAborted()
    for (const result of pending) if (terminal(result)) forget(subject, result.id)
    return { records, pending }
  }
  async function inspect(subject: LifecycleSubject, current: () => boolean) {
    if (busy.value) return []
    busy.value = true
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    try {
      if (!current() || !(await verified(signal))) throw new Error('运行环境或登录身份已变化。')
      const result = await reconcile(subject, signal)
      if (!current() || !(await verified(signal))) throw new Error('运行环境或登录身份已变化。')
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
      if (!current() || !eligible() || !(await verified(signal)))
        throw new Error('运行环境、会话或登录身份已变化。')
      const allowed = await adapter.readLifecyclePermissions(command.scope, signal)
      if (!allowed[lifecyclePermission(command.kind)]) throw new Error('当前设备没有此操作权限。')
      const { records, pending } = await reconcile(subject, signal)
      if (operationBlocked([...records, ...pending], null)) throw new Error('请先核对上次会话操作。')
      if (waiting.value.length >= 100) throw new Error('待核对操作过多。')
      if (!(await verified(signal)) || !current() || !eligible())
        throw new Error('运行环境、会话或登录身份已变化。')
      const result = await adapter.submitLifecycle(command, (operationId) => {
        id = operationId
        waiting.value.push({ ...subject, id })
        persist()
      })
      if (id && terminal(result)) forget(subject, id)
      if (result.state === 'rejected') throw new Error('后台未执行此操作，请刷新会话状态。')
      if (result.state !== 'confirmed') throw new Error('操作结果待核对，请勿重复提交。')
      if (lifetime.signal.aborted || !current()) return null
      return result
    } catch (error) {
      if (id && error instanceof ApiError && [400, 401, 403, 404, 405, 413, 422, 429].includes(error.status))
        forget(subject, id)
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
        if (!(await verified(signal)) || !current()) throw new Error('运行环境或登录身份已变化。')
        const allowed = await adapter.readLifecyclePermissions(first, signal)
        if (
          !allowed[lifecyclePermission(action)] ||
          !(await verified(signal)) ||
          !current() ||
          rows.some((row) => !eligible(row))
        )
          throw new Error('权限、会话或运行环境已变化。')
        const pending = rows.map(({ target, threadId }) => ({ target, threadId, id: opaqueId() }))
        waiting.value.push(...pending)
        persist()
        try {
          const results = await adapter.submitLifecycleBatch(
            first,
            action,
            pending.map(({ threadId, id }) => ({ threadId, operationId: id, archived })),
          )
          for (const result of results) {
            if (result.id && ['confirmed', 'rejected', 'skipped'].includes(result.state))
              forget({ target: first.target, threadId: result.threadId }, result.id)
          }
          return results
        } catch {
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
        if (outcome.state === 'rejected' && id) forget(row, id)
        const state = outcome.state === 'unknown' && pending.length ? 'unknown' : 'rejected'
        results.push({ threadId: row.threadId, id, state, message: outcome.message })
        stop = state === 'unknown' || outcome.stop || !current()
      }
    }
    return results
  }
  onBeforeUnmount(() => lifetime.abort())
  return { submit, submitBatch, inspect, pendingFor, busy }
}
