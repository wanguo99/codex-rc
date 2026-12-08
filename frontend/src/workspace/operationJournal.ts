import { ref } from 'vue'
import { operationSettled, type CommandRecord, type OperationHistoryItem } from '../domain/operation'
import type { IdentityContext, SessionLink } from '../domain/scope'

type WaitingOperation = SessionLink & { id: string }
const LIMIT = 100
const sameSubject = (a: SessionLink, b: SessionLink) => a.target === b.target && a.threadId === b.threadId

export function useOperationJournal(identity: IdentityContext, kind: 'command' | 'lifecycle') {
  // Keep the existing keys and the { target, threadId, id } records readable by older tabs.
  const prefix = kind === 'command' ? 'codex-rc.unified.operations.' : 'codex-rc.lifecycle.'
  const key =
    prefix + JSON.stringify([identity.mode, identity.principalId, identity.workspaceId, identity.deviceId])
  const waiting = ref<WaitingOperation[]>([])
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
        .map(({ target, threadId, id }) => ({ target, threadId, id }))
  } catch {
    /* memory fallback */
  }

  function persist() {
    try {
      sessionStorage.setItem(key, JSON.stringify(waiting.value))
    } catch {
      /* memory fallback */
    }
  }
  function remember(entries: WaitingOperation[]) {
    for (const { target, threadId, id } of entries) {
      const entry = { target, threadId, id }
      if (!waiting.value.some((item) => item.id === id && sameSubject(item, entry))) waiting.value.push(entry)
    }
    persist()
  }
  function removeWaiting(subject: SessionLink, id: string) {
    const remaining = waiting.value.filter((item) => item.id !== id || !sameSubject(item, subject))
    if (remaining.length === waiting.value.length) return
    waiting.value = remaining
    persist()
  }
  function discard(subject: SessionLink, id: string) {
    recent.value = recent.value.filter((item) => item.id !== id || !sameSubject(item, subject))
    removeWaiting(subject, id)
  }
  function record(subject: SessionLink, result: CommandRecord, action?: string) {
    const previous = recent.value.find((item) => item.id === result.id && sameSubject(item, subject))
    const settled = operationSettled(result)
    // A late read or a manual review of an unknown result cannot replace a definite result.
    if (
      previous &&
      operationSettled(previous) &&
      (!settled || (result.state === 'unknown' && previous.state !== 'unknown'))
    )
      return false
    recent.value = [
      {
        ...previous,
        ...result,
        target: subject.target,
        threadId: subject.threadId,
        action: action ?? previous?.action,
      },
      ...recent.value.filter((item) => item !== previous),
    ].slice(0, LIMIT)
    if (settled) removeWaiting(subject, result.id)
    return settled
  }
  const pendingFor = (subject: SessionLink) => waiting.value.filter((item) => sameSubject(item, subject))
  const recordedFor = (subject: SessionLink) => recent.value.filter((item) => sameSubject(item, subject))
  const knows = (subject: SessionLink, id: string) =>
    pendingFor(subject).some((item) => item.id === id) || recordedFor(subject).some((item) => item.id === id)
  const exceedsLimit = (count = 1) => waiting.value.length + count > LIMIT

  function operationHistory(target: string, threadId?: string): OperationHistoryItem[] {
    const filter = (item: SessionLink) => item.target === target && (!threadId || item.threadId === threadId)
    const records = recent.value.filter(filter)
    if (kind === 'command') records.reverse()
    const missing = waiting.value.filter(
      (item) => filter(item) && !records.some((entry) => entry.id === item.id && sameSubject(entry, item)),
    )
    return [...records, ...missing.map((item) => ({ ...item, state: 'unknown' as const }))]
  }

  return { remember, record, discard, knows, pendingFor, recordedFor, exceedsLimit, operationHistory }
}
