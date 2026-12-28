import { request } from '../http/client'
import type { ApiSchema as Schema } from './schema'
import type { ResumeEndpoint } from '../../domain/terminalResume'
import { lifecycleRecord, batchResults } from '../operationReceipts'
import type { EnvironmentScope, SessionRef } from '../../domain/scope'
import {
  lifecycleSubject,
  type LifecycleBatch,
  type LifecycleCommand,
  type LifecycleSubject,
} from '../../domain/lifecycle'
import { get, targetPath, threadPath, checkThread } from './requests'
import { readOperation, submitOperation } from './operations'
import type { PendingIndexPort } from '../../ports/interactions'
import type { EnvironmentPort } from '../../ports/environment'

export async function readLifecyclePermissions(
  this: EnvironmentPort & PendingIndexPort,
  scope: EnvironmentScope,
  signal: AbortSignal,
) {
  const environments = await this.listEnvironments(signal)
  const permitted = environments.some(
    (env) => env.target === scope.target && env.manageable && env.connection === 'online',
  )
  if (permitted) await this.readPendingIndex(scope, signal)
  return { manage: permitted, create: permitted, delete: permitted }
}

export async function readResumeEndpoint(
  this: PendingIndexPort,
  scope: EnvironmentScope,
  signal: AbortSignal,
): Promise<ResumeEndpoint> {
  const status = await get<Schema<'ConnectionStatus'>>(targetPath(scope.target) + '/status', signal)
  if (
    status.targetId !== scope.target ||
    status.binding?.targetId !== scope.target ||
    !status.binding.socketPath
  )
    throw new Error('连接已变化或 Socket 不可用。')
  const { sshPlatform, socketPath } = status.binding
  await this.readPendingIndex(scope, signal)
  if (sshPlatform === 'windows' && socketPath === 'windows-default') return { kind: 'windows-default' }
  if (sshPlatform !== 'windows' && socketPath.startsWith('/')) return { kind: 'unix', path: socketPath }
  throw new Error('连接的 Socket 路径无效。')
}

export async function readDeleteDiagnostics(ref: SessionRef, archived: boolean, signal: AbortSignal) {
  const query = new URLSearchParams({ archived: String(archived), epoch: ref.epoch })
  const result = await get<Schema<'DeleteDiagnosticsView'>>(
    threadPath(ref) + '/delete-diagnostics?' + query,
    signal,
  )
  checkThread(ref, result, '会话或连接已变化。')
  return result
}

export async function readLifecycleOperations(subject: LifecycleSubject, signal: AbortSignal) {
  const query = subject.threadId === null ? '' : '?' + new URLSearchParams({ threadId: subject.threadId })
  const result = await get<Schema<'OperationList'>>(
    targetPath(subject.target) + '/operations' + query,
    signal,
  )
  return result.items
    .filter((item) =>
      subject.threadId === null ? item.action === 'create' : item.threadId === subject.threadId,
    )
    .map((item) => lifecycleRecord(item, item.operationId, subject))
}

export async function readLifecycleOperation(subject: LifecycleSubject, id: string, signal: AbortSignal) {
  const value = await readOperation(subject.target, id, signal)
  return lifecycleRecord(value, id, subject)
}

export async function submitLifecycle(command: LifecycleCommand, onId: (id: string) => void) {
  const { scope, kind } = command
  const subject = lifecycleSubject(command)
  let path = '/api/v2' + targetPath(scope.target) + '/threads'
  if (subject.threadId !== null) path += '/' + encodeURIComponent(subject.threadId)
  if (kind !== 'create' && kind !== 'delete') path += '/' + kind
  const fields =
    kind === 'create'
      ? { cwd: command.directoryId, directoryToken: command.directoryToken }
      : kind === 'rename'
        ? { name: command.name.trim(), archived: command.archived }
        : kind === 'delete'
          ? {
              confirmId: command.confirmId,
              archived: command.archived,
              savedSideChatIds: command.savedSideChatIds,
            }
          : {}
  const { id, value } = await submitOperation(
    path,
    scope,
    fields,
    onId,
    kind === 'delete' ? 'DELETE' : 'POST',
  )
  if (value.action !== kind) throw new Error('操作类型不匹配。')
  return lifecycleRecord(value, id, subject)
}

export async function submitLifecycleBatch(batch: LifecycleBatch, archived: boolean) {
  const { target, epoch, batchId, action, items } = batch
  const body = {
    connectionEpoch: epoch,
    batchId,
    action,
    items: items.map((item) => ({ ...item, archived })),
    confirmed: true as const,
  }
  const result = await request<Schema<'BatchResult'>>(
    '/api/v2' + targetPath(target) + '/batch',
    body satisfies Schema<'BatchBody'>,
    'POST',
    AbortSignal.timeout(100_000),
  )
  return batchResults(batch, result)
}

export async function readLifecycleBatch(batch: LifecycleBatch, signal: AbortSignal) {
  const path = '/api/v2' + targetPath(batch.target) + '/batches/' + encodeURIComponent(batch.batchId)
  const result = await request<Schema<'BatchResult'>>(path, undefined, 'GET', signal, false)
  return batchResults(batch, result)
}
