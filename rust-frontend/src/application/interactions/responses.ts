import { reactive } from 'vue'
import { InteractionDenied } from '../../shared/requestFailure'
import {
  operationSettled,
  sameOperationId,
  type CommandRecord,
  type OperationState,
} from '../../domain/operation'
import { interactionKey, type SessionRef } from '../../domain/scope'
import type { Answer, Pending } from '../../domain/session'
import type { PendingIndexSnapshot } from '../../ports/interactions'
import type { useCommands } from '../commands'
import type { createInteractionDrafts } from './drafts'
import type { usePendingIndex } from './pendingIndex'

export type InteractionCommands = Pick<ReturnType<typeof useCommands>, 'inspectInteractions' | 'respond'>
type Subject = Pick<SessionRef, 'target' | 'threadId'> & { epoch?: string }
type Response = {
  scope: SessionRef
  request: string
  version: Pending['contextVersion']
  dismiss: boolean
  replaced?: boolean
  operationId?: string
  state: OperationState
}

export function createInteractionResponses(
  commands: InteractionCommands,
  drafts: ReturnType<typeof createInteractionDrafts>,
  { interactionStatus, refreshChangedPending, queuePendingRefresh }: ReturnType<typeof usePendingIndex>,
  forgetForbidden: (scope: SessionRef) => void,
) {
  const responses = reactive(new Map<string, Response>())
  const responseState = (scope: SessionRef, key: string) => responses.get(interactionKey(scope, key))?.state

  function reconcile(scope: SessionRef, request: Pending, replaced: boolean) {
    const key = interactionKey(scope, request.key)
    const response = responses.get(key)
    if (!response) return
    // A coalesced index can retain the same short ID after a question edit.
    // Never let an old receipt hide the new revision or unlock an unsettled write.
    const changed = response.dismiss
      ? request.dismissVersion && request.dismissVersion !== response.version
      : replaced || request.contextVersion !== response.version
    if (!changed) return
    if (response.state === 'confirmed') responses.delete(key)
    else response.replaced = true
  }

  async function respondInteraction(
    scope: SessionRef,
    request: Pending,
    answer: Answer,
    current: () => boolean,
  ) {
    const key = interactionKey(scope, request.key)
    if (interactionStatus(scope) !== 'ready' || responses.has(key)) throw new Error('请先核对当前操作。')
    const version = answer.dismiss ? 'dismissVersion' : 'contextVersion'
    const response = reactive<Response>({
      scope,
      request: request.key,
      version: request[version],
      dismiss: !!answer.dismiss,
      state: 'submitting',
    })
    responses.set(key, response)
    const owned = () => responses.get(key) === response
    const stillCurrent = () =>
      owned() &&
      !response.replaced &&
      current() &&
      interactionStatus(scope) === 'ready' &&
      !!drafts.get(key) &&
      drafts.get(key)?.request[version] === response.version
    try {
      const draft = drafts.get(key)?.draft
      if (draft) delete draft.receiptNotice
      const result = await commands.respond(scope, request, answer, stillCurrent, (id) => {
        if (owned()) {
          response.operationId = id
          response.state = 'unknown'
        }
      })
      if (owned()) {
        response.operationId = result.id
        response.state = result.state
        if (response.replaced && operationSettled(result)) responses.delete(key)
        void refreshChangedPending(scope)
      }
      return result
    } catch (error) {
      if (owned() && response.state === 'submitting') {
        const denied = error instanceof InteractionDenied && stillCurrent()
        responses.delete(key)
        if (denied) forgetForbidden(scope)
      }
      throw error
    }
  }

  // The workspace supplies the original target, thread and connection epoch.
  // With no subject, an operation can only identify a unique response.
  function resolveInteraction(result: CommandRecord, subject?: Subject) {
    if (!operationSettled(result)) return
    const matches = [...responses].filter(
      ([, { operationId, scope }]) =>
        operationId &&
        sameOperationId(operationId, result.id) &&
        (!subject ||
          (subject.target === scope.target &&
            subject.threadId === scope.threadId &&
            subject.epoch === scope.epoch)),
    )
    if (matches.length !== 1) return
    const [key, response] = matches[0]
    if (response.state === 'confirmed') return
    if (response.replaced) responses.delete(key)
    else if (result.state === 'confirmed') response.state = 'confirmed'
    else {
      responses.delete(key)
      const draft = drafts.get(key)?.draft
      if (draft)
        draft.receiptNotice =
          result.state === 'rejected' ? '交互请求未执行，请重新核对。' : '已人工核对，原操作结果仍未知。'
    }
    queuePendingRefresh(response.scope)
  }

  function prune(indices: PendingIndexSnapshot[]) {
    for (const [key, { scope, request }] of responses) {
      const index = indices.find(({ target, epoch }) => target === scope.target && epoch === scope.epoch)
      if (
        index?.complete &&
        !index.items.some((item) => item.threadId === scope.threadId && item.pendingKeys.includes(request))
      )
        responses.delete(key)
    }
  }
  function invalidate(target?: string, keepResponses = false) {
    if (target === undefined) {
      if (!keepResponses) responses.clear()
      return
    }
    for (const [key, { scope }] of responses) if (scope.target === target) responses.delete(key)
  }

  return { reconcile, respondInteraction, resolveInteraction, responseState, prune, invalidate }
}
