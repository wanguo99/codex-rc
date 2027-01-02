import type { EnvironmentScope, SessionRef } from './scope'
import type { ThreadSummary } from './session'
import type { CommandRecord } from './operation'

export class PriorLifecycleOperationError extends Error {
  constructor() {
    super('请先核对上次会话操作。')
  }
}

export type LifecycleAction = 'rename' | 'archive' | 'unarchive' | 'delete'
export type MenuLifecycleAction = Exclude<LifecycleAction, 'archive'>
export type QuickLifecycleAction = Extract<LifecycleAction, 'rename' | 'delete'>
export type BatchLifecycleAction = Exclude<LifecycleAction, 'rename'>
export type LifecyclePermissions = { manage: boolean; delete: boolean; create: boolean }
export type DirectoryPage = EnvironmentScope & {
  items: { id: string; cwd: string }[]
  nextCursor: string | null
  complete: boolean
}
export type DirectoryTreeQuery = { directory: string | null; cursor: string | null }
export type DirectoryNode = { name: string; token: string }
export type DirectoryTreePage = EnvironmentScope & {
  cwd: string
  breadcrumbs: DirectoryNode[]
  items: DirectoryNode[]
  selectionToken: string | null
  nextCursor: string | null
}
export type DirectorySelection = { directoryId: string; directoryToken?: string }

export type LifecycleCommand =
  | ({ kind: 'create'; scope: EnvironmentScope } & DirectorySelection)
  | { kind: 'resume'; scope: SessionRef }
  | { kind: 'rename'; scope: SessionRef; archived: boolean; name: string }
  | { kind: 'archive' | 'unarchive'; scope: SessionRef }
  | { kind: 'delete'; scope: SessionRef; archived: boolean; confirmId: string; savedSideChatIds?: string[] }

export type DeleteDiagnostics = {
  reason: 'active_references' | 'attached_dependency' | 'occupied_elsewhere' | 'unverifiable' | null
  activeReferenceCount: number | null
  truncated: boolean
  items: {
    threadId: string
    title: string | null
    relation: 'self' | 'attached' | 'fork' | 'descendant'
    status: 'idle' | 'active' | 'notLoaded'
    persistent: boolean
    canInclude: boolean
  }[]
}

export type LifecycleSubject = { target: string; threadId: string | null }
export type LifecycleRecord = CommandRecord & { resourceId?: string; message?: string }

export function deleteBlockMessage(
  block: { reason: string; activeReferenceCount: number | null } | null | undefined,
) {
  if (!block) return undefined
  const messages: Record<string, string> = {
    active_references: '该会话仍在其他地方使用，暂不能删除。',
    occupied_elsewhere: '该会话或其关联会话正被其他地方使用，暂不能删除。',
    attached_dependency: '该会话仍有其他关联会话依赖，暂不能删除。',
    fork_dependency: '该会话历史仍被其他分支会话使用，暂不能删除。',
    unverifiable: '无法完整核对会话占用状态，暂不能删除。',
  }
  const message = Object.hasOwn(messages, block.reason) ? messages[block.reason] : messages.unverifiable
  const count = block.activeReferenceCount
  return count !== null && Number.isSafeInteger(count) && count > 0
    ? message + '已核验活跃引用：' + count + ' 个。'
    : message
}
export type LifecycleBatch = EnvironmentScope & {
  action: BatchLifecycleAction
  batchId: string
  items: { threadId: string; operationId: string }[]
}
export type LifecycleBatchResult = {
  threadId: string
  id: string
  batchId: string
  state: CommandRecord['state'] | 'skipped' | 'pending'
  reviewed?: boolean
  message?: string
}
export type BatchReceipt = {
  batch: LifecycleBatch
  results: LifecycleBatchResult[]
  unverifiable?: boolean
  checking: boolean
  error: string
}
export function batchItemSettled(item: LifecycleBatchResult) {
  return (
    item.state === 'skipped' ||
    item.state === 'confirmed' ||
    item.state === 'rejected' ||
    (item.state === 'unknown' && !!item.reviewed)
  )
}

export function lifecycleEligible(
  thread: Pick<
    ThreadSummary,
    | 'status'
    | 'activeTurnId'
    | 'needsAttention'
    | 'pendingUncertain'
    | 'pendingCount'
    | 'flags'
    | 'planReleasePending'
  >,
  action: LifecycleAction | 'resume',
  archived: boolean,
) {
  if (thread.planReleasePending) return false
  if (action === 'rename') return true
  if (action === 'unarchive') return archived
  if (action === 'archive' && archived) return false
  if (action === 'resume' && (archived || thread.status !== 'notLoaded')) return false
  return (
    (thread.status === 'idle' || thread.status === 'notLoaded') &&
    !thread.activeTurnId &&
    !thread.needsAttention &&
    !thread.pendingUncertain &&
    !thread.pendingCount &&
    !thread.flags.length
  )
}

export function lifecyclePermission(kind: LifecycleCommand['kind']): keyof LifecyclePermissions {
  if (kind === 'delete') return 'delete'
  if (kind === 'create') return 'create'
  return 'manage'
}

export function lifecycleSubject(command: LifecycleCommand): LifecycleSubject {
  return { target: command.scope.target, threadId: command.kind === 'create' ? null : command.scope.threadId }
}
