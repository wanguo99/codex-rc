import { onBeforeUnmount, ref } from 'vue'
import type { LifecyclePort } from '../adapters/ports'
import { ApiError } from '../api'
import { operationBlocked } from '../domain/operation'
import {
  lifecyclePermission,
  lifecycleSubject,
  type LifecycleCommand,
  type LifecycleRecord,
  type LifecycleSubject,
} from '../domain/lifecycle'
import type { IdentityContext } from '../domain/scope'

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
  onBeforeUnmount(() => lifetime.abort())
  return { submit, inspect, pendingFor, busy }
}
