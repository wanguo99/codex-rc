import type { ContentField } from '../domain/session'
import type { EnvironmentSummary, CatalogQuery, CatalogPage } from '../domain/environment'
import type { IdentityContext, SessionRef, EnvironmentScope, EnvironmentVersions } from '../domain/scope'
import type { LiveTranscript } from '../liveTranscript'
import type {
  CommandControl,
  CommandRecord,
  SessionCommand,
  OperationHistoryItem,
  OperationHistoryQuery,
  OperationHistoryPage,
} from '../domain/operation'
import type { Limits, ModelCatalog, PermissionCatalog } from '../domain/usage'
import type { PreferencePort } from '../domain/preferences'
import type { ResumeEndpoint } from '../terminalResume'
import type {
  HistoryPage,
  ActivityPage,
  ItemContentPage,
  Pending,
  Answer,
  HistorySearchPage,
  SessionDetails,
  TaskSection,
  SessionTimes,
} from '../domain/session'
import type {
  DirectoryPage,
  DirectoryTreePage,
  DirectoryTreeQuery,
  LifecycleBatch,
  LifecycleBatchResult,
  LifecycleCommand,
  DeleteDiagnostics,
  LifecyclePermissions,
  LifecycleRecord,
  LifecycleSubject,
} from '../domain/lifecycle'

export type AuthState = {
  authenticated: boolean
  mustChangePassword: boolean
  promptLibraryAccess: boolean
  manageThreads: boolean
  deleteThreads: boolean
  accountTickets?: boolean
  accountRecovery?: boolean
  publicRegistration?: boolean
  manageUpdates?: boolean
  canOffboard?: boolean
  rememberDays?: number
  randomInitialPassword?: boolean
  identity: IdentityContext | null
  account?: {
    name: string
    roleLabel: string
    workspace?: string
    canChangePassword: boolean
    platformAdmin?: boolean
  }
}
export type LoginInput = { username: string; password: string; remember: boolean }
export type PendingSummary = {
  threadId: string
  title: string
  pendingKeys: string[]
  pendingCount: number
  pendingUncertain: boolean
  attached: boolean
  blockingAttention: boolean | null
}
export type PendingIndexSnapshot = EnvironmentScope & {
  revision: number
  complete: boolean
  items: PendingSummary[]
}

export type InteractionSnapshot = {
  attached: boolean
  needsAttention: boolean
  pendingUncertain: boolean
  permitted: boolean
  messagePermitted: boolean
  pending: Pending[]
  operations: CommandRecord[]
}
export type ConnectionIssue = 'update' | 'restart' | 'network'
export type WorkspaceEvent =
  | { kind: 'versions'; versions: EnvironmentVersions }
  | { kind: 'mutes'; revision: number }
  | { kind: 'disconnected'; issue: ConnectionIssue }
  | { kind: 'probing' }
  | { kind: 'responsive' }
  | ({ kind: 'transcript' } & LiveTranscript)
export type WorkspaceEvents = {
  close(): void
  selectTranscript(scope: SessionRef | null, activity: boolean, force?: boolean): void
}

export interface LifecyclePort {
  readCreationModels(scope: EnvironmentScope, signal: AbortSignal): Promise<ModelCatalog>
  readonly lifecycleBatchLimit: number
  readLifecyclePermissions(scope: EnvironmentScope, signal: AbortSignal): Promise<LifecyclePermissions>
  readDirectories(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal): Promise<DirectoryPage>
  createDirectory(
    scope: EnvironmentScope,
    input: { parent: string; name: string },
    signal: AbortSignal,
  ): Promise<DirectoryTreePage>
  browseDirectories(
    scope: EnvironmentScope,
    query: DirectoryTreeQuery,
    signal: AbortSignal,
  ): Promise<DirectoryTreePage>
  readDeleteDiagnostics(ref: SessionRef, archived: boolean, signal: AbortSignal): Promise<DeleteDiagnostics>
  readLifecycleOperations(subject: LifecycleSubject, signal: AbortSignal): Promise<LifecycleRecord[]>
  readLifecycleOperation(subject: LifecycleSubject, id: string, signal: AbortSignal): Promise<LifecycleRecord>
  submitLifecycle(command: LifecycleCommand, onId: (id: string) => void): Promise<LifecycleRecord>
  submitLifecycleBatch(batch: LifecycleBatch, archived: boolean): Promise<LifecycleBatchResult[]>
  readLifecycleBatch(batch: LifecycleBatch, signal: AbortSignal): Promise<LifecycleBatchResult[]>
  readResumeEndpoint(scope: EnvironmentScope, signal: AbortSignal): Promise<ResumeEndpoint>
}

