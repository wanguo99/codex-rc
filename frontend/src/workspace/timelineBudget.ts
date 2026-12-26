import type { HistoryPage, Turn } from '../domain/session'

const ACTIVE_BYTES = 4 * 1024 * 1024
type Boundary = { cursor: string; count: number }
export type PageBoundary = [segment: number, start: number, count: number, cursor: string]
type Candidate = {
  segment: number
  start: number
  boundary: Boundary
  distance: number
  adjacent: boolean
  bytes: number
}

// The reader projects immutable turns. A merge or correction that replaces a
// turn also loses its eviction proof. Never keep copies of message bodies here.
export function createTimelineBudget(limit = ACTIVE_BYTES) {
  const utf8 = new TextEncoder()
  let costs = new WeakMap<Turn, number>()
  let sources = new WeakMap<Turn, Boundary>()
  let trimmed = new Set<string>()

  function bytes(turn: Turn) {
    let size = costs.get(turn)
    if (size === undefined) {
      size = utf8.encode(JSON.stringify(turn)).byteLength
      costs.set(turn, size)
    }
    return size
  }

  function measure(pages: HistoryPage[]) {
    let total = 0
    for (const page of pages) for (const turn of page.turns) total += bytes(turn)
    return total
  }

  function record(page: HistoryPage, requestedCursor: string) {
    if (!requestedCursor || requestedCursor === page.nextCursor || !page.turns.length) return
    trimmed.delete(requestedCursor)
    const boundary = { cursor: requestedCursor, count: page.turns.length }
    for (const turn of page.turns) {
      if (
        !turn.id ||
        !turn.items.length ||
        turn.truncatedItems ||
        !['completed', 'interrupted', 'failed'].includes(turn.status) ||
        turn.items.some((item) => !item.id || item.status === 'inProgress')
      )
        return
    }
    for (const turn of page.turns) sources.set(turn, boundary)
  }

  // Only export complete groups still present by reference. The tuples are
  // stored inside the same short-lived, scope-checked snapshot as the rows.
  function* completeGroups(turns: Turn[]) {
    for (let start = 0; start < turns.length; start++) {
      const boundary = sources.get(turns[start]!)
      if (!boundary) continue
      const end = start + boundary.count
      if (end > turns.length) continue
      const group = turns.slice(start, end)
      if (group.some((turn) => sources.get(turn) !== boundary)) continue
      yield { start, end, boundary, group }
      start = end - 1
    }
  }

  function exportBoundaries(pages: HistoryPage[]): PageBoundary[] {
    const result: PageBoundary[] = []
    for (const [segment, page] of pages.entries())
      for (const { start, boundary } of completeGroups(page.turns))
        result.push([segment, start, boundary.count, boundary.cursor])
    return result
  }

  function restoreBoundaries(pages: HistoryPage[], tuples: PageBoundary[] = []) {
    const used = new Set(pages.map((page) => page.nextCursor))
    let previous = -1
    let end = 0
    for (const [segment, start, count, cursor] of tuples) {
      const page = pages[segment]
      if (
        !page ||
        ![segment, start, count].every(Number.isSafeInteger) ||
        segment < previous ||
        start < (previous === segment ? end : 0) ||
        count < 1 ||
        start + count > page.turns.length ||
        !cursor ||
        typeof cursor !== 'string' ||
        used.has(cursor)
      )
        continue
      previous = segment
      end = start + count
      used.add(cursor)
      record({ turns: page.turns.slice(start, end), nextCursor: null }, cursor)
    }
  }

  function trim(pages: HistoryPage[], protectedKeys: ReadonlySet<string>) {
    let excess = measure(pages) - limit
    if (excess <= 0) return pages
    const candidates: Candidate[] = []
    const cursors = new Set(pages.map((page) => page.nextCursor))
    const total = pages.reduce((count, page) => count + page.turns.length, 0)
    // Distance is measured in turns. The current native rolling window and
    // its decoder are never candidates, even when the user is far above it.
    const pins: number[] = []
    let index = 0
    for (const { turns } of pages) {
      for (const turn of turns) {
        if (turn.items.some((item) => protectedKeys.has(JSON.stringify([turn.id, item.id])))) pins.push(index)
        index++
      }
    }
    if (!pins.length) pins.push(total - 1)
    let offset = 0
    for (const [segment, page] of pages.entries()) {
      const leftCut = trimmed.has(page.nextCursor ?? '')
      const rightCut = trimmed.has(pages[segment + 1]?.nextCursor ?? '')
      for (const { start, end, boundary, group } of completeGroups(page.turns)) {
        if (cursors.has(boundary.cursor)) continue
        // A previous eviction on the right already has a signed continuation
        // anchored in the newer range. Grow that gap without stranding the
        // last page of every older range. Never erase a real network gap.
        if (offset + end > total - 2) continue
        if (end === page.turns.length && !rightCut) continue
        if (!start && segment && !leftCut) continue
        let distance = total
        for (const pin of pins)
          distance = Math.min(distance, Math.max(offset + start - pin, pin - (offset + end - 1), 0))
        if (distance) {
          candidates.push({
            segment,
            start,
            boundary,
            distance,
            adjacent: (!start && leftCut) || (end === page.turns.length && rightCut),
            bytes: group.reduce((n, t) => n + bytes(t), 0),
          })
          cursors.add(boundary.cursor)
        }
      }
      offset += page.turns.length
    }
    const removed = new Map<number, Map<number, Boundary>>()
    candidates.sort((a, b) => Number(b.adjacent) - Number(a.adjacent) || b.distance - a.distance)
    for (const candidate of candidates) {
      const { segment, start, boundary, bytes } = candidate
      const cuts = removed.get(segment) ?? new Map()
      cuts.set(start, boundary)
      removed.set(segment, cuts)
      excess -= bytes
      if (excess <= 0) break
    }
    if (!removed.size) return pages
    const result: HistoryPage[] = []
    for (const [segment, page] of pages.entries()) {
      const cuts = removed.get(segment)
      if (!cuts) {
        result.push(page)
        continue
      }
      let first = 0
      let nextCursor = page.nextCursor
      for (const [start, boundary] of [...cuts].sort(([a], [b]) => a - b)) {
        if (start > first) result.push({ turns: page.turns.slice(first, start), nextCursor })
        nextCursor = boundary.cursor
        first = start + boundary.count
        trimmed.add(nextCursor)
      }
      if (first < page.turns.length) result.push({ turns: page.turns.slice(first), nextCursor })
    }
    // Consecutive cuts collapse to a single continuation. Old cursor labels
    // disappear with their segment, including after a successful manual read.
    trimmed = new Set(
      result.flatMap(({ nextCursor }) => (nextCursor && trimmed.has(nextCursor) ? [nextCursor] : [])),
    )
    return result
  }

  return {
    record,
    exportBoundaries,
    restoreBoundaries,
    trim,
    isTrimmed: (cursor: string | null) => !!cursor && trimmed.has(cursor),
    restoreTrimmed(cursors: string[]) {
      for (const cursor of cursors) if (cursor) trimmed.add(cursor)
    },
    overBudget: (pages: HistoryPage[]) => measure(pages) > limit,
    clear() {
      costs = new WeakMap()
      sources = new WeakMap()
      trimmed.clear()
    },
  }
}
