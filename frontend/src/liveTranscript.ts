import type { HistoryPage, Item, Turn } from './domain/session'
import type { SessionRef } from './domain/scope'

export type LiveItem = Omit<Item, 'text'> & { text?: string | null; delta?: string | null }
export type LiveTurn = Omit<Turn, 'items'> & { items: LiveItem[] }
export type LiveActivity = { turnId: string; items: Item[] }
export type LiveCollaboration = { mode: 'plan' | 'default' | null; revision: string | null }
type ResetReason = 'initial' | 'window' | 'gap' | 'reattach'
export type LivePosition = { streamId: string; seq: number }
export type LiveTranscript = {
  scope: SessionRef
  reset: boolean
  resetReason?: ResetReason
  turns: LiveTurn[]
  activity?: LiveActivity | null
  collaboration?: LiveCollaboration
}

/** Check the wire predecessor, independently of HTTP and the rendered history.
 * Commit the proposed position only after the consumer applies the frame. */
export function nextLivePosition(
  previous: LivePosition | undefined,
  wire: Record<string, unknown>,
  live: LiveTranscript,
): (LivePosition & { resetReason?: ResetReason }) | 'skip' | 'resubscribe' {
  const { streamId, seq, baseSeq, resetReason } = wire
  if (
    typeof streamId !== 'string' ||
    !/^[0-9a-f]{32}$/.test(streamId) ||
    typeof seq !== 'number' ||
    !Number.isSafeInteger(seq) ||
    seq < 1
  )
    return 'resubscribe'
  if (previous && previous.streamId !== streamId) return 'resubscribe'
  const text = live.reset || live.turns.length !== 0
  if (previous && (seq < previous.seq || (seq === previous.seq && text))) return 'skip'
  if (live.reset) {
    if (baseSeq != null) return 'resubscribe'
    if (!previous)
      return resetReason === 'initial' && seq === 1 ? { streamId, seq, resetReason } : 'resubscribe'
    if (resetReason !== 'window' && resetReason !== 'gap' && resetReason !== 'reattach') return 'resubscribe'
    // A self-contained reset can replace a lost predecessor. Its reported
    // window overlap only refers to the server's last send, not our last read.
    return { streamId, seq, resetReason: seq === previous.seq + 1 ? resetReason : 'gap' }
  }
  if (!previous || resetReason != null || baseSeq !== previous.seq || seq !== previous.seq + (text ? 1 : 0))
    return 'resubscribe'
  return { streamId, seq }
}

export function matchesLiveScope(
  value: unknown,
  subscription: number,
  scope: SessionRef | null,
): value is Record<string, unknown> {
  if (!scope || !value || typeof value !== 'object') return false
  const event = value as Record<string, unknown>
  return (
    event.type === 'transcript.live' &&
    event.subscription === subscription &&
    event.targetId === scope.target &&
    event.epoch === scope.epoch &&
    event.threadId === scope.threadId
  )
}

const optionalInteger = (value: unknown) => value == null || Number.isSafeInteger(value)
const optionalText = (value: unknown) => value == null || typeof value === 'string'
const optionalBoolean = (value: unknown) => value == null || typeof value === 'boolean'

function validItemMetadata(item: Omit<Item, 'text'>) {
  return (
    typeof item.id === 'string' &&
    optionalText(item.status) &&
    optionalInteger(item.startedAtMs) &&
    optionalInteger(item.completedAtMs) &&
    optionalBoolean(item.truncatedText)
  )
}

// Image markers are zero-based line numbers, never image content or URLs.
function validImageLines(lines: unknown) {
  return (
    lines == null ||
    (Array.isArray(lines) &&
      lines.length <= 10 &&
      lines.every((line) => Number.isSafeInteger(line) && line >= 0))
  )
}

// The wire schema permits explicit null for the unused field.
function validLiveText({ text, delta }: LiveItem, reset: boolean) {
  if (delta == null) return typeof text === 'string' && text.length <= 60000
  return !reset && text == null && typeof delta === 'string' && delta.length <= 60000
}

