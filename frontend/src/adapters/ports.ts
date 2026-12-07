import type {
  EnvironmentSummary,
  EnvironmentCatalogResult,
  CatalogQuery,
  CatalogPage,
} from '../domain/environment'
import type { IdentityContext, SessionRef, EnvironmentScope, EnvironmentVersions } from '../domain/scope'
import type { LiveTranscript } from '../liveTranscript'
import type {
  CommandControl,
  CommandRecord,
  SessionCommand,
  OperationHistoryQuery,
  OperationHistoryPage,
} from '../domain/operation'
import type { Limits, ModelCatalog, PermissionCatalog } from '../domain/usage'
import type { PreferencePort } from '../domain/preferences'
import type {
  HistoryPage,
  ActivityPage,
  ItemContentPage,
  Pending,
  Answer,
  HistorySearchPage,
  SessionDetails,
} from '../domain/session'
import type {
  DirectoryPage,
  BatchLifecycleAction,
  LifecycleBatchItem,
  LifecycleBatchResult,
  LifecycleCommand,
  LifecyclePermissions,
  LifecycleRecord,
  LifecycleSubject,
} from '../domain/lifecycle'

export type AuthState = {
  deviceId?: string
  authenticated: boolean
  method: 'password' | 'token' | 'ssh'
  mustChangePassword: boolean
  promptLibraryAccess: boolean
  manageThreads: boolean
  deleteThreads: boolean
  canUseLocal?: boolean
  tabSessions?: boolean
  supportTickets?: boolean
  accountTickets?: boolean
  accountRecovery?: boolean
  publicRegistration?: boolean
  canOffboard?: boolean
  rememberDays?: number
  randomInitialPassword?: boolean
  identity: IdentityContext | null
  account?: {
    name: string
    roleLabel: string
    workspace?: string
    canDevices: boolean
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
export type WorkspaceEvent =
  | { kind: 'versions'; versions: EnvironmentVersions }
  | { kind: 'disconnected' }
  | ({ kind: 'transcript' } & LiveTranscript)
export type WorkspaceEvents = {
  close(): void
  selectTranscript(scope: SessionRef | null, force?: boolean): void
}

export interface LifecyclePort {
  readonly lifecycleBatchLimit: number
  readLifecyclePermissions(scope: EnvironmentScope, signal: AbortSignal): Promise<LifecyclePermissions>
  readDirectories(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal): Promise<DirectoryPage>
  readLifecycleOperations(subject: LifecycleSubject, signal: AbortSignal): Promise<LifecycleRecord[]>
  readLifecycleOperation(subject: LifecycleSubject, id: string, signal: AbortSignal): Promise<LifecycleRecord>
  submitLifecycle(command: LifecycleCommand, onId: (id: string) => void): Promise<LifecycleRecord>
  submitLifecycleBatch?(
    scope: EnvironmentScope,
    action: BatchLifecycleAction,
    items: LifecycleBatchItem[],
  ): Promise<LifecycleBatchResult[]>
  readResumeSocket(scope: EnvironmentScope, signal: AbortSignal): Promise<string>
}

export interface IdentityPort {
  readonly passwordEndpoint: string
  readonly promptEndpoint: '/api/v2/prompts'
  identity(signal: AbortSignal): Promise<AuthState>
  login(input: LoginInput): Promise<void>
  pair?(code: string, remember: boolean): Promise<void>
  clearIdentity(): void
}

export interface WorkspaceReadPort {
  readonly environmentLabels: boolean
  readonly archivedHistorySearch: boolean
  listEnvironments(signal: AbortSignal): Promise<EnvironmentSummary[]>
  scanCatalog(scope: EnvironmentScope): Promise<void>
  loadCatalog(query: CatalogQuery, signal: AbortSignal): Promise<EnvironmentCatalogResult[]>
  loadInitialCatalog?(
    targets: string[],
    query: CatalogQuery,
    signal: AbortSignal,
    ready: (page: CatalogPage) => Promise<void>,
  ): Promise<EnvironmentCatalogResult[]>
  readCatalogPage(
    scope: EnvironmentScope,
    query: CatalogQuery,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<CatalogPage>
  readTranscript(
    ref: SessionRef,
    query: { archived: boolean; cursor?: string },
    signal: AbortSignal,
  ): Promise<HistoryPage>
  searchHistory(
    ref: SessionRef,
    query: { text: string; cursor: string | null; archived: boolean },
    signal: AbortSignal,
  ): Promise<HistorySearchPage>
  readSessionDetails(ref: SessionRef, signal: AbortSignal): Promise<SessionDetails>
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
    query: { archived: boolean; field: 'text' | 'output'; offset: number },
    signal: AbortSignal,
  ): Promise<ItemContentPage>
  readInteractions(ref: SessionRef, signal: AbortSignal): Promise<InteractionSnapshot>
  readOperationHistory(
    target: string,
    query: OperationHistoryQuery,
    signal: AbortSignal,
  ): Promise<OperationHistoryPage>
  reviewOperation(subject: LifecycleSubject, id: string, signal: AbortSignal): Promise<CommandRecord>
  readModels(ref: SessionRef, signal: AbortSignal): Promise<ModelCatalog>
  readProfiles(ref: SessionRef, signal: AbortSignal): Promise<PermissionCatalog>
  readLimits(scope: EnvironmentScope, signal: AbortSignal): Promise<Limits>
  readPendingIndex(scope: EnvironmentScope, signal: AbortSignal): Promise<PendingIndexSnapshot>
  subscribe(identity: IdentityContext, listener: (event: WorkspaceEvent) => void): WorkspaceEvents
}

export interface CommandPort extends Pick<WorkspaceReadPort, 'readInteractions'> {
  submitInteraction(
    ref: SessionRef,
    key: string,
    answer: Answer,
    onId: (id: string) => void,
  ): Promise<CommandRecord>
  readCommandControl(ref: SessionRef, signal: AbortSignal): Promise<CommandControl>
  readCommand(ref: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord>
  submitCommand(ref: SessionRef, command: SessionCommand, onId: (id: string) => void): Promise<CommandRecord>
}

export type WorkspaceAdapter = IdentityPort & WorkspaceReadPort & CommandPort & PreferencePort & LifecyclePort
