import type { ThreadSummary, Turn } from './domain/session'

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
          turn.failureMessage,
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

// Vue keys are local to a sibling list. Keep a sender's bubble in its own
// keyed block before and after it acquires a native turn and message anchor.
// Normal history still uses measured blocks, with one activity footer per turn.
type Block = ReturnType<typeof transcriptBlocks>[number]

// Per-reader only. Paging and live patches share immutable history turns,
// so a delta needs to rebuild just its changed blocks and their signatures.
export function createTranscriptBlocks() {
  const projected = new WeakMap<Turn, Block[]>()
  return (turns: Turn[]) =>
    turns.flatMap((turn) => {
      const prior = projected.get(turn)
      if (prior) return prior
      const next = transcriptBlocks([turn])
      projected.set(turn, next)
      return next
    })
}
type Delivery = import('./features/operations').OutgoingMessage
type DisplayBlock =
  | (Block & { renderKey?: string; delivery?: never })
  | {
      key: string
      signature: string
      last: false
      turn?: Turn
      delivery: Delivery
      items: Turn['items']
      renderKey?: never
    }

export function withDeliveries(
  blocks: Block[],
  pending: Delivery[],
  anchor: (turn: string, item: string) => string,
): DisplayBlock[] {
  if (!pending.length) return blocks
  const rows: DisplayBlock[] = []
  const before = new Map<string, Delivery[]>()
  const echoes = new Map<string, Delivery>()
  const unplaced = new Set(pending)
  for (const row of pending) {
    if (row.provisionalEcho) echoes.set(row.provisionalEcho, row)
    else if (row.before) before.set(row.before, [...(before.get(row.before) ?? []), row])
  }
  function bubble(delivery: Delivery, turn?: Turn, item: Turn['items'][number] = delivery) {
    unplaced.delete(delivery)
    rows.push({
      key: delivery.id,
      turn,
      items: [item],
      delivery,
      last: false,
      signature: JSON.stringify([delivery.state, item.text?.length, item.imageLines?.length]),
    })
  }
  for (const block of blocks) {
    let start = 0
    let renderKey = block.key
    for (const [i, item] of block.items.entries()) {
      if (item.type !== 'userMessage') continue
      const key = anchor(block.turn.id, item.id)
      const prior = before.get(key)
      const echo = echoes.get(key)
      if (!prior && !echo) continue
      if (i > start) {
        rows.push({
          ...block,
          key: renderKey + ':part',
          renderKey,
          items: block.items.slice(start, i),
          last: false,
        })
        renderKey = block.key + ':' + item.id
      }
      for (const entry of prior ?? []) bubble(entry)
      if (echo) bubble(echo, block.turn, item)
      start = i + Number(!!echo)
    }
    if (!start && renderKey === block.key) rows.push(block)
    else if (start < block.items.length || block.last)
      rows.push({ ...block, renderKey, items: block.items.slice(start) })
  }
  for (const row of unplaced) if (!row.provisionalEcho) bubble(row)
  return rows
}
