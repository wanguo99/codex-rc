import type { components } from './generated-api'

import type { ThreadSummary, State, ThreadDetail, Turn, Pending, HistoryPage } from './domain/session'
export * from './domain/session'

export type WireState = components['schemas']['StateResponse']
export type WireThread = components['schemas']['ThreadSummary']
export type WireDetail = components['schemas']['ThreadDetail']
export function normalizeHistoryPage(wire: components['schemas']['TranscriptPage']): HistoryPage {
  if (
    !Array.isArray(wire?.turns) ||
    wire.turns.some(
      (turn) =>
        typeof turn.id !== 'string' ||
        !Array.isArray(turn.items) ||
        turn.items.some((item) => typeof item.id !== 'string' || typeof item.type !== 'string'),
    ) ||
    (wire.nextCursor != null && typeof wire.nextCursor !== 'string')
  )
    throw new Error('会话消息格式不兼容。')
  return {
    turns: wire.turns.map((turn) => ({
      ...turn,
      status: typeof turn.status === 'string' ? turn.status : 'unknown',
    })) as Turn[],
    nextCursor: wire.nextCursor ?? null,
  }
}
export function normalizeActivityPage(
  wire: components['schemas']['ActivityPage'],
): import('./domain/session').ActivityPage {
  if (
    !Array.isArray(wire?.items) ||
    wire.items.some((item) => typeof item.id !== 'string' || typeof item.type !== 'string') ||
    (wire.nextCursor != null && typeof wire.nextCursor !== 'string')
  )
    throw new Error('执行记录格式不兼容。')
  return { items: wire.items, nextCursor: wire.nextCursor ?? null }
}
export function normalizeItemContent(
  wire: components['schemas']['ItemContentResponse'],
): import('./domain/session').ItemContentPage {
  if (
    typeof wire?.text !== 'string' ||
    (wire.nextOffset != null && (!Number.isInteger(wire.nextOffset) || wire.nextOffset < 0))
  )
    throw new Error('执行记录内容格式不兼容。')
  return { text: wire.text, nextOffset: wire.nextOffset ?? null }
}
export function normalizeThread(wire: WireThread): ThreadSummary {
  if (
    !wire ||
    typeof wire.id !== 'string' ||
    typeof wire.title !== 'string' ||
    typeof wire.cwd !== 'string' ||
    !Array.isArray(wire.flags) ||
    !Number.isInteger(wire.pendingCount) ||
    (wire.pendingKeys !== undefined &&
      (!Array.isArray(wire.pendingKeys) || !wire.pendingKeys.every((key) => typeof key === 'string'))) ||
    typeof wire.needsAttention !== 'boolean' ||
    typeof wire.canSend !== 'boolean'
  )
    throw new Error('会话数据格式不兼容。')
  const preview = wire.lastMessage
  return {
    ...wire,
    model: wire.model ?? null,
    status: wire.status ?? 'unknown',
    activeTurnId: wire.activeTurnId ?? null,
    tokenUsage: wire.tokenUsage as ThreadSummary['tokenUsage'],
    lastMessage:
      preview && (preview.role === 'user' || preview.role === 'agent')
        ? { role: preview.role, preview: preview.preview }
        : null,
  }
}
export function normalizeState(wire: WireState): State {
  if (
    !wire ||
    typeof wire.epoch !== 'string' ||
    !Number.isInteger(wire.revision) ||
    wire.revision < 0 ||
    typeof wire.connected !== 'boolean' ||
    typeof wire.restricted !== 'boolean' ||
    !Array.isArray(wire.threads)
  )
    throw new Error('后台状态格式不兼容。')
  const threads = wire.threads.map(normalizeThread)
  if (new Set(threads.map((thread) => thread.id)).size !== threads.length)
    throw new Error('会话快照标识重复。')
  return { ...wire, threads }
}
export function normalizeDetail(wire: WireDetail): ThreadDetail {
  if (!Array.isArray(wire.turns) || !Array.isArray(wire.pending)) throw new Error('会话详情格式不兼容。')
  return {
    ...normalizeThread(wire),
    turns: wire.turns as unknown as Turn[],
    pending: wire.pending as unknown as Pending[],
    historyCursor: wire.historyCursor ?? null,
    historyTruncated: wire.historyTruncated,
  }
}
