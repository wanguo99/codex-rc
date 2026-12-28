import type { Ref } from 'vue'
import type { SessionRowRef as Row } from '../catalog'
import type { DirectorySource } from '../directories'
import type {
  LifecycleAction,
  LifecycleCommand,
  LifecycleRecord,
  LifecycleSubject,
} from '../../domain/lifecycle'
import type { CommandControl } from '../../domain/operation'
import type { EnvironmentScope, SessionRef } from '../../domain/scope'
import type { ModelCatalog, ModelChoice } from '../../domain/usage'
import type { ResumeEndpoint } from '../../domain/terminalResume'

// Views receive scoped actions, never the workspace adapter or the operation journal.
export interface SessionActions {
  busy: Readonly<Ref<boolean>>
  pendingFor(subject: LifecycleSubject): { id: string; action?: string }[]
  submit(
    command: LifecycleCommand,
    current: () => boolean,
    eligible?: () => boolean,
    onConfirmed?: (receipt: LifecycleRecord) => void,
  ): Promise<LifecycleRecord | null>
  inspect(subject: LifecycleSubject, current: () => boolean): Promise<LifecycleRecord[]>
}

export type SessionManagementOptions = {
  lifecycle: SessionActions
  archived: Readonly<Ref<boolean>>
  batchBusy: Readonly<Ref<boolean>>
  selected: Readonly<Ref<SessionRef | null>>
  current: Readonly<Ref<Row | undefined>>
  currentRow: (scope: SessionRef) => Row | undefined
  lifecycleScopeAvailable: (scope: EnvironmentScope) => boolean
  lifecycleCurrent: (scope: EnvironmentScope) => boolean
  canManage: () => boolean
  canDelete: () => boolean
  closeQuickActions: () => void
  identityCurrent: (signal?: AbortSignal) => boolean
  verifyClipboard: (signal: AbortSignal) => Promise<boolean>
  readResumeEndpoint: (scope: EnvironmentScope, signal: AbortSignal) => Promise<ResumeEndpoint>
  readCreationModels: (scope: EnvironmentScope, signal: AbortSignal) => Promise<ModelCatalog>
  applyModel: (settings: ModelChoice) => Promise<boolean | undefined>
  notSent: DirectorySource['notSent']
  readDirectories: DirectorySource['read']
  createDirectory: DirectorySource['mkdir']
  browseDirectories: DirectorySource['browse']
  createTargets: Readonly<Ref<(EnvironmentScope & { label: string })[]>>
  selectedEnvironment: Readonly<Ref<string>>
  applyLifecycleResult: (scope: SessionRef, action: LifecycleAction) => void
  openLifecycleResult: (scope: EnvironmentScope, result: LifecycleRecord, threadId?: string) => void
  sameSelection: (scope: SessionRef) => boolean
  control: Readonly<Ref<CommandControl | null>>
  refreshCommandControl: (force: boolean) => Promise<void>
  schedule: () => void
}
