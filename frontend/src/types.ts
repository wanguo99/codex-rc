export interface ThreadSummary {
  id: string
  title: string
  cwd: string
  model: string | null
  updatedAt: number
  reasoningEffort?: string | null
  modelProvider?: string | null
  serviceTier?: string | null
  gitBranch?: string | null
  actualModel?: string | null
  tokenUsage?: { last?: TokenBreakdown; total?: TokenBreakdown; modelContextWindow?: number | null } | null
  source: string
  status: string
  flags: string[]
  pendingCount: number
  needsAttention: boolean
  attached: boolean
  attachNote: string
  activeTurnId: string | null
  canSend: boolean
  lastMessage?: { role: 'user' | 'agent'; preview: string } | null
  lastAgentVersion?: string | null
}
export interface Item {
  id: string
  type: string
  status?: string
  text?: string
  output?: string
  exitCode?: number | null
  durationMs?: number | null
  truncatedText?: boolean
  truncatedOutput?: boolean
}
export interface Turn {
  id: string
  status: string
  startedAt?: number | null
  completedAt?: number | null
  items: Item[]
  truncatedItems?: boolean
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
  grantRoot?: string
}
export interface ThreadDetail extends ThreadSummary {
  turns: Turn[]
  pending: Pending[]
  historyCursor: string | null
}
export interface State {
  connected: boolean
  revision: number
  epoch?: string
  usageRevision?: number
  preferencesRevision?: number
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
