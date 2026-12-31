import { onlineManagedTarget } from '../../domain/environment'
import { ApiError } from '../../shared/requestFailure'
import { uploadFile } from '../http/client'
import type { ApiSchema as Schema } from './schema'
import { validContextVersion } from '../../domain/interactionWindows'
import { normalizeThread } from './sessions'
import { readInteractionRequests } from './interactions'
import { operationRecord } from '../operationReceipts'
import type { InteractionSnapshot } from '../../ports/commands'
import { sessionConnectionChanged, type SessionRef } from '../../domain/scope'
import type { CommandControl, CommandRecord, SessionCommand } from '../../domain/operation'
import type { Answer } from '../../domain/session'
import { get, getWorkspace, targetPath, threadPath, checkThread } from './requests'
import { readOperation, submitOperation } from './operations'
import type { EnvironmentPort } from '../../ports/environment'

export async function changeGoal(
  ref: SessionRef,
  change: import('../../domain/session').GoalChange,
  onId: (id: string) => void,
) {
  const path = '/api/v2' + threadPath(ref) + '/goal'
  const { id, value } = await submitOperation(path, ref, change, onId, 'PATCH')
  return { ...operationRecord(value, id, ref, 'goal'), goalStart: value.goalStart ?? undefined }
}

export async function readCollaboration(ref: SessionRef, signal: AbortSignal) {
  const result = await get<Schema<'TargetCollaboration'>>(
    threadPath(ref) + '/collaboration?' + new URLSearchParams({ epoch: ref.epoch }),
    signal,
  )
  checkThread(ref, result)
  return result
}

export const readInteractionPreview = (ref: SessionRef, signal: AbortSignal) =>
  readInteractionRequests(threadPath(ref), ref, signal)

export async function readInteractions(
  this: EnvironmentPort,
  ref: SessionRef,
  signal: AbortSignal,
): Promise<InteractionSnapshot> {
  // Keep the two target-budgeted reads sequential, but fetch the independent
  // operation journal and environment authorization concurrently.
  const detail = readInteractionRequests(threadPath(ref), ref, signal)
  const read = async () => {
    const result = await detail
    await readThreadControl(ref, signal)
    return result
  }
  const support = Promise.all([readThreadOperations(ref, signal), this.listEnvironments(signal)]).catch(
    async (error: unknown) => {
      // A journal failure cannot establish the validity of an old card.
      // Preserve immediate denials, otherwise let H091 decide first.
      if (!signal.aborted && !(error instanceof ApiError && [401, 403, 404].includes(error.status)))
        await detail
      throw error
    },
  )
  const [result, [operations, environments]] = await Promise.all([read(), support])
  const permitted = !!onlineManagedTarget(environments, ref)
  return { ...result, permitted, messagePermitted: permitted, operations }
}

export async function submitInteraction(
  ref: SessionRef,
  key: string,
  answer: Answer & { contextVersion: string },
  onId: (id: string) => void,
): Promise<CommandRecord> {
  if (!validContextVersion(answer.contextVersion)) throw new Error('请求版本无效，请刷新后核对。')
  const { id, value } = await submitOperation(
    '/api/v2' + threadPath(ref) + '/interactions/' + encodeURIComponent(key) + '/responses',
    ref,
    answer,
    onId,
  )
  return operationRecord(value, id, ref, 'interaction')
}

async function readThreadControl(ref: SessionRef, signal: AbortSignal) {
  const value = await getWorkspace<Schema<'ControlView'>>(threadPath(ref) + '/control', signal)
  if (value.targetId !== ref.target || value.epoch !== ref.epoch || value.thread.id !== ref.threadId)
    throw sessionConnectionChanged()
  return {
    thread: normalizeThread(value.thread),
    inputVersion: value.inputVersion,
    projectDirectoryVersion: validContextVersion(value.projectDirectoryVersion)
      ? value.projectDirectoryVersion
      : undefined,
    serialMessages: value.serialMessages && !!value.inputVersion,
    attachmentPending: value.attachmentPending,
    quotaRecovery: value.quotaRecovery,
  }
}

async function readThreadOperations(ref: SessionRef, signal: AbortSignal) {
  const records = await get<Schema<'OperationList'>>(
    targetPath(ref.target) + '/operations?' + new URLSearchParams({ threadId: ref.threadId }),
    signal,
  )
  return records.items
    .filter((item) => item.targetId === ref.target && item.threadId === ref.threadId)
    .map((item) => operationRecord(item, item.operationId, ref))
}

export async function readProjectDirectory(ref: SessionRef, signal: AbortSignal) {
  const { thread, projectDirectoryVersion: version } = await readThreadControl(ref, signal)
  return version ? { cwd: thread.cwd, version } : undefined
}

export async function uploadProjectFile(
  ref: SessionRef,
  file: File,
  version: string,
  signal: AbortSignal,
  progress: (sent: number) => void,
) {
  if (!validContextVersion(version)) throw new Error('工作目录已变化，请重新选择。')
  const base = '/api/v2' + threadPath(ref)
  const query = new URLSearchParams({ connectionEpoch: ref.epoch })
  return uploadFile<Schema<'ProjectFileReceipt'>>(
    base + '/project-files?' + query,
    file,
    version,
    signal,
    progress,
  )
}

export async function readCommandControl(
  this: EnvironmentPort,
  ref: SessionRef,
  signal: AbortSignal,
): Promise<CommandControl> {
  const [control, operations, environments] = await Promise.all([
    readThreadControl(ref, signal),
    readThreadOperations(ref, signal),
    this.listEnvironments(signal),
  ])
  const environment = onlineManagedTarget(environments, ref)
  const permitted = !!environment
  return {
    ...control,
    targetRevision: environment?.configRevision,
    targetDenied: !environment && !environments.some((item) => item.target === ref.target && item.manageable),
    settingsPermitted: permitted,
    approvalPermitted: permitted,
    permitted,
    operations,
  }
}

export async function readCommand(ref: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord> {
  const result = await readOperation(ref.target, id, signal)
  return operationRecord(result, id, ref)
}

export async function submitCommand(
  ref: SessionRef,
  command: SessionCommand,
  onId: (id: string) => void,
): Promise<CommandRecord> {
  const base = '/api/v2' + threadPath(ref)
  const { kind, ...body } = command
  const path = base + (kind === 'message' ? '/messages' : kind === 'interrupt' ? '/interrupt' : '/settings')
  const method = kind === 'settings' || kind === 'permissions' ? 'PATCH' : 'POST'
  const { id, value } = await submitOperation(path, ref, body, onId, method)
  return operationRecord(value, id, ref, kind)
}
