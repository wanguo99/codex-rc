import { ref } from 'vue'
import { mergePages } from '../../domain/liveTranscript'
import type { SessionRef } from '../../domain/scope'
import type { HistoryPage } from '../../domain/session'

export type ReadKind =
  'open' | 'rebind' | 'recover' | 'restore' | 'latest' | 'older' | 'sync' | 'gap' | 'bridge'

type HistorySource = {
  readTranscript(
    ref: SessionRef,
    query: { archived: boolean; cursor?: string; singleAttempt: boolean; onBusy(): void },
    signal: AbortSignal,
  ): Promise<HistoryPage>
}

/** One flight includes a first paint and any bounded follow-up reads. Polls
 * cannot replace explicit navigation. A cancelled flight never drains a newer queue. */
export function useTranscriptReads(
  source: HistorySource,
  current: (scope: SessionRef, signal: AbortSignal) => boolean,
  received: (cursor?: string) => void,
) {
  const busy = ref(false)
  let active: AbortController | undefined
  let queued: (() => void) | undefined

  function cancel() {
    queued = undefined
    active?.abort()
    active = undefined
    busy.value = false
  }

  function begin(
    scope: SessionRef,
    kind: ReadKind,
    archived: boolean,
    lifetime: AbortSignal,
    navigate: () => void,
  ) {
    if (active) {
      if (kind === 'older' || kind === 'latest' || kind === 'gap') queued = navigate
      return
    }
    const owner = (active = new AbortController())
    const signal = AbortSignal.any([owner.signal, lifetime])
    const bridging = kind === 'bridge' || kind === 'gap'
    let waited = false
    busy.value = true
    async function read(cursor?: string, singleAttempt = bridging || (kind === 'recover' && !cursor)) {
      const page = await source.readTranscript(
        scope,
        {
          archived,
          cursor,
          singleAttempt,
          onBusy: () => (waited = true),
        },
        signal,
      )
      if (current(scope, signal)) received(cursor)
      return page
    }
    function finish() {
      if (active !== owner) return
      active = undefined
      busy.value = false
      const next = queued
      queued = undefined
      next?.()
      return true
    }
    return {
      signal,
      bridging,
      read,
      finish,
      queued: () => !!queued,
      waited: () => waited,
    }
  }

  return { busy, begin, cancel }
}

export const stalledPage = '历史分页游标未推进。'

/** A bookmark never lends authority to a stored cursor. Walk only fresh
 * continuations, and publish a candidate only if it contains the requested row. */
export async function readBookmark(
  mark: { turn: string; item: string; pages: number },
  page: HistoryPage,
  depth: number,
  read: (cursor: string) => Promise<HistoryPage>,
  current: () => boolean,
  stop: (page: HistoryPage, cursor: string) => boolean,
  record: (older: HistoryPage, cursor: string) => void,
  temporary: (error: unknown) => boolean,
) {
  let candidate = page
  let batch = page.turns
  const seen = new Set<string>()
  for (; ; depth++) {
    if (batch.some((turn) => turn.id === mark.turn && turn.items.some((item) => item.id === mark.item)))
      return { page: candidate, depth }
    const next = candidate.nextCursor
    // A failed prefetch remains available for explicit retry.
    if (!next || page.prefetchOlder || depth >= Math.min(mark.pages + 2, 32) || stop(candidate, next)) return
    seen.add(next)
    let older: HistoryPage
    try {
      older = await read(next)
    } catch (cause) {
      if (temporary(cause)) return
      throw cause
    }
    if (!current()) return
    if (older.nextCursor && seen.has(older.nextCursor)) return stalledPage
    batch = older.turns
    record(older, next)
    candidate = { ...older, turns: mergePages(batch, candidate.turns) }
  }
}
