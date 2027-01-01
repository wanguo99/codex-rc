import type { ApiSchema as Schema } from './schema'
import type { EnvironmentScope, SessionRef } from '../../domain/scope'
import { get, getWorkspace, targetPath, threadPath } from './requests'
import type { PendingIndexPort } from '../../ports/interactions'

export async function readModels(this: PendingIndexPort, ref: SessionRef, signal: AbortSignal) {
  const result = await get<Schema<'ModelsResponse'>>(threadPath(ref) + '/models', signal)
  await this.readPendingIndex(ref, signal)
  return result
}

export async function readProfiles(this: PendingIndexPort, ref: SessionRef, signal: AbortSignal) {
  const result = await get<Schema<'PermissionProfilesResponse'>>(
    threadPath(ref) + '/permission-profiles',
    signal,
  )
  await this.readPendingIndex(ref, signal)
  return result
}

export async function readLimits(
  this: PendingIndexPort,
  scope: EnvironmentScope,
  signal: AbortSignal,
  onFirstDispatch?: () => void,
) {
  const result = await getWorkspace<Schema<'LimitsResponse'>>(
    targetPath(scope.target) + '/limits',
    signal,
    undefined,
    onFirstDispatch,
  )
  await this.readPendingIndex(scope, signal)
  return result
}
