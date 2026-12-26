import { request, type ApiSchema } from '../api'
import { isOperationId } from '../domain/operation'
import type { SessionRef } from '../domain/scope'
import { readOperation, submitOperation, threadPath } from './apiV2'
import { operationRecord } from './operationReceipts'

const path = (scope: SessionRef) => '/api/v2' + threadPath(scope) + '/plan-release'

export async function readPlanRelease(scope: SessionRef, signal: AbortSignal) {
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

export async function releasePlan(scope: SessionRef, expectedRevision: string, onId: (id: string) => void) {
  const { id, value } = await submitOperation(path(scope), scope, { expectedRevision, confirmed: true }, onId)
  return operationRecord(value, id, scope, 'plan_release')
}

export async function checkPlanRelease(scope: SessionRef, id: string, signal: AbortSignal) {
  return operationRecord(await readOperation(scope.target, id, signal), id, scope, 'plan_release')
}