export function parseLiveTranscript(
  event: unknown,
  subscription: number,
  scope: SessionRef | null,
): LiveTranscript | null {
  if (
    !scope ||
    !matchesLiveScope(event, subscription, scope) ||
    event.schemaVersion !== 2 ||
    typeof event.reset !== 'boolean' ||
    !Array.isArray(event.turns) ||
    event.turns.length > 2
  )
    return null
  const reset = event.reset
  let count = 0
  for (const turn of event.turns) {
    if (!turn || typeof turn.id !== 'string' || typeof turn.status !== 'string' || !Array.isArray(turn.items))
      return null
    if (
      !optionalInteger(turn.startedAt) ||
      !optionalInteger(turn.completedAt) ||
      !optionalInteger(turn.durationMs) ||
      !optionalText(turn.actualModel) ||
      (turn.hasActivity !== undefined && typeof turn.hasActivity !== 'boolean') ||
      (turn.failureMessage != null &&
        (typeof turn.failureMessage !== 'string' || Array.from(turn.failureMessage).length > 4096))
    )
      return null
    if (
      turn.retryProgress != null &&
      (typeof turn.retryProgress !== 'string' || !/^(\d{1,5}\/\d{1,5})?$/.test(turn.retryProgress))
    )
      return null
    count += turn.items.length
    if (
      count > 30 ||
      turn.items.some(
        (item: LiveItem) =>
          !item ||
          !validItemMetadata(item) ||
          !['agentMessage', 'userMessage'].includes(item.type) ||
          !optionalText(item.clientId) ||
          !validImageLines(item.imageLines) ||
          !validLiveText(item, reset),
      )
    )
      return null
  }
  const activity = event.activity as LiveActivity | null | undefined
  if (
    activity != null &&
    (typeof activity.turnId !== 'string' ||
      !Array.isArray(activity.items) ||
      activity.items.length > 8 ||
      activity.items.some(
        (item) =>
          !item ||
          !validItemMetadata(item) ||
          !['commandExecution', 'fileChange', 'plan', 'mcpToolCall'].includes(item.type) ||
          !optionalInteger(item.exitCode) ||
          !optionalInteger(item.durationMs) ||
          !optionalBoolean(item.truncatedOutput) ||
          typeof item.text !== 'string' ||
          item.text.length > 6000 ||
          (item.output != null && (typeof item.output !== 'string' || item.output.length > 6000)) ||
          (item.activityActions != null &&
            (!Array.isArray(item.activityActions) ||
              item.activityActions.length > 6 ||
              item.activityActions.some(
                (action) =>
                  !action ||
                  !['read', 'search', 'listFiles'].includes(action.type) ||
                  typeof action.text !== 'string' ||
                  Array.from(action.text).length > 100,
              ))),
      ))
  )
    return null
  // An invalid optional hint must not interrupt the ordered text stream.
  const hint = event.collaboration as LiveCollaboration | undefined
  const collaboration =
    hint &&
    (hint.mode === null || hint.mode === 'plan' || hint.mode === 'default') &&
    (hint.revision === null || (typeof hint.revision === 'string' && /^[a-f0-9]{32}$/.test(hint.revision)))
      ? { mode: hint.mode, revision: hint.revision }
      : undefined
  return { scope, reset, turns: event.turns as LiveTurn[], activity, collaboration }
}

/** Apply an ordered scoped patch to its own rolling tail, not to persisted history. */
export function applyLivePatch(
  previous: Turn[],
  event: Pick<LiveTranscript, 'reset' | 'turns'>,
): Turn[] | null {
  const turns = new Map((event.reset ? [] : previous).map((turn) => [turn.id, turn]))
  for (const patch of event.turns) {
    const old = turns.get(patch.id)
    const items = new Map((old?.items ?? []).map((item) => [item.id, item]))
    for (const item of patch.items) {
      const { delta, ...metadata } = item
      let text = metadata.text
      if (delta != null) {
        const prior = items.get(item.id)
        if (!prior || prior.type !== item.type || typeof prior.text !== 'string') return null
        text = prior.text + delta
      }
      if (typeof text !== 'string' || text.length > 60000) return null
      items.set(item.id, { ...metadata, text })
    }
    turns.set(patch.id, { ...patch, items: [...items.values()] })
  }
  if (turns.size > 2 || [...turns.values()].reduce((n, t) => n + t.items.length, 0) > 30) return null
  return [...turns.values()]
}

const terminal = (status?: string) =>
  status === 'completed' || status === 'failed' || status === 'interrupted'

// The incoming order is native. Insert missing rows before their next shared
// anchor, retaining the order and object identity of untouched displayed rows.
function mergeOrdered<T extends { id: string }>(
  loaded: T[],
  recent: T[],
  combine: (prior: T, incoming: T) => T,
): T[] {
  function index(rows: T[]) {
    const result = new Map<string, T>()
    for (const row of rows) {
      const old = result.get(row.id)
      result.set(row.id, old ? combine(old, row) : row)
    }
    return result
  }
  const existing = index(loaded)
  const incoming = index(recent)
  const updates = new Map<string, T[]>()
  let between: T[] = []
  for (const row of incoming.values()) {
    const prior = existing.get(row.id)
    if (!prior) {
      between.push(row)
      continue
    }
    between.push(combine(prior, row))
    updates.set(row.id, between)
    between = []
  }
  const result: T[] = []
  for (const row of existing.values()) {
    const group = updates.get(row.id)
    if (group) for (const entry of group) result.push(entry)
    else result.push(row)
  }
  return result.concat(between)
}

