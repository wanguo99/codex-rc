import { computed, ref } from 'vue'
import {
  operationSettled,
  previousWins,
  sameOperationId,
  type CommandRecord,
  type OperationHistoryItem,
} from '../domain/operation'
import type { IdentityContext, SessionLink } from '../domain/scope'

export type WaitingOperation = SessionLink & { id: string; action?: string; epoch?: string; batchId?: string }
type Entry = WaitingOperation & { done?: boolean }
const LIMIT = 100
const sameSubject = (a: SessionLink, b: SessionLink) => a.target === b.target && a.threadId === b.threadId

// Only the fields necessary for an authorized lookup survive reload. Never
// serialize a SessionRef supplied by a view, which may also contain row data.
function locator({ target, threadId, id, action, epoch, batchId }: WaitingOperation): WaitingOperation {
  return {
    target,
    threadId,
    id,
    ...(typeof action === 'string' ? { action, ...(typeof epoch === 'string' ? { epoch } : {}) } : {}),
    ...(typeof batchId === 'string' ? { batchId } : {}),
  }
}

export function useOperationJournal(identity: IdentityContext, kind: 'command' | 'lifecycle') {
  const prefix = kind === 'command' ? 'codex-rc.unified.operations.' : 'codex-rc.lifecycle.'
  const key =
    prefix + JSON.stringify([identity.mode, identity.principalId, identity.workspaceId, identity.deviceId])
  const waiting = ref<Entry[]>([])
  const recent = ref<OperationHistoryItem[]>([])
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) ?? '[]')
    if (Array.isArray(saved))
      waiting.value = saved
        .slice(0, LIMIT)
        .filter(
          (entry) =>
            entry &&
            typeof entry.target === 'string' &&
            typeof entry.id === 'string' &&
            (typeof entry.threadId === 'string' || (kind === 'lifecycle' && entry.threadId === null)),
        )
        .map(locator)
  } catch {
    /* memory fallback */
  }
  const pending = computed(() => waiting.value.filter((item) => !item.done))
  const matches = (subject: SessionLink, id: string) => (item: WaitingOperation) =>
    sameOperationId(item.id, id) && sameSubject(item, subject)

  function persist() {
    try {
      sessionStorage.setItem(key, JSON.stringify(waiting.value.map(locator)))
    } catch {
      /* memory fallback */
    }
  }
  function remember(entries: WaitingOperation[]) {
    for (const entry of entries) {
      if (!waiting.value.some(matches(entry, entry.id))) waiting.value.push(locator(entry))
    }
    persist()
  }
  function removeWaiting(subject: SessionLink, id: string) {
    const entry = waiting.value.find(matches(subject, id))
    if (!entry) return
    // Keep the ordered IDs of every member until the entire batch is settled.
    // After reload it must be verified again before trusting any per-item states.
    if (entry.batchId) {
      entry.done = true
      const member = (item: Entry) => item.target === entry.target && item.batchId === entry.batchId
      if (waiting.value.some((item) => member(item) && !item.done)) return
      waiting.value = waiting.value.filter((item) => !member(item))
    } else waiting.value = waiting.value.filter((item) => item !== entry)
    persist()
  }
  function discard(subject: SessionLink, id: string) {
    recent.value = recent.value.filter((item) => !matches(subject, id)(item))
    removeWaiting(subject, id)
  }
  function known(subject: SessionLink, id: string) {
    return waiting.value.find(matches(subject, id)) ?? recent.value.find(matches(subject, id))
  }
  function record(subject: SessionLink, result: CommandRecord, action?: string) {
    const previous = recent.value.find(matches(subject, result.id))
    const origin = known(subject, result.id)
    const expected = origin?.action ?? action
    if (expected && result.action && result.action !== expected) return false
    if (previous && previousWins(previous, result)) return false
    const item = {
      ...previous,
      ...result,
      id: origin?.id ?? result.id,
      target: subject.target,
      threadId: subject.threadId,
      action: expected ?? result.action,
    }
    recent.value = [item, ...recent.value.filter((item) => item !== previous)].slice(0, LIMIT)
    if (operationSettled(item)) removeWaiting(subject, item.id)
    return operationSettled(item)
  }
  const pendingFor = (subject: SessionLink) => pending.value.filter((item) => sameSubject(item, subject))
  const recordedFor = (subject: SessionLink) => recent.value.filter((item) => sameSubject(item, subject))
  const knows = (subject: SessionLink, id: string) => !!known(subject, id)
  const exceedsLimit = (count = 1) => waiting.value.length + count > LIMIT

  function operationHistory(target: string, threadId?: string): OperationHistoryItem[] {
    const filter = (item: SessionLink) => item.target === target && (!threadId || item.threadId === threadId)
    const records = recent.value.filter(filter)
    if (kind === 'command') records.reverse()
    const missing = pending.value.filter((item) => filter(item) && !records.some(matches(item, item.id)))
    return [...records, ...missing.map((item) => ({ ...item, state: 'unknown' as const }))]
  }

  return {
    remember,
    record,
    discard,
    knows,
    pendingFor,
    recordedFor,
    exceedsLimit,
    operationHistory,
    pending,
  }
}
