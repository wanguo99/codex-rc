import type { components } from './generated-api'

export interface ThreadSummary {
  id: string
  title: string
  cwd: string
  model: string | null
  updatedAt: number
  lastInputAt?: number | null
  lastMessageAt?: number | null
  recencyAt?: number | null
  reasoningEffort?: string | null
  modelProvider?: string | null
  permissionProfile?: string | null
  serviceTier?: string | null
  gitBranch?: string | null
  actualModel?: string | null
  contextRemainingPercent?: number | null
  tokenUsage?: {
    last?: TokenBreakdown
    total?: TokenBreakdown
    modelContextWindow?: number | null
    observedAt?: number
  } | null
  source: string
  status: string
  flags: string[]
  pendingCount: number
  pendingKeys?: string[]
  needsAttention: boolean
  blockingAttention?: boolean | null
  pendingUncertain?: boolean
  attached: boolean
  attachNote: string
  activeTurnId: string | null
  activeTurnStartedAt?: number | null
  canSend: boolean
  lastMessage?: { role: 'user' | 'agent'; preview: string } | null
  lastAgentVersion?: string | null
}
export interface Item {
  id: string
  type: string
  clientId?: string | null
  status?: string
  text?: string
  output?: string
  exitCode?: number | null
  durationMs?: number | null
  startedAtMs?: number | null
  completedAtMs?: number | null
  truncatedText?: boolean
  truncatedOutput?: boolean
}
export interface Turn {
  id: string
  status: string
  actualModel?: string | null
  startedAt?: number | null
  completedAt?: number | null
  items: Item[]
  truncatedItems?: boolean
  hasActivity?: boolean
  cachedActivityCount?: number | null
}
export interface Question {
  id: string
  header: string
  question: string
  isOther?: boolean
  isSecret?: boolean
  options?: { label: string; description: string }[] | null
}
export interface Pending {
  key: string
  method: string
  title: string
  reason: string
  submitted: boolean
  responseDisabled?: boolean
  options: string[]
  command?: string
  cwd?: string
  networkContext?: unknown
  permissions?: unknown
  questions?: Question[]
  blocking?: boolean
  fileChanges?: string
  diff?: string
  contextIncomplete?: boolean
  approvalKind?: string
  contextIssue?: 'missing' | 'oversize' | 'unsupported'
  environmentId?: string | null
  grantRoot?: string
}
export interface ThreadDetail extends ThreadSummary {
  turns: Turn[]
  pending: Pending[]
  historyCursor: string | null
  historyTruncated?: boolean
}
export interface State {
  connected: boolean
  revision: number
  epoch?: string
  usageRevision?: number
  preferencesRevision?: number
  catalogRevision?: number
  restricted: boolean
  threads: ThreadSummary[]
}
export interface Answer {
  choice?: string
  answers?: Record<string, string[]>
}
export interface HistoryPage {
  turns: Turn[]
  nextCursor: string | null
}

export interface TokenBreakdown {
  totalTokens?: number
  inputTokens?: number
  outputTokens?: number
  cachedInputTokens?: number
  reasoningOutputTokens?: number
}

export type WireState = components['schemas']['StateResponse']
export type WireThread = components['schemas']['ThreadSummary']
export type WireDetail = components['schemas']['ThreadDetail']
export function normalizeThread(wire: WireThread): ThreadSummary {
  if (
    !wire ||
    typeof wire.id !== 'string' ||
    typeof wire.title !== 'string' ||
    typeof wire.cwd !== 'string' ||
    !Array.isArray(wire.flags) ||
    !Number.isInteger(wire.pendingCount) ||
    (wire.pendingKeys !== undefined &&
      (!Array.isArray(wire.pendingKeys) || !wire.pendingKeys.every((key) => typeof key === 'string'))) ||
    typeof wire.needsAttention !== 'boolean' ||
    typeof wire.canSend !== 'boolean'
  )
    throw new Error('会话数据格式不兼容。')
  const preview = wire.lastMessage
  return {
    ...wire,
    model: wire.model ?? null,
    status: wire.status ?? 'unknown',
    activeTurnId: wire.activeTurnId ?? null,
    tokenUsage: wire.tokenUsage as ThreadSummary['tokenUsage'],
    lastMessage:
      preview && (preview.role === 'user' || preview.role === 'agent')
        ? { role: preview.role, preview: preview.preview }
        : null,
  }
}
export function normalizeState(wire: WireState): State {
  if (
    !wire ||
    typeof wire.epoch !== 'string' ||
    !Number.isInteger(wire.revision) ||
    wire.revision < 0 ||
    typeof wire.connected !== 'boolean' ||
    typeof wire.restricted !== 'boolean' ||
    !Array.isArray(wire.threads)
  )
    throw new Error('后台状态格式不兼容。')
  const threads = wire.threads.map(normalizeThread)
  if (new Set(threads.map((thread) => thread.id)).size !== threads.length)
    throw new Error('会话快照标识重复。')
  return { ...wire, threads }
}
export function normalizeDetail(wire: WireDetail): ThreadDetail {
  if (!Array.isArray(wire.turns) || !Array.isArray(wire.pending)) throw new Error('会话详情格式不兼容。')
  return {
    ...normalizeThread(wire),
    turns: wire.turns as unknown as Turn[],
    pending: wire.pending as unknown as Pending[],
    historyCursor: wire.historyCursor ?? null,
    historyTruncated: wire.historyTruncated,
  }
}
