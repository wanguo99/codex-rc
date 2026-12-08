export type OperationState = 'submitting' | 'awaiting_confirmation' | 'confirmed' | 'rejected' | 'unknown'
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
      text: string
      expectedTurnId: string | null
      images?: string[]
      files?: import('./fileAttachments').FileAttachment[]
    }
  | { kind: 'interrupt'; expectedTurnId: string }

export type CommandRecord = { id: string; state: OperationState; reviewed?: boolean }
export type OperationHistoryQuery = {
  operationId?: string
  threadId?: string
  state?: OperationState
  cursor?: string
}
export type OperationHistoryItem = CommandRecord & {
  target: string
  threadId: string | null
  action?: string
  updatedAt?: number
}
export type OperationHistoryPage = { items: OperationHistoryItem[]; nextCursor: string | null }
export type CommandControl = {
  thread: import('./session').ThreadSummary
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
