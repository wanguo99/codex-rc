export type QueueItem = { id: string; text: string; editable: boolean; truncated: boolean }
export type QueueSnapshot = { available: boolean; items: QueueItem[]; snapshot: string | null }
type ExpectedSnapshot = { expectedSnapshot: string }
export type QueueCommand = ExpectedSnapshot &
  (
    | { kind: 'queue_add'; text: string }
    | { kind: 'queue_update'; itemId: string; text: string }
    | { kind: 'queue_delete'; itemId: string }
    | { kind: 'queue_reorder'; order: string[] }
    | { kind: 'queue_start'; itemId: string }
  )

/** Only the native queue operations are accepted by this adapter mapping. */
export function queueRequest(base: string, command: QueueCommand) {
  const expected = { expectedSnapshot: command.expectedSnapshot }
  switch (command.kind) {
    case 'queue_add':
      return { path: base, method: 'POST', body: { ...expected, text: command.text } }
    case 'queue_update':
      return {
        path: base + '/' + encodeURIComponent(command.itemId),
        method: 'PATCH',
        body: { ...expected, text: command.text },
      }
    case 'queue_delete':
      return { path: base + '/' + encodeURIComponent(command.itemId), method: 'DELETE', body: expected }
    case 'queue_reorder':
      return { path: base + '/reorder', method: 'POST', body: { ...expected, order: command.order } }
    case 'queue_start':
      return { path: base + '/start', method: 'POST', body: { ...expected, itemId: command.itemId } }
  }
}
