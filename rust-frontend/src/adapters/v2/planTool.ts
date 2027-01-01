import { request } from '../http/client'
import type { ApiSchema } from './schema'
import type { EnvironmentScope } from '../../domain/scope'
import { isOperationId } from '../../domain/operation'
import { readOperation, reviewOperation, submitOperation } from './operations'
import { targetPath } from './requests'
import { operationRecord } from '../operationReceipts'

export type PlanTool = ApiSchema<'PlanToolView'>
const path = (scope: EnvironmentScope) => '/api/v2' + targetPath(scope.target) + '/plan-tool'
const pending = (scope: EnvironmentScope, id: string) =>
  ({ target: scope.target, threadId: null, id, action: 'plan_tool', state: 'unknown' }) as const

export async function read(scope: EnvironmentScope, signal: AbortSignal) {
  const result = await request<PlanTool>(
    path(scope) + '?' + new URLSearchParams({ epoch: scope.epoch }),
    undefined,
    'GET',
    signal,
    false,
  )
  const { enabled, effective, pendingOperationId, revision, writable } = result
  if (
    result.targetId !== scope.target ||
    result.epoch !== scope.epoch ||
    !(enabled === null || typeof enabled === 'boolean') ||
    !(effective === null || typeof effective === 'boolean') ||
    typeof writable !== 'boolean' ||
    (pendingOperationId != null && !isOperationId(pendingOperationId)) ||
    (writable &&
      (result.reason !== null ||
        effective === null ||
        (enabled !== null && enabled !== effective) ||
        typeof revision !== 'string' ||
        !/^[0-9a-f]{64}$/.test(revision)))
  )
    throw new Error('计划工具配置与当前连接不匹配。')
  return result
}

export async function change(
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
  const ref = pending(scope, id)
  return operationRecord(value, id, ref, ref.action)
}

export async function check(
  scope: EnvironmentScope,
  id: string,
  signal: AbortSignal,
  review: boolean,
  ready: () => boolean,
) {
  const ref = pending(scope, id)
  if (review) return reviewOperation(ref, signal, ready)
  return operationRecord(await readOperation(ref.target, id, signal), id, ref, ref.action)
}
