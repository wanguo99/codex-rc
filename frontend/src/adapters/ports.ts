import type { ContentField } from '../domain/session'
import type { EnvironmentPort } from '../ports/environment'
import type { CatalogQuery, CatalogPage } from '../domain/environment'
import type { SessionRef, EnvironmentScope } from '../domain/scope'
import type { UpdatePort } from '../ports/updates'
import type { NotificationPort } from '../ports/notifications'
import type { AppearancePort } from '../ports/appearance'
import type { ReadingPort } from '../ports/reading'
import type { RecoveryPort } from '../ports/recovery'
import type { RealtimePort } from '../ports/realtime'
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

export type TranscriptQuery = {
  archived: boolean
  cursor?: string
  singleAttempt?: boolean
  onBusy?: () => void
}

export interface WorkspaceReadPort extends EnvironmentPort, RealtimePort {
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
  uploadProjectFile(
    ref: SessionRef,
    file: File,
    signal: AbortSignal,
    progress: (sent: number) => void,
  ): Promise<{ name: string; size: number }>
  readCommandControl(ref: SessionRef, signal: AbortSignal): Promise<CommandControl>
  readCommand(ref: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord>
  submitCommand(ref: SessionRef, command: SessionCommand, onId: (id: string) => void): Promise<CommandRecord>
}

export type WorkspaceAdapter = WorkspaceReadPort &
  CommandPort &
  PreferencePort &
  LifecyclePort & {
    readonly recovery: RecoveryPort
    readonly appearance: AppearancePort
    readonly reading: ReadingPort
    readonly notifications: NotificationPort
    readonly updates: UpdatePort
  }
