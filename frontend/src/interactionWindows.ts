import type { SessionRef } from './domain/scope'
import type { Pending } from './domain/session'

export type RequestScopeStatus = 'ready' | 'waiting' | 'done' | 'gone'

export type RequestSource = {
  scope: SessionRef
  title: string
  environment?: string
  keys: readonly string[]
  revision: number
  uncertain?: boolean
}

export type RequestWindowSnapshot = {
  pending: Pending[]
  needsAttention: boolean
  permitted: boolean
  messagePermitted: boolean
  complete: boolean
  blocked: boolean
}

export const APPROVAL_EAGER_TEXT_CHARS = 8192
export const INTERACTION_REFRESH_MS = 3000

export function questionSummary(request?: Pending): string {
  const text = request?.questions?.[0]?.question ?? ''
  const chars = Array.from(text.slice(0, 256).replace(/\s+/g, ' ').trim())
  const summary = chars.slice(0, 84).join('')
  return text.length > 256 || chars.length > 84 ? summary + '…' : summary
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

export function reusePendingRequests(previous: readonly Pending[], next: Pending[]): Pending[] {
  const byKey = new Map(previous.map((request) => [request.key, request]))
  return next.map((request) => {
    const old = byKey.get(request.key)
    return old && samePayload(old, request) ? old : request
  })
}

export function reuseInteractionSnapshot(
  previous: RequestWindowSnapshot | null,
  next: RequestWindowSnapshot,
): RequestWindowSnapshot {
  if (!previous) return next
  const pending = reusePendingRequests(previous.pending, next.pending)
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
