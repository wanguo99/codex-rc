import type { ThreadSummary, Turn } from './types'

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
