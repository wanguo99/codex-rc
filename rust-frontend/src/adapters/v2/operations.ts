import { request } from '../http/client'
import { opaqueId } from '../../shared/browser/opaqueId'
import type { ApiSchema as Schema } from './schema'
import { lifecycleRecord, type OperationView } from '../operationReceipts'
import { operationScopeChanged, type EnvironmentScope } from '../../domain/scope'
import {
  operationSettled,
  sameOperationId,
  type CommandRecord,
  type OperationHistoryItem,
  type OperationHistoryQuery,
} from '../../domain/operation'
import { get, targetPath } from './requests'

const operationPath = (target: string, id: string) =>
  targetPath(target) + '/operations/' + encodeURIComponent(id)
export const readOperation = (target: string, id: string, signal: AbortSignal) =>
  request<OperationView>('/api/v2' + operationPath(target, id), undefined, 'GET', signal, false)

export async function reviewOperation(
  ref: OperationHistoryItem,
  signal: AbortSignal,
  ready?: () => boolean,
): Promise<CommandRecord> {
  const { id } = ref
  const current = lifecycleRecord(await readOperation(ref.target, id, signal), id, ref)
  if (signal.aborted) throw new Error('操作核对已取消。')
  if (!ref.action || current.action !== ref.action) throw new Error('操作记录范围不匹配。')
  if (operationSettled(current)) return current
  if (current.state !== 'unknown') throw new Error('操作仍在提交或等待确认。')
  if (ready && !ready()) throw operationScopeChanged()
  const result = await request<OperationView>('/api/v2' + operationPath(ref.target, id) + '/review', {})
  const reviewed = lifecycleRecord(result, id, ref)
  if (reviewed.state !== 'unknown' || !reviewed.reviewed || reviewed.action !== ref.action)
    throw new Error('操作核对响应不匹配。')
  return reviewed
}

export async function submitOperation(
  path: string,
  scope: EnvironmentScope,
  fields: object,
  onId: (id: string) => void,
  method = 'POST',
) {
  const id = opaqueId()
  onId(id)
  const value = await request<OperationView>(
    path,
    { ...fields, operationId: id, connectionEpoch: scope.epoch },
    method,
    AbortSignal.timeout(60_000),
  )
  return { id, value }
}

export async function readOperationHistory(
  target: string,
  query: OperationHistoryQuery,
  signal: AbortSignal,
) {
  const { operationId, ...filters } = query
  const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => !!value))
  const page = operationId
    ? {
        items: [await readOperation(target, operationId, signal)],
        nextCursor: null,
      }
    : await get<Schema<'OperationHistory'>>(targetPath(target) + '/operation-history?' + params, signal)
  if (
    page.items.some(
      (item) =>
        item.targetId !== target ||
        (query.threadId && item.threadId !== query.threadId) ||
        (operationId && !sameOperationId(item.operationId, operationId.toLowerCase())),
    )
  )
    throw new Error('操作记录范围不匹配。')
  return {
    nextCursor: page.nextCursor ?? null,
    items: page.items.map((item) => ({
      ...lifecycleRecord(item, item.operationId, { target, threadId: item.threadId }),
      target,
      threadId: item.threadId,
      action: item.action,
      updatedAt: item.updatedAt,
    })),
  }
}
