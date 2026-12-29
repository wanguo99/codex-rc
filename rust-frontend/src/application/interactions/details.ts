import { watch, type Ref } from 'vue'
import type { SessionRef } from '../../domain/scope'
import type { Pending } from '../../domain/session'
import type { RequestWindowSnapshot } from '../../domain/interactionWindows'
import type { CommandReadPort } from '../../ports/commands'
import type { PendingIndexSnapshot } from '../../ports/interactions'
import { createInteractionResponses, type InteractionCommands } from './responses'
import type { usePendingIndex } from './pendingIndex'
import { createInteractionDrafts } from './drafts'
import { createInteractionSnapshotReads } from './snapshotReads'

export type InteractionDetailOptions = Pick<CommandReadPort, 'readInteractions'> & {
  pending: Ref<PendingIndexSnapshot[]>
  commands: InteractionCommands
}

/** One verified snapshot and answer lifecycle shared by inline and global presentations. */
export function useInteractionDetails(
  { pending, commands, readInteractions }: InteractionDetailOptions,
  index: ReturnType<typeof usePendingIndex>,
) {
  const drafts = createInteractionDrafts()
  const responses = createInteractionResponses(commands, drafts, index)
  function requestDraft(scope: SessionRef, request: Pending) {
    const { draft, replaced } = drafts.edit(scope, request)
    responses.reconcile(scope, request, replaced)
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
  const snapshots = createInteractionSnapshotReads(index.detailRevision, verifyInteraction)
  watch(pending, (indices) => {
    drafts.prune(indices)
    responses.prune(indices)
  })
  function invalidate(target?: string, keepResponses = false) {
    snapshots.invalidate(target)
    if (target !== undefined) drafts.invalidate(target)
    responses.invalidate(target, keepResponses)
  }
  return {
    hasAnswerDraft: drafts.hasAnswerDraft,
    clearDrafts: drafts.clearDrafts,
    reopen: drafts.reopen,
    invalidate,
    readInteraction: snapshots.read,
    respondInteraction: responses.respondInteraction,
    resolveInteraction: responses.resolveInteraction,
    responseState: responses.responseState,
  }
}
