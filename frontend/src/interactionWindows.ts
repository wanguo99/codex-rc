import type { SessionRef } from './domain/scope'
import type { Pending } from './domain/session'

export type RequestScopeStatus = 'ready' | 'waiting' | 'done' | 'gone'

export type RequestSource = {
  scope: SessionRef
  title: string
  environment?: string
  keys: readonly string[]
  revision: number
}

export type RequestWindowSnapshot = {
  pending: Pending[]
  needsAttention: boolean
  permitted: boolean
  messagePermitted: boolean
  complete: boolean
  blocked: boolean
}

export type PendingDraft = {
  values: Record<string, string>
  candidates: Record<string, string>
  choice?: string
}

// Repeated read-side snapshots can carry large commands, file changes and diffs.
// Preserve the previous immutable payload only when every JSON field is equal;
// keep key order conservative because response validation uses the full payload.
function samePayload(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (!a || !b || typeof a !== 'object' || typeof b !== 'object') return false
  if (Array.isArray(a) !== Array.isArray(b)) return false
  const left = Object.keys(a)
  const right = Object.keys(b)
  if (left.length !== right.length) return false
  return left.every(
    (key, i) =>
      key === right[i] &&
      samePayload((a as Record<string, unknown>)[key], (b as Record<string, unknown>)[key]),
  )
}

export function reuseInteractionSnapshot(
  previous: RequestWindowSnapshot | null,
  next: RequestWindowSnapshot,
): RequestWindowSnapshot {
  if (!previous) return next
  const byKey = new Map(previous.pending.map((request) => [request.key, request]))
  const pending = next.pending.map((request) => {
    const old = byKey.get(request.key)
    return old && samePayload(old, request) ? old : request
  })
  if (
    previous.needsAttention === next.needsAttention &&
    previous.permitted === next.permitted &&
    previous.messagePermitted === next.messagePermitted &&
    previous.complete === next.complete &&
    previous.blocked === next.blocked &&
    pending.length === previous.pending.length &&
    pending.every((request, i) => request === previous.pending[i])
  )
    return previous
  return { ...next, pending }
}

export function sameRequestKeys(a: readonly string[], b: readonly string[]) {
  return a.length === b.length && a.every((key, i) => key === b[i])
}
