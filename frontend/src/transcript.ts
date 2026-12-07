import type { Item, ThreadSummary, Turn } from './types'

export const TRANSCRIPT_PAGE_SIZE = 30
export const VIRTUALIZE_AFTER = 120

export function exportLoadedTranscript(thread: Pick<ThreadSummary, 'id' | 'title'>, turns: Turn[]) {
  if (!window.confirm('导出当前已加载的会话内容？文件可能含敏感信息，将保存在此浏览器的下载目录。')) return
  const payload = { threadId: thread.id, title: thread.title, scope: 'loaded-view', turns }
  const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'codex-rc-' + thread.id + '.json'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function transcriptBlocks(turns: Turn[]) {
  return turns.flatMap((turn) => {
    const blocks = []
    const size = 15
    // Keep the tail key stable, since the current activity panel lives there.
    const count = Math.max(1, Math.ceil(turn.items.length / size))
    for (let i = 0; i < count; i++) {
      const items = turn.items.slice(i * size, (i + 1) * size)
      const last = i === count - 1
      blocks.push({
        key: JSON.stringify([turn.id, last ? 'tail' : 'items', last ? null : items[0]?.id]),
        turn,
        items,
        first: i === 0,
        last,
        signature: JSON.stringify([
          turn.status,
          turn.startedAt,
          turn.completedAt,
          turn.durationMs,
          turn.hasActivity,
          items.map((item) => [
            item.id,
            item.status,
            item.text?.length,
            item.startedAtMs,
            item.completedAtMs,
          ]),
        ]),
      })
    }
    return blocks
  })
}

export const recordCount = (turns: Turn[]) => turns.reduce((count, turn) => count + turn.items.length, 0)

export function splitLatest(turns: Turn[], limit: number): { older: Turn[]; latest: Turn[] } {
  const older: Turn[] = [],
    latest: Turn[] = []
  let remaining = limit
  for (const turn of [...turns].reverse()) {
    const split = Math.max(0, turn.items.length - remaining)
    if (split) older.unshift({ ...turn, items: turn.items.slice(0, split) })
    if (split < turn.items.length || (!turn.items.length && turn.status === 'inProgress'))
      latest.unshift({ ...turn, items: turn.items.slice(split) })
    remaining -= turn.items.length - split
  }
  return { older, latest }
}

function mergeItem(old: Item | undefined, item: Item): Item {
  return {
    ...item,
    clientId: item.clientId ?? old?.clientId,
    startedAtMs: old?.startedAtMs ?? item.startedAtMs,
    completedAtMs: old?.completedAtMs ?? item.completedAtMs,
  }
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
      hasActivity: Boolean(previous?.hasActivity || turn.hasActivity),
      items: [...items.values()],
    })
  }
  return [...turns.values()]
}

// A small current tail updates loaded items and appends only items after the
// last common anchor. A missing anchor means continuity cannot be guaranteed.
export function mergeLive(loaded: Turn[], recent: Turn[]): Turn[] | null {
  const existingKeys = new Set(loaded.flatMap((t) => t.items.map((i) => itemKey(t.id, i.id))))
  const liveItems = recent.flatMap((t) => t.items.map((i) => ({ key: itemKey(t.id, i.id), item: i })))
  const liveByKey = new Map(liveItems.map(({ key, item }) => [key, item]))
  let lastOverlap = -1
  for (let i = 0; i < liveItems.length; i++) if (existingKeys.has(liveItems[i].key)) lastOverlap = i
  if (existingKeys.size && liveItems.length && lastOverlap === -1) return null

  const metadata = new Map(recent.map(({ items: _items, ...turn }) => [turn.id, turn]))
  const updated = loaded.map((turn) => ({
    ...turn,
    ...metadata.get(turn.id),
    completedAt: metadata.get(turn.id)?.completedAt ?? turn.completedAt,
    durationMs: metadata.get(turn.id)?.durationMs ?? turn.durationMs,
    status:
      metadata.get(turn.id)?.status === 'unknown'
        ? turn.status
        : (metadata.get(turn.id)?.status ?? turn.status),
    hasActivity: Boolean(turn.hasActivity || metadata.get(turn.id)?.hasActivity),
    actualModel: metadata.get(turn.id)?.actualModel ?? turn.actualModel,
    items: turn.items.map((item) => {
      const live = liveByKey.get(itemKey(turn.id, item.id))
      return live ? mergeItem(item, live) : item
    }),
  }))
  const suffix = new Set(liveItems.slice(lastOverlap + 1).map(({ key }) => key))
  return mergePages(
    updated,
    recent
      .map((turn) => ({ ...turn, items: turn.items.filter((item) => suffix.has(itemKey(turn.id, item.id))) }))
      .filter(
        (turn) =>
          turn.items.length || (turn.status === 'inProgress' && !loaded.some((t) => t.id === turn.id)),
      ),
  )
}
