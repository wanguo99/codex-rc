import type { Item, Turn } from './domain/session'
import type { SessionRef } from './domain/scope'

export type LiveItem = Omit<Item, 'text'> & { text?: string | null; delta?: string | null }
export type LiveTurn = Omit<Turn, 'items'> & { items: LiveItem[] }
export type LiveActivity = { turnId: string; items: Item[] }
export type LiveTranscript = {
  scope: SessionRef
  reset: boolean
  turns: LiveTurn[]
  activity?: LiveActivity | null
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
  return { scope, reset, turns: event.turns as LiveTurn[], activity }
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

/** Project the current native tail over paginated history without losing either. */
export function overlayLiveTurns(history: Turn[], live: Turn[]): Turn[] {
  if (!live.length) return history
  const historyIds = new Set(history.map((turn) => turn.id))
  const matching = live.filter((turn) => historyIds.has(turn.id))
  const lastCommon = matching.at(-1)?.id
  const known = new Map(live.map((turn) => [turn.id, turn]))
  const result = history.map((turn) => {
    const update = known.get(turn.id)
    if (!update || (turn.status === 'completed' && update.status === 'inProgress')) return turn
    const items = mergeOrderedItems(turn.items, update.items, (prior, current) => {
      const priorText = prior?.text ?? ''
      // A finalized history item may have more content than a bounded live cache.
      // Never replace it with an earlier prefix.
      const text =
        priorText.length > (current.text?.length ?? 0) && priorText.startsWith(current.text ?? '')
          ? priorText
          : current.text
      return {
        ...prior,
        ...current,
        text,
        clientId: current.clientId ?? prior?.clientId,
        startedAtMs: current.startedAtMs ?? prior?.startedAtMs,
        completedAtMs: current.completedAtMs ?? prior?.completedAtMs,
        truncatedText:
          text === priorText && priorText !== current.text ? prior?.truncatedText : current.truncatedText,
      }
    })
    return {
      ...turn,
      ...update,
      status: update.status === 'unknown' ? turn.status : update.status,
      completedAt: update.completedAt ?? turn.completedAt,
      durationMs: update.durationMs ?? turn.durationMs,
      hasActivity: mergeActivity(turn.hasActivity, update.hasActivity),
      items,
    }
  })
  // Live tail turns before a common anchor may be intentionally outside the loaded
  // history window. Only append the suffix; without an anchor require a newer or
  // active turn (or an empty history).
  const after = lastCommon ? live.findIndex((turn) => turn.id === lastCommon) + 1 : 0
  const last = history.at(-1)
  const newestTime = last?.startedAt ?? last?.completedAt ?? null
  for (const turn of live.slice(after)) {
    if (historyIds.has(turn.id)) continue
    if (
      !last ||
      lastCommon ||
      turn.status === 'inProgress' ||
      (newestTime !== null && turn.startedAt != null && turn.startedAt >= newestTime)
    )
      result.push(turn)
  }
  return result
}

function mergeItem(old: Item | undefined, item: Item): Item {
  return {
    ...item,
    clientId: item.clientId ?? old?.clientId,
    startedAtMs: old?.startedAtMs ?? item.startedAtMs,
    completedAtMs: old?.completedAtMs ?? item.completedAtMs,
  }
}
// An input can appear in history after its reply has already been displayed.
// Insert it beside the next common item without disturbing older loaded items.
function mergeOrderedItems(
  loaded: Item[],
  recent: Item[],
  merge: (previous: Item | undefined, item: Item) => Item = mergeItem,
): Item[] {
  const known = new Map(loaded.map((item) => [item.id, item]))
  const updates = new Map<string, Item[]>()
  let between: Item[] = []
  for (const item of recent) {
    const previous = known.get(item.id)
    between.push(merge(previous, item))
    if (previous) {
      updates.set(item.id, between)
      between = []
    }
  }
  return [...loaded.flatMap((item) => updates.get(item.id) ?? [item]), ...between]
}
const itemKey = (turnId: string, itemId: string) => JSON.stringify([turnId, itemId])

// Both pages are chronological, and may share a turn at their boundary. Keep
// item order and merge by ID instead of replacing the entire partial turn.
export function mergePages(older: Turn[], newer: Turn[]): Turn[] {
  const turns = new Map<string, Turn>()
  for (const turn of [...older, ...newer]) {
    const previous = turns.get(turn.id)
    const items = new Map((previous?.items ?? []).map((item) => [item.id, item]))
    for (const item of turn.items) items.set(item.id, mergeItem(items.get(item.id), item))
    turns.set(turn.id, {
      ...previous,
      ...turn,
      startedAt: previous?.startedAt ?? turn.startedAt,
      completedAt: turn.completedAt ?? previous?.completedAt,
      durationMs: turn.durationMs ?? previous?.durationMs,
      actualModel: turn.actualModel ?? previous?.actualModel,
      status: turn.status === 'unknown' ? (previous?.status ?? turn.status) : turn.status,
      hasActivity: mergeActivity(previous?.hasActivity, turn.hasActivity),
      items: [...items.values()],
    })
  }
  return [...turns.values()]
}

// A small current tail can fill gaps within loaded turns and append new turns.
// A missing anchor means continuity cannot be guaranteed.
export function mergeLive(loaded: Turn[], recent: Turn[]): Turn[] | null {
  const existingKeys = new Set(loaded.flatMap((t) => t.items.map((i) => itemKey(t.id, i.id))))
  const anchor = recent.findIndex((turn) =>
    turn.items.some((item) => existingKeys.has(itemKey(turn.id, item.id))),
  )
  if (existingKeys.size && recent.some((turn) => turn.items.length) && anchor === -1) return null

  const byTurn = new Map(recent.map((turn) => [turn.id, turn]))
  const updated = loaded.map((turn) => {
    const latest = byTurn.get(turn.id)
    if (!latest) return turn
    return {
      ...turn,
      ...latest,
      completedAt: latest.completedAt ?? turn.completedAt,
      durationMs: latest.durationMs ?? turn.durationMs,
      status: latest.status === 'unknown' ? turn.status : latest.status,
      hasActivity: mergeActivity(turn.hasActivity, latest.hasActivity),
      actualModel: latest.actualModel ?? turn.actualModel,
      items: mergeOrderedItems(turn.items, latest.items),
    }
  })
  const previousTurns = new Set(loaded.map((turn) => turn.id))
  return [...updated, ...recent.slice(Math.max(anchor, 0)).filter((turn) => !previousTurns.has(turn.id))]
}

// Missing activity metadata must remain queryable when merging partial turns.
function mergeActivity(a?: boolean, b?: boolean) {
  return a || b || (a ?? b)
}
