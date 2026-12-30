export type OperationState = 'submitting' | 'awaiting_confirmation' | 'confirmed' | 'rejected' | 'unknown'
const uuid = /^(?:[\da-f]{32}|[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12})$/i
export const isOperationId = (id: unknown): id is string => typeof id === 'string' && uuid.test(id)
export const operationKey = (id: string) => (isOperationId(id) ? id.replaceAll('-', '').toLowerCase() : id)
export const sameOperationId = (left: string, right: string) => operationKey(left) === operationKey(right)

// Manual review unlocks an unknown operation but does not assert its outcome.
// An authoritative terminal result always wins over an older snapshot.
export function previousWins(
  previous: Pick<CommandRecord, 'state' | 'reviewed'>,
  next: Pick<CommandRecord, 'state' | 'reviewed'>,
) {
  return (
    previous.state === 'confirmed' ||
    previous.state === 'rejected' ||
    (operationSettled(previous) && next.state !== 'confirmed' && next.state !== 'rejected') ||
    (previous.state === 'awaiting_confirmation' && next.state === 'submitting')
  )
}
export function operationSettled(op: { state: OperationState; reviewed?: boolean }) {
  return op.state === 'confirmed' || op.state === 'rejected' || (op.state === 'unknown' && !!op.reviewed)
}

export function operationBlocked(
  items: readonly { state: OperationState; reviewed?: boolean }[],
  lost: string | null,
) {
  return !!lost || items.some((op) => !operationSettled(op))
}

export type SessionCommand =
  | import('./usage').SettingsCommand
  | {
      kind: 'message'
      followCurrent?: boolean
      inputVersion?: string
      text: string
      expectedTurnId: string | null
      images?: string[]
      files?: import('./fileAttachments').FileAttachment[]
    }
  | { kind: 'interrupt'; expectedTurnId: string }

export type CommandRecord = {
  id: string
  state: OperationState
  reviewed?: boolean
  action?: string
  goalStart?: 'observed' | 'sent' | 'skipped' | 'unknown'
}
export type OperationHistoryQuery = {
  operationId?: string
  threadId?: string
  state?: OperationState
  cursor?: string
}
export type OperationHistoryItem = CommandRecord & {
  target: string
  threadId: string | null
  resourceId?: string
  updatedAt?: number
}
export type OperationHistoryPage = { items: OperationHistoryItem[]; nextCursor: string | null }
export type CommandControl = {
  targetRevision?: number
  /** A directory denial retires saved inputs. A temporary outage only hides them. */
  targetDenied?: boolean
  serialMessages?: boolean
  inputVersion?: string | null
  projectDirectoryVersion?: string
  quotaRecovery?: import('./usage').QuotaRecovery
  thread: import('./session').ThreadSummary
  attachmentPending: boolean
  permitted: boolean
  approvalPermitted: boolean
  settingsPermitted: boolean
  operations: CommandRecord[]
}
export function parseOperationState(value: unknown): OperationState {
  if (
    value === 'confirmed' ||
    value === 'rejected' ||
    value === 'submitting' ||
    value === 'awaiting_confirmation'
  )
    return value
  return 'unknown'
}

// The caller has already scoped the journal to the authorized target.
export function confirmedCreation<T extends CommandRecord & { resourceId?: string }>(
  records: T[],
  id: string,
) {
  return records.find(
    (record) =>
      sameOperationId(record.id, id) &&
      record.action === 'create' &&
      record.state === 'confirmed' &&
      record.resourceId?.trim(),
  )
}
