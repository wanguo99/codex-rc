import { checkThread, matchesEnvironment } from './requests'
import { InteractionUnavailable } from '../../domain/interactionWindows'
import type { Pending } from '../../domain/session'
import type { EnvironmentScope, SessionRef } from '../../domain/scope'
import type { PendingIndexSnapshot, PendingSummary } from '../../ports/interactions'
import { ApiError, InteractionDenied } from '../../shared/requestFailure'
import { getWhenAvailable } from '../http/client'
import type { ApiSchema } from './schema'

export function normalizePendingRequests(value: unknown): Pending[] {
  const object = (item: unknown): item is Record<string, unknown> =>
    !!item && typeof item === 'object' && !Array.isArray(item)
  const validQuestion = (question: unknown) =>
    object(question) &&
    typeof question.id === 'string' &&
    typeof question.question === 'string' &&
    (question.isOther == null || typeof question.isOther === 'boolean') &&
    (question.isSecret == null || typeof question.isSecret === 'boolean') &&
    (question.options == null ||
      (Array.isArray(question.options) &&
        question.options.every((option: unknown) => object(option) && typeof option.label === 'string')))
  if (
    !Array.isArray(value) ||
    !value.every(
      (item: unknown) =>
        object(item) &&
        typeof item.key === 'string' &&
        typeof item.method === 'string' &&
        typeof item.title === 'string' &&
        (item.approvalSource == null || item.approvalSource === 'subAgent') &&
        typeof item.submitted === 'boolean' &&
        Array.isArray(item.options) &&
        item.options.every((option: unknown) => typeof option === 'string') &&
        (item.contextIncomplete === undefined || typeof item.contextIncomplete === 'boolean') &&
        (item.responseDisabled === undefined || typeof item.responseDisabled === 'boolean') &&
        (item.questions == null || (Array.isArray(item.questions) && item.questions.every(validQuestion))),
    )
  )
    throw new Error('交互请求格式不兼容。')
  const requests = value as Pending[]
  if (new Set(requests.map((item) => item.key)).size !== requests.length)
    throw new Error('交互请求标识重复。')
  return requests
}

export async function readInteractionRequests(path: string, ref: SessionRef, signal: AbortSignal) {
  const view = await getWhenAvailable<ApiSchema<'InteractionView'>>(
    '/api/v2' + path + '/interactions',
    signal,
  ).catch((error: unknown) => {
    if (error instanceof ApiError && (error.status === 403 || error.status === 404))
      throw new InteractionDenied(error.message, error.status)
    if (error instanceof ApiError && error.status === 503) throw new InteractionUnavailable(error)
    throw error
  })
  checkThread(ref, view, '交互请求归属已变化。')
  const { attached, pendingUncertain, needsAttention } = view
  if (
    typeof attached !== 'boolean' ||
    typeof pendingUncertain !== 'boolean' ||
    typeof needsAttention !== 'boolean'
  )
    throw new Error('交互请求格式不兼容。')
  return { attached, pendingUncertain, needsAttention, pending: normalizePendingRequests(view.pending) }
}

// Unknown native requests may have a count before the daemon can supply keys.
function validSummary(item: PendingSummary) {
  return (
    typeof item?.threadId === 'string' &&
    !!item.threadId &&
    typeof item.title === 'string' &&
    Array.isArray(item.pendingKeys) &&
    item.pendingKeys.every((key) => typeof key === 'string' && !!key) &&
    new Set(item.pendingKeys).size === item.pendingKeys.length &&
    Number.isSafeInteger(item.pendingCount) &&
    item.pendingCount >= 0 &&
    typeof item.pendingUncertain === 'boolean' &&
    typeof item.attached === 'boolean' &&
    (item.blockingAttention === null || typeof item.blockingAttention === 'boolean')
  )
}

export async function readPendingIndex(
  path: string,
  scope: EnvironmentScope,
  signal: AbortSignal,
  onBusy?: () => void,
): Promise<PendingIndexSnapshot> {
  const response = await getWhenAvailable<ApiSchema<'PendingIndex'>>(
    '/api/v2' + path + '/pending',
    signal,
    onBusy,
  )
  if (!matchesEnvironment(scope, response)) throw new ApiError('会话连接已变化。', 409)
  const { revision, complete, items } = response
  if (
    !Number.isSafeInteger(revision) ||
    revision < 0 ||
    typeof complete !== 'boolean' ||
    !Array.isArray(items) ||
    !items.every(validSummary) ||
    new Set(items.map((item) => item.threadId)).size !== items.length
  )
    throw new Error('待办索引格式不兼容。')
  return { ...scope, revision, complete, items }
}
