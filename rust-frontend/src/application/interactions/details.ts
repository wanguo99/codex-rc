import { watch, type Ref } from 'vue'
import type { SessionRef } from '../../domain/scope'
import type { Pending } from '../../domain/session'
import type { RequestWindowSnapshot } from '../../domain/interactionWindows'
import type { CommandReadPort } from '../../ports/commands'
import type { PendingIndexSnapshot } from '../../ports/interactions'
import { createInteractionResponses, type InteractionCommands } from './responses'
import type { usePendingIndex } from './pendingIndex'
import { createInteractionDrafts } from './drafts'
import { createInteractionSnapshotReads, staleInteraction } from './snapshotReads'

export type InteractionDetailOptions = Pick<
  CommandReadPort,
  'readInteractions' | 'readInteractionPreview'
> & {
  pending: Ref<PendingIndexSnapshot[]>
  commands: InteractionCommands
  forgetForbidden: (scope: SessionRef) => void
}

/** One verified snapshot and answer lifecycle shared by inline and global presentations. */
export function useInteractionDetails(
  { pending, commands, readInteractions, readInteractionPreview, forgetForbidden }: InteractionDetailOptions,
  index: ReturnType<typeof usePendingIndex>,
) {
  const drafts = createInteractionDrafts()
  const responses = createInteractionResponses(commands, drafts, index, forgetForbidden)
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
    if (!current()) throw staleInteraction()
    const unsettled = await commands.inspectInteractions(scope, view.operations, signal, current)
    if (!current()) throw staleInteraction()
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
  // H091 alone can verify the existence of a possible approval. It cannot
  // authorize an answer. Do not inspect or reconcile any operation or draft.
  const previews = createInteractionSnapshotReads(index.previewRevision, async (scope, signal, current) => {
    const result = await readInteractionPreview(scope, signal)
    const hint = index.discovery.preview(scope)
    if (!current() || !hint) throw staleInteraction()
    const items =
      result.attached && result.needsAttention && !result.pendingUncertain
        ? result.pending.filter((item) => !item.submitted && hint.pendingKeys.includes(item.key))
        : []
    return {
      pending: items,
      needsAttention: !!items.length,
      permitted: false,
      messagePermitted: false,
      blocked: true,
      complete: true,
    }
  })
  watch(pending, (indices) => {
    drafts.prune(indices)
    responses.prune(indices)
  })
  function invalidate(target?: string, keepResponses = false) {
    previews.invalidate(target)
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
    readPresentation: (scope: SessionRef, signal: AbortSignal, current: () => boolean) =>
      (index.discovery.preview(scope) ? previews : snapshots).read(scope, signal, current),
    respondInteraction: responses.respondInteraction,
    resolveInteraction: responses.resolveInteraction,
    responseState: responses.responseState,
  }
}
