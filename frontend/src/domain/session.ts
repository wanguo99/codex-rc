export type SessionTimes = { lastMessageAt: number | null; lastInputAt: number | null }

export type TerminalSlot = {
  slot: number
  instance: string
  state: 'active' | 'idle' | 'unknown' | 'ended'
  confirmedAt: number
}

export interface ThreadSummary {
  id: string
  terminalSlots?: TerminalSlot[] | null
  title: string
  cwd: string
  model: string | null
  updatedAt: number
  initialCreatedAt?: number | null
  lastInputAt?: number | null
  lastMessageAt?: number | null
  recencyAt?: number | null
  reasoningEffort?: string | null
  collaborationMode?: 'plan' | 'default' | null
  modeRevision?: string | null
  goalRevision?: number
  proposalRevision?: string | null
  proposalPending?: boolean
  planRevision?: string | null
  planReportId?: string | null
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
  planReleasePending?: boolean
  activeTurnId: string | null
  activeTurnStartedAt?: number | null
  canSend: boolean
  lastMessage?: { role: 'user' | 'agent'; preview: string } | null
  lastAgentVersion?: string | null
}
export interface Item {
  id: string
  type: string
  imageLines?: number[] | null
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
  activityActions?: { type: 'read' | 'search' | 'listFiles'; text: string }[] | null
}
export interface Turn {
  retryProgress?: string | null
  failureMessage?: string | null
  id: string
  status: string
  actualModel?: string | null
  startedAt?: number | null
  completedAt?: number | null
  durationMs?: number | null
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
  contextVersion?: string | null
  dismissVersion?: string | null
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
  approvalSource?: 'subAgent' | null
  contextIssue?: 'missing' | 'oversize' | 'unsupported'
  environmentId?: string | null
  grantRoot?: string
}
export type Answer =
  | { dismiss: true; choice?: never; answers?: never }
  | { dismiss?: never; choice: string; answers?: never }
  | { dismiss?: never; choice?: never; answers: Record<string, string[]> }
export interface HistoryPage {
  prefetchOlder?: boolean
  turns: Turn[]
  nextCursor: string | null
}

export interface ActivityPage {
  items: Item[]
  nextCursor: string | null
}
export type ContentField = 'text' | 'output' | 'images'
export interface ItemContentPage {
  images?: (string | null)[] | null
  text: string
  nextOffset: number | null
}
export type HistorySearchPage = {
  matches: {
    turnId: string
    itemId: string
    role: string
    excerpt: string
    startedAtMs?: number | null
    completedAtMs?: number | null
  }[]
  scanned: number
  partialCount: number
  limitReached?: boolean
  nextCursor?: string | null
}
export type GoalChange = {
  change: 'create' | 'edit' | 'pause' | 'resume' | 'clear'
  replaceIfIdle?: true
  creationMode?: 'paused' | 'start'
  expectedUpdatedAt?: number
  expectedRevision?: string
  expectedModeRevision?: string
  expectedSwitchRevision?: string
  expectedProposalRevision?: string
  objective?: string
  useAttachment?: true
}
export type TaskSection = 'children' | 'goal' | 'plan'
export type PlanProposal = {
  text: string
  revision: string | null
  turnId: string
  itemId: string
  truncated: boolean
}
export type SessionDetails = {
  plan?: { turnId: string; steps: { step: string; status: string }[] } | null
  lastPlan?: SessionDetails['plan']
  planConfirmedAt?: number | null
  lastPlanConfirmedAt?: number | null
  planReportId?: string | null
  planIssue?: string | null
  proposal?: PlanProposal | null
  adoptedProposal?: PlanProposal | null
  proposalPending?: boolean
  moreChildren?: boolean
  hasGoals?: boolean
  attachmentSupported?: boolean
  creationModes?: boolean
  hasChildren?: boolean
  children: { id: string; title: string; role?: string | null; status?: string | null }[]
  goal: {
    objective: string
    attachment?: 'file' | 'unavailable' | null
    updatedAt?: number | null
    revision?: string | null
    timeUsedSeconds?: number | null
    status?: string | null
    tokensUsed?: number | null
    tokenBudget?: number | null
  } | null
  unavailable: boolean
}
export interface TokenBreakdown {
  totalTokens?: number
  inputTokens?: number
  outputTokens?: number
  cachedInputTokens?: number
  reasoningOutputTokens?: number
}