function mergeItem(prior: Item, item: Item, snapshot: boolean): Item {
  const previous = prior.text ?? ''
  const current = item.text ?? ''
  const keepText =
    previous.length > 0 &&
    ((previous.startsWith(current) && previous !== current) ||
      ((snapshot || terminal(prior.status)) && !current.startsWith(previous)))
  return {
    ...prior,
    ...item,
    text: keepText ? prior.text : (item.text ?? prior.text),
    status: terminal(prior.status) ? prior.status : (item.status ?? prior.status),
    truncatedText: keepText ? prior.truncatedText : item.truncatedText,
    clientId: item.clientId ?? prior.clientId,
    startedAtMs: item.startedAtMs ?? prior.startedAtMs,
    completedAtMs: prior.completedAtMs ?? item.completedAtMs,
  }
}

function mergeTurn(prior: Turn, update: Turn, snapshot: boolean): Turn {
  const completed = terminal(prior.status)
  // The persisted completion can correct the live estimate. Keep the pair
  // together and ignore partial or still-running timing data.
  const finished = update.status === 'completed' && update.completedAt != null && update.durationMs != null
  if (
    completed &&
    update.status === 'inProgress' &&
    update.items.every(
      (item, index) =>
        prior.items[index]?.id === item.id && prior.items[index]?.text?.startsWith(item.text ?? ''),
    )
  )
    return prior
  return {
    ...prior,
    ...update,
    status: completed || update.status === 'unknown' ? prior.status : update.status,
    failureMessage: prior.failureMessage ?? update.failureMessage,
    startedAt: finished ? (update.startedAt ?? prior.startedAt) : (prior.startedAt ?? update.startedAt),
    completedAt: finished ? update.completedAt : (prior.completedAt ?? update.completedAt),
    durationMs: finished ? update.durationMs : (prior.durationMs ?? update.durationMs),
    actualModel: update.actualModel ?? prior.actualModel,
    hasActivity: mergeActivity(prior.hasActivity, update.hasActivity),
    items: mergeOrdered(prior.items, update.items, (old, item) =>
      mergeItem(old, item, snapshot || completed),
    ),
  }
}

/** Project the current native tail over paginated history without losing either. */
export function overlayLiveTurns(history: Turn[], live: Turn[]): Turn[] {
  return overlay(history, live, false)
}

function overlay(history: Turn[], recent: Turn[], snapshot: boolean): Turn[] {
  if (!recent.length) return history
  // Most live frames update the same one or two turns. Avoid rebuilding
  // indexes for every previously loaded page on each text delta.
  const offset = history.length - recent.length
  if (offset >= 0 && recent.every((turn, index) => history[offset + index]?.id === turn.id)) {
    const result = history.slice()
    recent.forEach((turn, index) => {
      result[offset + index] = mergeTurn(history[offset + index]!, turn, snapshot)
    })
    return result
  }
  const ids = new Set(history.map((turn) => turn.id))
  const firstCommon = recent.findIndex((turn) => ids.has(turn.id))
  // A live prefix before the first shared turn may be intentionally outside
  // the window. A middle turn between two anchors must remain in native order.
  if (firstCommon < 0 && definitelyEarlier(recent, history)) return history
  const incoming = firstCommon < 0 ? recent : recent.slice(firstCommon)
  return mergeOrdered(history, incoming, (prior, update) => mergeTurn(prior, update, snapshot))
}

const itemKey = (turnId: string, itemId: string) => JSON.stringify([turnId, itemId])

// Both pages are chronological, and may share a turn at their boundary.
export function mergePages(older: Turn[], newer: Turn[]): Turn[] {
  return mergeOrdered(older, newer, (prior, update) => mergeTurn(prior, update, false))
}

function hasMessages(turns: Turn[]) {
  return turns.some((turn) => turn.items.length)
}

function connects(older: Turn[], newer: Turn[]) {
  if (!older.length || !newer.length) return true
  // A failure with no chat rows can update its own turn. Never use a shared
  // turn ID alone to join disjoint non-empty slices of a long turn.
  if (!hasMessages(older) || !hasMessages(newer)) {
    const ids = new Set(newer.map((turn) => turn.id))
    return older.some((turn) => ids.has(turn.id))
  }
  return overlaps(older, newer)
}

// A small current tail can fill gaps within loaded turns and append new turns.
// A missing anchor means continuity cannot be guaranteed.
export function mergeLive(loaded: Turn[], recent: Turn[], preserveLive = true): Turn[] | null {
  return connects(loaded, recent) ? overlay(loaded, recent, preserveLive) : null
}

function overlaps(older: Turn[], newer: Turn[]) {
  const keys = new Set(newer.flatMap((turn) => turn.items.map((item) => itemKey(turn.id, item.id))))
  for (let index = older.length - 1; index >= 0; index--) {
    const turn = older[index]!
    if (turn.items.some((item) => keys.has(itemKey(turn.id, item.id)))) return true
  }
  return false
}

