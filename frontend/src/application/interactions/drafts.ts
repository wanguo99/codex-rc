import { reactive } from 'vue'
import { interactionKey, type SessionRef } from '../../domain/scope'
import type { Pending } from '../../domain/session'
import { interactionIssue, type PendingDraft } from '../../domain/interactionWindows'
import type { PendingIndexSnapshot } from '../../ports/interactions'

export function createInteractionDrafts() {
  // Keep one in-memory answer per authorized request across the dock and the
  // inline panel. A new version can only offer non-secret free text for explicit
  // reuse when the question itself is unchanged. Never carry over a selection.
  const drafts = new Map<string, { scope: SessionRef; request: Pending; draft: PendingDraft }>()
  function edit(scope: SessionRef, request: Pending) {
    const key = interactionKey(scope, request.key)
    const previous = drafts.get(key)
    if (
      previous &&
      previous.request.contextVersion === request.contextVersion &&
      (request.contextVersion || previous.request.dismissVersion === request.dismissVersion)
    ) {
      previous.request = request
      return { draft: previous.draft, replaced: false }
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
    }
    drafts.set(key, { scope, request, draft })
    return { draft, replaced: !!previous }
  }

  function prune(indices: PendingIndexSnapshot[]) {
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
  }
  function invalidate(target: string) {
    for (const [key, { scope }] of drafts) if (scope.target === target) drafts.delete(key)
  }
  function reopen(scope: SessionRef, keys: readonly string[]) {
    for (const key of keys) drafts.get(interactionKey(scope, key))?.draft.dismissed?.clear()
  }
  return {
    get: (key: string) => drafts.get(key),
    edit,
    prune,
    invalidate,
    hasAnswerDraft: () =>
      [...drafts.values()].some(({ draft }) => Object.keys(draft.values).length || draft.reusable),
    clearDrafts: () => drafts.clear(),
    reopen,
  }
}
