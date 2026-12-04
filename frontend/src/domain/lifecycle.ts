import type { EnvironmentScope, SessionRef } from './scope'
import type { ThreadSummary } from './session'
import type { CommandRecord } from './operation'

export type LifecycleAction = 'rename' | 'archive' | 'unarchive' | 'delete'
export type BatchLifecycleAction = Exclude<LifecycleAction, 'rename'>
export type LifecyclePermissions = { manage: boolean; delete: boolean; create: boolean }
export type DirectoryPage = EnvironmentScope & {
  items: { id: string; cwd: string }[]
  nextCursor: string | null
  complete: boolean
}

export type LifecycleCommand =
  | { kind: 'create'; scope: EnvironmentScope; directoryId: string }
  | { kind: 'resume'; scope: SessionRef }
  | { kind: 'rename'; scope: SessionRef; archived: boolean; name: string }
  | { kind: 'archive' | 'unarchive'; scope: SessionRef }
  | { kind: 'delete'; scope: SessionRef; archived: boolean; confirmId: string }

export type LifecycleSubject = { target: string; threadId: string | null }
export type LifecycleRecord = CommandRecord & { resourceId?: string }
export type LifecycleBatchItem = { threadId: string; operationId: string; archived: boolean }
export type LifecycleBatchResult = {
  threadId: string
  id?: string
  state: CommandRecord['state'] | 'skipped'
  message?: string
}

export function lifecycleEligible(
  thread: Pick<
    ThreadSummary,
    'status' | 'activeTurnId' | 'needsAttention' | 'pendingUncertain' | 'pendingCount' | 'flags'
  >,
  action: LifecycleAction | 'resume',
  archived: boolean,
) {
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
