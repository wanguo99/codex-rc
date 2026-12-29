import type { SessionRef } from '../../domain/scope'
import type { Item } from '../../domain/session'
import type {
  LiveItem,
  LiveTurn,
  LiveActivity,
  LiveCollaboration,
  LivePosition,
  LiveTranscript,
  ResetReason,
} from '../../domain/liveTranscript'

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
