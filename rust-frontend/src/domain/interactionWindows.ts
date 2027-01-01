import type { SessionRef } from './scope'
import type { Pending, Question } from './session'

export type RequestScopeStatus = 'preview' | 'ready' | 'waiting' | 'done' | 'gone'

export type RequestSource = {
  scope: SessionRef
  title: string
  environment: string
  keys: readonly string[]
  revision: number
  uncertain?: boolean
  hints?: readonly string[]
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
export const UNKNOWN_INTERACTION = '操作结果待核对，请勿重复提交。'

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
  confirmed?: Set<string>
  dismissed?: Set<string>
}

export type InteractionCard = { key: string; request: Pending; batch?: Question[] }

// A blocking JSON-RPC request has one response. Its per-question keys are
// confined to the view. Preflight and submission always use the full request.
export function interactionCards(request: Pending, draft?: PendingDraft): InteractionCard[] {
  const batch = request.questions
  if (
    request.method !== 'item/tool/requestUserInput' ||
    !batch ||
    batch.length < 2 ||
    !draft ||
    interactionIssue(request)
  )
    return [{ key: request.key, request }]
  return batch.flatMap((q, index) =>
    draft.confirmed?.has(q.id) || draft.dismissed?.has(q.id)
      ? []
      : [
          {
            key: JSON.stringify([request.key, q.id]),
            request: {
              ...request,
              questions: [q],
              title: request.title + ' · ' + (index + 1) + '/' + batch.length,
            },
            batch,
          },
        ],
  )
}

// The last visible question uses the existing request-level close/reopen path.
export function dismissQuestion(card: InteractionCard, draft?: PendingDraft) {
  const id = card.request.questions?.[0]?.id
  if (!card.batch || !draft || !id) return false
  if (!card.batch.some((q) => q.id !== id && !draft.confirmed?.has(q.id) && !draft.dismissed?.has(q.id)))
    return false
  draft.dismissed ??= new Set()
  draft.dismissed.add(id)
  return true
}

export function validContextVersion(version: unknown): version is string {
  return typeof version === 'string' && /^[0-9a-f]{64}$/.test(version)
}

export function canDismissAsync(request?: Pending) {
  return (
    request?.method === 'agentMessage/asyncQuestion' &&
    request.blocking === false &&
    request.questions?.length === 1 &&
    validContextVersion(request.dismissVersion) &&
    !interactionPayloadIssue(request)
  )
}

// A refreshed dismissal token must not invalidate an otherwise identical answer.
export function sameAnswerRequest(left: Pending, right: Pending) {
  const payload = (item: Pending) => JSON.stringify({ ...item, dismissVersion: undefined })
  return payload(left) === payload(right)
}

export function interactionIssue(request: Pending) {
  if (request.method === 'mcpServer/elicitation/request' && request.approvalKind !== 'mcpTool')
    return '此 MCP 请求需要在原 Codex 客户端处理。'
  if (!validContextVersion(request.contextVersion))
    return canDismissAsync(request) ? '当前暂不能作答。' : '缺少有效的请求版本，请刷新后核对或返回原终端。'
  return interactionPayloadIssue(request)
}
function interactionPayloadIssue(request: Pending) {
  const unsupported = '无法核验此请求，请在原终端处理。'
  // A signed but truncated approval cannot authorize even a negative decision.
  // A command with missing details may still offer an explicit refusal.
  if (
    !request.key ||
    request.contextIssue === 'unsupported' ||
    request.contextIssue === 'oversize' ||
    (request.method === 'item/fileChange/requestApproval' &&
      (request.contextIncomplete || request.contextIssue === 'missing')) ||
    request.approvalKind === 'unknown'
  )
    return unsupported
  switch (request.method) {
    case 'mcpServer/elicitation/request':
      return request.contextIncomplete ||
        request.questions?.length ||
        !request.options.includes('accept') ||
        !request.options.includes('cancel') ||
        request.options.some((v) => !['accept', 'acceptForSession', 'acceptAlways', 'cancel'].includes(v))
        ? unsupported
        : ''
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

// A transient delivery block may clear without changing what the user saw.
// Keep the answer only if the signed context and its actual content still match.
export function sameDraftContext(before: Pending, after: Pending) {
  if (
    before.contextVersion !== after.contextVersion ||
    (!after.contextVersion && before.dismissVersion !== after.dismissVersion)
  )
    return false
  const content = ({ dismissVersion, submitted, responseDisabled, ...rest }: Pending) => rest
  return samePayload(content(before), content(after))
}

// Only the pending detail itself failed verification. A receipt or control
// read failure cannot tell us whether the native request still exists.
export class InteractionUnavailable extends Error {
  constructor(cause: unknown) {
    super('暂时无法作答，请重新核验。', { cause })
  }
}

// No operation was dispatched. Both surfaces reload the latest snapshot
// in their submit finalizer, without replaying the previous decision.
export class InteractionChanged extends Error {
  constructor() {
    super('本次操作未发送，请按最新内容操作。')
  }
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
    pending.every(
      (request, i) =>
        request === previous.pending[i] &&
        previous.drafts?.get(request.key) === next.drafts?.get(request.key),
    )
  )
    return previous
  return { ...next, pending }
}

export function sameRequestKeys(a: readonly string[], b: readonly string[]) {
  return a.length === b.length && a.every((key, i) => key === b[i])
}
