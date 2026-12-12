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
  drafts?: ReadonlyMap<string, PendingDraft>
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
  changed?: boolean
  reusable?: Record<string, string>
  receiptNotice?: string
}

export function validContextVersion(version: unknown): version is string {
  return typeof version === 'string' && /^[0-9a-f]{64}$/.test(version)
}

export function interactionIssue(request: Pending) {
  if (!validContextVersion(request.contextVersion)) return '缺少有效的请求版本，请刷新后核对或返回原终端。'
  const unsupported = '无法核验此请求，请在原终端处理。'
  if (!request.key || request.contextIssue === 'unsupported' || request.approvalKind === 'unknown')
    return unsupported
  switch (request.method) {
    case 'item/commandExecution/requestApproval':
    case 'item/fileChange/requestApproval':
    case 'item/permissions/requestApproval':
      return request.questions?.length ||
        !request.options.length ||
        request.options.some(
          (choice) => !['accept', 'acceptForSession', 'decline', 'cancel'].includes(choice),
        )
        ? unsupported
        : ''
    case 'item/tool/requestUserInput':
    case 'agentMessage/asyncQuestion': {
      const questions = request.questions ?? []
      return request.options.length ||
        request.contextIncomplete ||
        !questions.length ||
        questions.some((item) => !item.id || !item.question) ||
        new Set(questions.map((item) => item.id)).size !== questions.length
        ? unsupported
        : ''
    }
    default:
      return unsupported
  }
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
