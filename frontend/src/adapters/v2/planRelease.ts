import { request } from '../http/client'
import type { ApiSchema } from './schema'
import { isOperationId } from '../../domain/operation'
import type { SessionRef } from '../../domain/scope'
import { readOperation, submitOperation } from './operations'
import { threadPath } from './requests'
import { operationRecord } from '../operationReceipts'

const path = (scope: SessionRef) => '/api/v2' + threadPath(scope) + '/plan-release'

export async function inspect(scope: SessionRef, signal: AbortSignal) {
  const value = await request<ApiSchema<'PlanReleaseView'>>(
    path(scope) + '?' + new URLSearchParams({ epoch: scope.epoch }),
    undefined,
    'GET',
    signal,
    false,
  )
  if (
    value.targetId !== scope.target ||
    value.epoch !== scope.epoch ||
    value.threadId !== scope.threadId ||
    !(value.enabled === null || typeof value.enabled === 'boolean') ||
    (value.pendingOperationId != null && !isOperationId(value.pendingOperationId)) ||
    (value.state === 'ready' &&
      !value.pendingOperationId &&
      (typeof value.revision !== 'string' || !/^[0-9a-f]{64}$/.test(value.revision)))
  )
    throw new Error('无法核对当前会话。')
  return value
}

export async function release(scope: SessionRef, expectedRevision: string, onId: (id: string) => void) {
  const { id, value } = await submitOperation(path(scope), scope, { expectedRevision, confirmed: true }, onId)
  return operationRecord(value, id, scope, 'plan_release')
}

export async function check(scope: SessionRef, id: string, signal: AbortSignal) {
  return operationRecord(await readOperation(scope.target, id, signal), id, scope, 'plan_release')
}
