import { computed, onBeforeUnmount, ref } from 'vue'
import { bindCentralDevice, request } from './api'
import type { components } from './generated-central-api'
export type CentralSchema<T extends keyof components['schemas']> = components['schemas'][T]
import {
  scopeKey,
  sessionKey,
  interactionKey,
  currentScope,
  identityKey,
  type EnvironmentScope,
  type EnvironmentVersions,
} from './domain/scope'
export { scopeKey, sessionKey } from './domain/scope'
export { operationBlocked } from './domain/operation'
export type TargetScope = EnvironmentScope
export type { SessionRef } from './domain/scope'
export type CentralRow = TargetScope & {
  label: string
  thread: CentralSchema<'ThreadSummary'>
  loaded: boolean | null
}
export type TargetVersions = EnvironmentVersions
type Operation = CentralSchema<'OperationView'>
export const targetPath = (target: string) => '/api/v2/targets/' + encodeURIComponent(target)
export const threadPath = (target: string, thread: string) =>
  targetPath(target) + '/threads/' + encodeURIComponent(thread)
export function operationMatches(op: Operation, target: string, thread: string, id: string) {
  return (
    op.targetId === target &&
    op.threadId === thread &&
    op.operationId.replaceAll('-', '') === id.replaceAll('-', '')
  )
}
export function useCentralIdentity() {
  const session = ref<CentralSchema<'SessionView'> | null>(null)
  const generation = ref(0)
  const workspaceKey = computed(() => {
    const value = session.value
    if (!value?.authenticated || !value.user || !value.deviceId || !value.workspace) return null
    return identityKey({
      mode: 'central',
      principalId: value.user.id,
      deviceId: value.deviceId,
      workspaceId: value.workspace.id,
      generation: generation.value,
    })
  })
  function accept(value: CentralSchema<'SessionView'> | null) {
    bindCentralDevice(value?.deviceId ?? null)
    session.value = value
  }
  function invalidate() {
    generation.value++
  }
  function clear() {
    invalidate()
    accept(null)
  }
  return { session, generation, workspaceKey, accept, clear, invalidate }
}
export function useCentralDrafts() {
  const drafts = ref<Record<string, string>>({}),
    images = ref<Record<string, string[]>>({})
  function draft(row: CentralRow | null) {
    return row ? (drafts.value[sessionKey(row.target, row.epoch, row.thread.id)] ?? '') : ''
  }
  function attachments(row: CentralRow | null) {
    return row ? (images.value[sessionKey(row.target, row.epoch, row.thread.id)] ?? []) : []
  }
  function updateDraft(target: string, epoch: string, thread: string, value: string) {
    const key = sessionKey(target, epoch, thread)
    if (value) drafts.value[key] = value
    else delete drafts.value[key]
  }
  function updateImages(target: string, epoch: string, thread: string, value: string[]) {
    const key = sessionKey(target, epoch, thread)
    if (value.length) images.value[key] = [...value]
    else delete images.value[key]
  }
  function prune(versions: TargetVersions) {
    for (const map of [drafts.value, images.value])
      for (const key of Object.keys(map)) {
        const [target, epoch] = JSON.parse(key) as [string, string, string]
        if (!currentScope({ target, epoch }, versions)) delete map[key]
      }
  }
  function clear() {
    drafts.value = {}
    images.value = {}
  }
  onBeforeUnmount(clear)
  return { draft, attachments, updateDraft, updateImages, prune, clear }
}
export function createPresentedInteractions() {
  const presented = new Set<string>()
  const key = (row: CentralRow, request: string) =>
    interactionKey({ target: row.target, epoch: row.epoch, threadId: row.thread.id }, request)
  function mark(row: CentralRow, requests: string[]) {
    for (const request of requests) {
      presented.add(key(row, request))
      if (presented.size > 8192) {
        const oldest = presented.values().next().value
        if (oldest) presented.delete(oldest)
      }
    }
  }
  function has(row: CentralRow, request: string) {
    return presented.has(key(row, request))
  }
  function prune(versions: TargetVersions) {
    for (const item of presented) {
      const [target, epoch] = JSON.parse(item) as [string, string, string, string]
      if (!currentScope({ target, epoch }, versions)) presented.delete(item)
    }
  }
  return { mark, has, prune, clear: () => presented.clear() }
}
export function useCentralUsage() {
  const records = ref<Record<string, { value: CentralSchema<'LimitsResponse'>; at: number; stale: boolean }>>(
    {},
  )
  const reads = new Map<string, AbortController>()
  let active = true
  async function pull(scope: TargetScope, force = false) {
    const k = scopeKey(scope),
      old = records.value[k]
    if (!active || reads.has(k) || (!force && old && Date.now() - old.at < 30000)) return
    const ctl = new AbortController()
    reads.set(k, ctl)
    try {
      const value = await request<CentralSchema<'LimitsResponse'>>(
        targetPath(scope.target) + '/limits',
        undefined,
        'GET',
        ctl.signal,
      )
      if (active && !ctl.signal.aborted) records.value[k] = { value, at: Date.now(), stale: false }
    } catch (e) {
      if (active && !ctl.signal.aborted && old) records.value[k] = { ...old, at: Date.now(), stale: true }
      throw e
    } finally {
      if (reads.get(k) === ctl) reads.delete(k)
    }
  }
  function value(scope: TargetScope | null) {
    return scope ? (records.value[scopeKey(scope)] ?? null) : null
  }
  function prune(versions: TargetVersions) {
    const valid = new Set(Object.entries(versions).map(([target, v]) => scopeKey({ target, epoch: v.epoch })))
    for (const k of new Set([...Object.keys(records.value), ...reads.keys()]))
      if (!valid.has(k)) {
        reads.get(k)?.abort()
        reads.delete(k)
        delete records.value[k]
      }
  }
  onBeforeUnmount(() => {
    active = false
    prune({})
  })
  return { pull, value, prune }
}
