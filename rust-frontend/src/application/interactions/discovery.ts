import { computed, shallowReactive, type Ref } from 'vue'
import { sessionRefKey, type SessionRef } from '../../domain/scope'
import type { PendingIndexSnapshot, PendingSummary } from '../../ports/interactions'

// A notification that overtakes a GET tells us nothing about which thread
// changed. Use newly discovered keys to request read-only detail. These hints
// are never an index, and cannot settle a request, unlock a response or prune
// a draft. Keep at most the last complete response per authorized target.
export function usePendingDiscovery(
  pending: Ref<PendingIndexSnapshot[]>,
  eligible: (scope: PendingIndexSnapshot) => boolean,
) {
  const latest = shallowReactive(new Map<string, PendingIndexSnapshot>())
  function observe(index: PendingIndexSnapshot, startedAt: number | undefined) {
    const current = latest.get(index.target)
    if (
      startedAt === undefined ||
      index.revision < startedAt ||
      (current && current.revision >= index.revision)
    )
      return
    latest.set(index.target, index)
  }
  type Hint = PendingSummary & SessionRef & { revision: number; standalone: boolean }
  const hints = computed(() => {
    const result = new Map<string, Hint>()
    for (const index of latest.values()) {
      if (!eligible(index)) continue
      const { target, epoch, revision } = index
      const previous = pending.value.find((row) => row.target === target && row.epoch === epoch)
      if (previous && (!previous.complete || previous.revision >= revision)) continue
      const known = new Map(previous?.items.map((item) => [item.threadId, item.pendingKeys]))
      for (const item of index.items) {
        if (!item.attached || item.pendingUncertain || !item.pendingCount) continue
        const keys = known.get(item.threadId)
        const pendingKeys = item.pendingKeys.filter((key) => !keys?.includes(key))
        if (!pendingKeys.length) continue
        const hint = { ...item, target, epoch, revision, pendingKeys, standalone: !keys?.length }
        result.set(sessionRefKey(hint), hint)
      }
    }
    return result
  })
  function preview(scope: SessionRef) {
    const hint = hints.value.get(sessionRefKey(scope))
    if (hint?.standalone) return hint
  }
  return {
    observe,
    hints,
    preview,
    forget: (target: string) => latest.delete(target),
    clear: () => latest.clear(),
  }
}