function definitelyEarlier(before: Turn[], after: Turn[]) {
  const end = before.at(-1)
  const start = after[0]
  return end?.completedAt != null && start?.startedAt != null && end.completedAt < start.startedAt
}

// A reset moves the wire window. Only a shared message can prove continuity
// across resets. A cursor for a disconnected live range comes from HTTP.
export function retainLive(pages: HistoryPage[], updated: Turn[], reset: boolean) {
  const tail = pages.at(-1)
  if (!updated.length) return pages
  if (!tail) return [{ nextCursor: null, turns: updated }]
  if ((reset || pages.length > 1) && !connects(tail.turns, updated)) {
    // A patch can follow a reset that was already identified as an older
    // fragment. Its decoder baseline is valid but it cannot extend this tail.
    if (pages.slice(0, -1).some((part) => connects(part.turns, updated))) return pages
    if (definitelyEarlier(updated, tail.turns)) return pages
    if (reset) return [...pages, { nextCursor: null, turns: updated }]
  }
  if (
    reset &&
    pages.length > 1 &&
    coversStart(tail.turns, updated) &&
    overlaps(pages[pages.length - 2]!.turns, updated)
  ) {
    return prependSegment(pages, pages.length - 1, { nextCursor: tail.nextCursor, turns: updated })
  }
  return [...pages.slice(0, -1), { ...tail, turns: overlayLiveTurns(tail.turns, updated) }]
}

function coversStart(range: Turn[], incoming: Turn[]) {
  const first = range.find((t) => t.items.length)
  if (!first) return incoming.some((turn) => turn.id === range[0]?.id)
  return incoming.some(
    (turn) => turn.id === first.id && turn.items.some((item) => item.id === first.items[0]!.id),
  )
}

// An opening HTTP page may finish after a whole sequence of live updates.
// Preserve those rows, including the prefix outside the HTTP window.
export function reconcileOpen(pages: HistoryPage[], page: HistoryPage): HistoryPage[] {
  if (!pages.length) return [page]
  if (!page.turns.length) return pages
  let index = pages.length - 1
  while (index >= 0 && !connects(pages[index]!.turns, page.turns)) index--
  if (index < 0) {
    return definitelyEarlier(pages.at(-1)!.turns, page.turns) ? [...pages, page] : [page, ...pages]
  }
  const current = pages[index]!
  if (coversStart(current.turns, page.turns)) return prependSegment(pages, index, page)
  const result = pages.slice()
  result[index] = {
    ...current,
    nextCursor: current.nextCursor ?? page.nextCursor,
    turns: overlay(current.turns, page.turns, true),
  }
  return result
}

// Missing activity metadata must remain queryable when merging partial turns.
function mergeActivity(a?: boolean, b?: boolean) {
  return a || b || (a ?? b)
}

// A page cursor belongs to the oldest edge of its contiguous range. A fresh
// snapshot cannot replace that edge when it doesn't overlap the loaded rows.
export function reconcileTail(pages: HistoryPage[], page: HistoryPage, preserveLive = true): HistoryPage[] {
  const tail = pages.at(-1)
  if (!tail) return [page]
  if (!tail.turns.length) return [...pages.slice(0, -1), page]
  if (!page.turns.length) return pages
  const merged = mergeLive(tail.turns, page.turns, preserveLive)
  if (merged) {
    if (pages.length > 1 && coversStart(tail.turns, page.turns))
      return prependSegment(pages, pages.length - 1, page)
    // A one-turn HTTP snapshot may cover only the last of two live turns.
    // Its cursor still provides a way back through that overlap to the gap.
    const nextCursor = pages.length > 1 ? (tail.nextCursor ?? page.nextCursor) : tail.nextCursor
    return [...pages.slice(0, -1), { ...tail, nextCursor, turns: merged }]
  }
  // A delayed snapshot of an earlier segment must not be appended as a new tail.
  if (pages.slice(0, -1).some((part) => connects(part.turns, page.turns))) return pages
  return definitelyEarlier(page.turns, tail.turns) ? pages : [...pages, page]
}

export function prependSegment(pages: HistoryPage[], index: number, page: HistoryPage) {
  const result = pages.slice()
  const current = result[index]!
  result[index] = { nextCursor: page.nextCursor, turns: mergePages(page.turns, current.turns) }
  // The new page may join more than one previously disjoint range. Prefer
  // already displayed data over older copies returned by the continuation.
  while (index > 0) {
    const left = result[index - 1]!
    const right = result[index]!
    if (!overlaps(left.turns, right.turns)) break
    result.splice(index - 1, 2, {
      ...left,
      turns: mergeOrdered(left.turns, right.turns, (prior, update) => mergeTurn(prior, update, true)),
    })
    index--
  }
  return result
}
