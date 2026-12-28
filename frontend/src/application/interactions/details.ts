import { reactive, watch, type Ref } from 'vue'
import { interactionKey, type SessionRef } from '../../domain/scope'
import type { Answer, Pending } from '../../domain/session'
import type { CommandRecord } from '../../domain/operation'
import {
  interactionIssue,
  type PendingDraft,
  type RequestWindowSnapshot,
} from '../../domain/interactionWindows'
import type { CommandReadPort } from '../../ports/commands'
import type { PendingIndexSnapshot } from '../../ports/interactions'
import type { useCommands } from '../commands'
import type { usePendingIndex } from './pendingIndex'
import { createInteractionSnapshotReads } from './snapshotReads'

export type InteractionDetailOptions = Pick<CommandReadPort, 'readInteractions'> & {
  pending: Ref<PendingIndexSnapshot[]>
  commands: Pick<ReturnType<typeof useCommands>, 'inspectInteractions' | 'respond'>
}

/** One verified snapshot and answer lifecycle shared by inline and global presentations. */
export function useInteractionDetails(
  { pending, commands, readInteractions }: InteractionDetailOptions,
  {
    interactionStatus,
    queuePendingRefresh,
    refreshChangedPending,
    detailRevision,
  }: ReturnType<typeof usePendingIndex>,
) {
  type ResponseState = {
    scope: SessionRef
    request: string
    operationId?: string
    dismissVersion?: Pending['dismissVersion']
    state: Awaited<ReturnType<typeof commands.respond>>['state']
  }
  const responses = reactive(new Map<string, ResponseState>())
  // Keep one in-memory answer per authorized request across the dock and the
  // inline panel. A new version can only offer non-secret free text for explicit
  // reuse when the question itself is unchanged. Never carry over a selection.
  const drafts = new Map<string, { scope: SessionRef; request: Pending; draft: PendingDraft }>()
  function requestDraft(scope: SessionRef, request: Pending) {
    const key = interactionKey(scope, request.key)
    const previous = drafts.get(key)
    const response = responses.get(key)
    // The pending index can coalesce a dismissal and an edit to the same native
    // question ID. The old receipt covers only the version the user saw.
    if (
      response?.state === 'confirmed' &&
      response.dismissVersion &&
      request.dismissVersion &&
      response.dismissVersion !== request.dismissVersion
    )
      responses.delete(key)
    if (
      previous &&
      previous.request.contextVersion === request.contextVersion &&
      (request.contextVersion || previous.request.dismissVersion === request.dismissVersion)
    ) {
      previous.request = request
      return previous.draft
    }
    const draft = reactive<PendingDraft>({
      values: Object.create(null),
      candidates: Object.create(null),
      changed: !!previous,
    })
    if (previous) {
      const allowReuse =
        previous.request.method === request.method &&
        !interactionIssue(previous.request) &&
        !interactionIssue(request)
      for (const q of allowReuse ? (request.questions ?? []) : []) {
        const old = previous.request.questions?.find((item) => item.id === q.id)
        const value = previous.draft.values[q.id]
        if (
          value &&
          !q.isSecret &&
          (q.isOther || !q.options?.length) &&
          !q.options?.some((option) => option.label === value) &&
          JSON.stringify(old) === JSON.stringify(q)
        ) {
          const reusable = (draft.reusable ??= Object.create(null))
          reusable[q.id] = value
        }
      }
      if (!response?.dismissVersion && response?.state !== 'submitting') responses.delete(key)
    }
    drafts.set(key, { scope, request, draft })
    return draft
  }
  async function verifyInteraction(
    scope: SessionRef,
    signal: AbortSignal,
    current: () => boolean,
  ): Promise<RequestWindowSnapshot> {
    const view = await readInteractions(scope, signal)
    if (!current()) throw new Error('待处理请求已变化，请重新核对。')
    const unsettled = await commands.inspectInteractions(scope, view.operations, signal, current)
    if (!current()) throw new Error('待处理请求已变化，请重新核对。')
    return {
      ...view,
      drafts: view.pendingUncertain
        ? undefined
        : new Map(view.pending.map((item) => [item.key, requestDraft(scope, item)])),
      permitted: view.attached && view.permitted,
      complete: !view.pendingUncertain,
      blocked: unsettled || view.pendingUncertain,
    }
  }
  async function respondInteraction(
    scope: SessionRef,
    request: Pending,
    answer: Answer,
    current: () => boolean,
  ) {
    const key = interactionKey(scope, request.key)
    if (interactionStatus(scope) !== 'ready' || responses.has(key)) throw new Error('请先核对当前操作。')
    const state = reactive<ResponseState>({
      scope,
      request: request.key,
      state: 'submitting',
      dismissVersion: answer.dismiss ? request.dismissVersion : undefined,
    })
    responses.set(key, state)
    try {
      const version = answer.dismiss ? 'dismissVersion' : 'contextVersion'
      const stillCurrent = () =>
        current() &&
        interactionStatus(scope) === 'ready' &&
        drafts.get(key)?.request[version] === request[version]
      const draft = drafts.get(key)?.draft
      if (draft) delete draft.receiptNotice
      const result = await commands.respond(scope, request, answer, stillCurrent, (id) => {
        if (responses.get(key) === state) {
          state.operationId = id
          state.state = 'unknown'
        }
      })
      if (responses.get(key) === state) {
        state.operationId = result.id
        state.state = result.state
      }
      void refreshChangedPending(scope)
      return result
    } catch (error) {
      if (responses.get(key) === state && state.state === 'submitting') responses.delete(key)
      throw error
    }
  }
  // Only a terminal receipt for this exact submission can release its lock.
  function resolveInteraction(result: CommandRecord) {
    for (const [key, state] of responses) {
      if (state.operationId !== result.id) continue
      if (result.state === 'confirmed') state.state = 'confirmed'
      else if (result.state === 'rejected' || (result.state === 'unknown' && result.reviewed)) {
        responses.delete(key)
        const draft = drafts.get(key)?.draft
        if (draft)
          draft.receiptNotice =
            result.state === 'rejected' ? '交互请求未执行，请重新核对。' : '已人工核对，原操作结果仍未知。'
      }
      queuePendingRefresh(state.scope)
    }
  }
  const responseState = (scope: SessionRef, key: string) => responses.get(interactionKey(scope, key))?.state
  const snapshots = createInteractionSnapshotReads(detailRevision, verifyInteraction)
  watch(pending, (indices) => {
    for (const [key, { scope, request }] of drafts) {
      const index = indices.find(({ target, epoch }) => target === scope.target && epoch === scope.epoch)
      if (
        !index ||
        (index.complete &&
          !index.items.some(
            (item) => item.threadId === scope.threadId && item.pendingKeys.includes(request.key),
          ))
      )
        drafts.delete(key)
    }
    for (const [key, { scope, request }] of responses) {
      const index = indices.find(({ target, epoch }) => target === scope.target && epoch === scope.epoch)
      if (
        index?.complete &&
        !index.items.some((item) => item.threadId === scope.threadId && item.pendingKeys.includes(request))
      )
        responses.delete(key)
    }
  })

  function invalidate(target?: string, keepResponses = false) {
    snapshots.invalidate(target)
    if (target === undefined) {
      if (!keepResponses) responses.clear()
      return
    }
    for (const [key, { scope }] of drafts) if (scope.target === target) drafts.delete(key)
    for (const [key, { scope }] of responses) if (scope.target === target) responses.delete(key)
  }
  function reopen(scope: SessionRef, keys: readonly string[]) {
    for (const key of keys) drafts.get(interactionKey(scope, key))?.draft.dismissed?.clear()
  }
  return {
    hasAnswerDraft: () =>
      [...drafts.values()].some(({ draft }) => Object.keys(draft.values).length || draft.reusable),
    clearDrafts: () => drafts.clear(),
    reopen,
    invalidate,
    readInteraction: snapshots.read,
    respondInteraction,
    resolveInteraction,
    responseState,
  }
}
