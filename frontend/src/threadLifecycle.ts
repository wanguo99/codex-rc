import { ApiError, outstandingOperations, request } from './api'
import type { components } from './generated-api'
import type { ThreadSummary } from './types'

export type LifecycleAction = 'rename' | 'archive' | 'unarchive' | 'delete'
export type BatchLifecycleAction = Exclude<LifecycleAction, 'rename'>
export type BatchResult = {
  id: string
  title: string
  state: 'confirmed' | 'rejected' | 'unknown' | 'skipped'
  message: string
}

export function lifecycleEligible(thread: ThreadSummary, action: LifecycleAction, archived: boolean) {
  if (action === 'rename') return true
  if (action === 'unarchive') return archived
  if (action === 'archive' && archived) return false
  return (
    ['idle', 'notLoaded'].includes(thread.status) &&
    !thread.activeTurnId &&
    !thread.needsAttention &&
    !thread.pendingUncertain &&
    !thread.pendingCount &&
    !thread.flags.length
  )
}

export async function changeThread(
  thread: ThreadSummary,
  action: LifecycleAction,
  archived: boolean,
  name?: string,
) {
  const path = '/api/v1/threads/' + encodeURIComponent(thread.id)
  const body: components['schemas']['LifecycleBody'] = {
    archived,
    ...(action === 'rename' ? { name: name?.trim() } : action === 'delete' ? { confirmId: thread.id } : {}),
  }
  const result = await request<components['schemas']['OperationResponse']>(
    action === 'rename' || action === 'delete' ? path : path + '/' + action,
    body,
    action === 'rename' ? 'PATCH' : action === 'delete' ? 'DELETE' : 'POST',
  )
  if (!result.accepted || result.state !== 'confirmed')
    throw new ApiError('后台尚未确认操作，请核对操作记录。', 503, result.operationId)
}

// Only explicit server rejections may be followed by another selected operation.
// Stop after transport errors, stale identity or any uncertain operation.
export function lifecycleFailure(error: unknown): {
  state: 'rejected' | 'unknown'
  stop: boolean
  message: string
} {
  const message = error instanceof Error ? error.message : '操作失败'
  if (error instanceof ApiError) {
    const unresolved =
      error.operationId && outstandingOperations().some((record) => record.id === error.operationId)
    if (!unresolved && [400, 401, 403, 404, 409, 422, 429].includes(error.status))
      return { state: 'rejected', stop: [401, 403, 429].includes(error.status), message }
  }
  return { state: 'unknown', stop: true, message }
}
