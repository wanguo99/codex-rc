import type { ApiSchema } from './schema'
import type { ActivityPage, HistoryPage, ItemContentPage, ThreadSummary, Turn } from '../../domain/session'

type WireThread = ApiSchema<'ThreadSummary'>
// Some H108 producers return stored proposals as raw plan items. Only
// project unambiguous text. Never merge or choose among duplicate IDs.
function historyReplies(items: ApiSchema<'TurnView'>['items']) {
  if (!items.some((item) => item.type === 'plan')) return items
  const counts = new Map<string, number>()
  for (const item of items) counts.set(item.id, (counts.get(item.id) ?? 0) + 1)
  return items.map((item) =>
    item.type === 'plan' &&
    item.id &&
    counts.get(item.id) === 1 &&
    typeof item.text === 'string' &&
    item.text.trim()
      ? { ...item, type: 'agentMessage' }
      : item,
  )
}
function invalidItems(items: ApiSchema<'TurnView'>['items']) {
  return (
    !Array.isArray(items) ||
    items.some((item) => typeof item.id !== 'string' || typeof item.type !== 'string')
  )
}

function invalidCursor(cursor: unknown) {
  return cursor != null && typeof cursor !== 'string'
}

export function normalizeHistoryPage(
  wire: ApiSchema<'TargetTranscript'>,
  mainTranscript = false,
): HistoryPage {
  if (
    !Array.isArray(wire?.turns) ||
    wire.turns.some((turn) => typeof turn.id !== 'string' || invalidItems(turn.items)) ||
    invalidCursor(wire.nextCursor)
  )
    throw new Error('会话消息格式不兼容。')
  return {
    prefetchOlder: wire.prefetchOlder === true,
    turns: wire.turns.map((turn) => ({
      ...turn,
      items: mainTranscript ? historyReplies(turn.items) : turn.items,
      status: typeof turn.status === 'string' ? turn.status : 'unknown',
    })) as Turn[],
    nextCursor: wire.nextCursor ?? null,
  }
}
export function normalizeActivityPage(wire: ApiSchema<'ActivityPage'>): ActivityPage {
  if (invalidItems(wire?.items) || invalidCursor(wire.nextCursor)) throw new Error('执行记录格式不兼容。')
  return { items: wire.items, nextCursor: wire.nextCursor ?? null }
}
export function normalizeItemContent(wire: ApiSchema<'ItemContentResponse'>): ItemContentPage {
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
