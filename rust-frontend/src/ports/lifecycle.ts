import type { EnvironmentScope, SessionRef } from '../domain/scope'
import type { ModelCatalog } from '../domain/usage'
import type { ResumeEndpoint } from '../domain/terminalResume'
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
