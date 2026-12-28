import type { components } from './generated-api-v2'

import type { ThreadSummary, Turn, HistoryPage } from './domain/session'
export * from './domain/session'

export type WireThread = components['schemas']['ThreadSummary']
export function normalizeHistoryPage(wire: components['schemas']['TargetTranscript']): HistoryPage {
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
    prefetchOlder: wire.prefetchOlder === true,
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
  return { images: wire.images, text: wire.text, nextOffset: wire.nextOffset ?? null }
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
    (wire.planReleasePending !== undefined && typeof wire.planReleasePending !== 'boolean') ||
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
