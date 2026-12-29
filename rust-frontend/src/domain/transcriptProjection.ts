import {
  applyLivePatch,
  messageKeys,
  overlayLiveTurns,
  reconcileTail,
  retainLive,
  type LiveTranscript,
} from './liveTranscript'
import type { HistoryPage, Turn } from './session'

/** Rolling decoder state is private to one selection. Reconnection discards
 * the decoding base immediately. Keep only the keys of displayed live rows,
 * so a delayed HTTP snapshot cannot rewrite them as HTTP-only drafts. */
export function createTranscriptProjection() {
  let basis: Turn[] = []
  let protectedItems: false | ReadonlySet<string> = false
  let recovering = false

  function replace(turns: Turn[]) {
    if (!turns.length && basis.length) protectedItems = messageKeys(basis)
    basis = turns
  }
  function clear(retain: boolean) {
    recovering = retain
    replace([])
    if (!retain) protectedItems = false
  }
  function accept(pages: HistoryPage[], event: LiveTranscript, ready: boolean) {
    const updated = applyLivePatch(basis, event)
    if (!updated) return
    if (event.reset) {
      const reason = event.resetReason
      recovering =
        !!reason &&
        (recovering || reason === 'gap' || reason === 'reattach' || (reason === 'initial' && ready))
    }
    replace(updated)
    const next = retainLive(pages, updated, event.reset || recovering)
    // An empty reattachment is not proof that the displayed ranges are contiguous.
    const bridge = recovering && updated.some((turn) => turn.items.length)
    if (bridge) recovering = false
    return { updated, next, bridge }
  }

  function refresh(pages: HistoryPage[], page: HistoryPage, started: Turn[]) {
    const joined = reconcileTail(pages, page, !!basis.length || protectedItems)
    if (basis !== started && joined !== pages) {
      // A newer live frame may have arrived during this HTTP read. Never
      // append an unanchored result. Reapply the active native tail on overlap.
      if (joined.length > pages.length) return
      const tail = joined.at(-1)!
      tail.turns = overlayLiveTurns(tail.turns, basis)
    }
    return joined
  }
  return {
    accept,
    refresh,
    clear,
    get basis() {
      return basis
    },
  }
}