export interface IdentityPort {
  readonly passwordEndpoint: string
  readonly promptEndpoint: '/api/v2/prompts'
  identity(signal: AbortSignal): Promise<AuthState>
  login(input: LoginInput): Promise<void>
}

export type TranscriptQuery = {
  archived: boolean
  cursor?: string
  singleAttempt?: boolean
  onBusy?: () => void
}

export interface WorkspaceReadPort {
  listEnvironments(signal: AbortSignal): Promise<EnvironmentSummary[]>
  scanCatalog(scope: EnvironmentScope): Promise<void>
  readActiveCatalog(target: string, signal: AbortSignal): Promise<CatalogPage>
  readTargetCatalog(target: string, query: CatalogQuery, signal: AbortSignal): Promise<CatalogPage>
  readCatalogPage(
    scope: EnvironmentScope,
    query: CatalogQuery,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<CatalogPage>
  readMessageTime(ref: SessionRef, archived: boolean, signal: AbortSignal): Promise<SessionTimes>
  readTranscript(ref: SessionRef, query: TranscriptQuery, signal: AbortSignal): Promise<HistoryPage>
  searchHistory(
    ref: SessionRef,
    query: { text: string; cursor: string | null; archived: boolean; keywords?: boolean },
    signal: AbortSignal,
  ): Promise<HistorySearchPage>
  readChildTranscript(
    ref: SessionRef,
    child: string,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<HistoryPage>
  readSessionDetails(ref: SessionRef, signal: AbortSignal, section?: TaskSection): Promise<SessionDetails>
  readCollaboration(
    ref: SessionRef,
    signal: AbortSignal,
  ): Promise<{
    mode: 'default' | 'plan' | null
    revision: string | null
    supported: boolean
  }>
  readActivity(
    ref: SessionRef,
    turnId: string,
    query: { archived: boolean; cursor?: string },
    signal: AbortSignal,
  ): Promise<ActivityPage>
  readItemContent(
    ref: SessionRef,
    turnId: string,
    itemId: string,
    query: { archived: boolean; field: ContentField; offset: number },
    signal: AbortSignal,
  ): Promise<ItemContentPage>
  readInteractions(ref: SessionRef, signal: AbortSignal): Promise<InteractionSnapshot>
  readOperationHistory(
    target: string,
    query: OperationHistoryQuery,
    signal: AbortSignal,
  ): Promise<OperationHistoryPage>
  reviewOperation(item: OperationHistoryItem, signal: AbortSignal): Promise<CommandRecord>
  readModels(ref: SessionRef, signal: AbortSignal): Promise<ModelCatalog>
  readProfiles(ref: SessionRef, signal: AbortSignal): Promise<PermissionCatalog>
  readLimits(scope: EnvironmentScope, signal: AbortSignal): Promise<Limits>
  readPendingIndex(
    scope: EnvironmentScope,
    signal: AbortSignal,
    onBusy?: () => void,
  ): Promise<PendingIndexSnapshot>
  subscribe(identity: IdentityContext, listener: (event: WorkspaceEvent) => void): WorkspaceEvents
}

export interface CommandPort extends Pick<WorkspaceReadPort, 'readInteractions' | 'readCollaboration'> {
  changeGoal(
    ref: SessionRef,
    change: import('../domain/session').GoalChange,
    onId: (id: string) => void,
  ): Promise<CommandRecord>
  submitInteraction(
    ref: SessionRef,
    key: string,
    answer: Answer & { contextVersion: string },
    onId: (id: string) => void,
  ): Promise<CommandRecord>
  readProjectDirectory(
    ref: SessionRef,
    signal: AbortSignal,
  ): Promise<{ cwd: string; version?: string | null }>
  uploadProjectFile(
    ref: SessionRef,
    file: File,
    directoryVersion: string,
    signal: AbortSignal,
    progress: (sent: number) => void,
  ): Promise<{ name: string; size: number; projectDirectoryVersion: string }>
  readCommandControl(ref: SessionRef, signal: AbortSignal): Promise<CommandControl>
  readCommand(ref: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord>
  submitCommand(ref: SessionRef, command: SessionCommand, onId: (id: string) => void): Promise<CommandRecord>
}

export type WorkspaceAdapter = WorkspaceReadPort & CommandPort & PreferencePort & LifecyclePort
