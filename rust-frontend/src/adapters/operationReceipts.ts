import type { ApiSchema } from './v2/schema'
import { parseOperationState, sameOperationId, type CommandRecord } from '../domain/operation'
import {
  deleteBlockMessage,
  type LifecycleBatch,
  type LifecycleBatchResult,
  type LifecycleRecord,
  type LifecycleSubject,
} from '../domain/lifecycle'

export type OperationView = ApiSchema<'OperationView'>

function matchesThread(value: OperationView, subject: LifecycleSubject) {
  if (value.action === 'plan_tool') return subject.threadId === null && value.threadId === null
  if (subject.threadId !== null) return value.threadId === subject.threadId
  // An exact-ID review can refer to an unknown, redacted operation. Only
  // creation can subsequently return a new thread for a threadless subject.
  if (value.action !== 'create') return value.state === 'unknown' && value.threadId === null
  return value.state === 'confirmed'
    ? typeof value.threadId === 'string' && !!value.threadId.trim()
    : value.threadId === null
}

export function operationRecord(
  value: OperationView,
  id: string,
  subject: LifecycleSubject,
  action?: OperationView['action'],
): CommandRecord {
  if (
    value.targetId !== subject.target ||
    typeof value.operationId !== 'string' ||
    !value.operationId ||
    parseOperationState(value.state) !== value.state ||
    typeof value.action !== 'string' ||
    !value.action.trim() ||
    typeof value.reviewed !== 'boolean' ||
    !sameOperationId(value.operationId, id) ||
    (action !== undefined && value.action !== action) ||
    !matchesThread(value, subject)
  )
    throw new Error('操作记录范围不匹配。')
  return { id, action: value.action, state: value.state, reviewed: value.reviewed }
}

export function lifecycleRecord(
  value: OperationView,
  id: string,
  subject: LifecycleSubject,
): LifecycleRecord {
  return {
    ...operationRecord(value, id, subject),
    resourceId: value.threadId ?? undefined,
    message: value.state === 'rejected' ? deleteBlockMessage(value.deleteBlock) : undefined,
  }
}

export function batchResults(
  batch: LifecycleBatch,
  result: ApiSchema<'BatchResult'>,
): LifecycleBatchResult[] {
  const { items, batchId } = batch
  if (
    result.targetId !== batch.target ||
    result.epoch !== batch.epoch ||
    typeof result.batchId !== 'string' ||
    !sameOperationId(result.batchId, batchId) ||
    result.action !== batch.action ||
    !Array.isArray(result.items) ||
    result.items.length !== items.length ||
    result.items.some(
      (item, index) =>
        !item ||
        item.threadId !== items[index].threadId ||
        typeof item.operationId !== 'string' ||
        !sameOperationId(item.operationId, items[index].operationId),
    )
  )
    throw new Error('批量操作结果范围不匹配，请核对原操作。')
  return result.items.map((item, index) => {
    if (typeof item.reviewed !== 'boolean') throw new Error('批量回执不完整。')
    const state = item.state
    // Only interaction replies can await confirmation. Reject the entire
    // receipt before any sibling can release its pending operation.
    if (
      state === 'awaiting_confirmation' ||
      (item.reviewed && state !== 'unknown') ||
      (state !== 'pending' && state !== 'skipped' && parseOperationState(state) !== state)
    )
      throw new Error('批量回执状态无法核验。')
    return {
      threadId: item.threadId,
      batchId,
      id: items[index].operationId,
      reviewed: item.reviewed,
      state,
      message: item.state === 'rejected' ? deleteBlockMessage(item.deleteBlock) : undefined,
    }
  })
}
