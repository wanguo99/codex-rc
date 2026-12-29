import { request, type ApiSchema } from '../api'
import type { EnvironmentScope } from '../domain/scope'
import { isOperationId } from '../domain/operation'
import { readOperation, reviewOperation, submitOperation, targetPath } from './apiV2'
import { operationRecord } from './operationReceipts'

export type PlanTool = ApiSchema<'PlanToolView'>
const path = (scope: EnvironmentScope) => '/api/v2' + targetPath(scope.target) + '/plan-tool'

export async function readPlanTool(scope: EnvironmentScope, signal: AbortSignal) {
  const result = await request<PlanTool>(
    path(scope) + '?' + new URLSearchParams({ epoch: scope.epoch }),
    undefined,
    'GET',
    signal,
    false,
  )
  if (
    result.targetId !== scope.target ||
    result.epoch !== scope.epoch ||
    !(result.enabled === null || typeof result.enabled === 'boolean') ||
    !(result.effective === null || typeof result.effective === 'boolean') ||
    typeof result.writable !== 'boolean' ||
    (result.pendingOperationId != null && !isOperationId(result.pendingOperationId)) ||
    (result.writable &&
      (result.reason !== null ||
        result.effective === null ||
        (result.enabled !== null && result.enabled !== result.effective) ||
        typeof result.revision !== 'string' ||
        !/^[0-9a-f]{64}$/.test(result.revision)))
  )
    throw new Error('计划工具配置与当前连接不匹配。')
  return result
}

export async function changePlanTool(
  scope: EnvironmentScope,
  enabled: boolean,
  expectedRevision: string,
  onId: (id: string) => void,
) {
  const { id, value } = await submitOperation(
    path(scope),
    scope,
    { enabled, expectedRevision, confirmed: true },
    onId,
    'PATCH',
  )
  return operationRecord(value, id, { target: scope.target, threadId: null }, 'plan_tool')
}

export async function checkPlanTool(
  scope: EnvironmentScope,
  id: string,
  signal: AbortSignal,
  review: boolean,
) {
  if (review)
    return reviewOperation(
      { target: scope.target, threadId: null, id, action: 'plan_tool', state: 'unknown' },
      signal,
    )
  const value = await readOperation(scope.target, id, signal)
  return operationRecord(value, id, { target: scope.target, threadId: null }, 'plan_tool')
}
