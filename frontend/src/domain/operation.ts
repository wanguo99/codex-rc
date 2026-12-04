export type OperationState = 'submitting' | 'awaiting_confirmation' | 'confirmed' | 'rejected' | 'unknown'
export function operationBlocked(
  items: readonly { state: OperationState; reviewed?: boolean }[],
  lost: string | null,
) {
  return (
    !!lost ||
    items.some(
      (op) =>
        op.state === 'submitting' ||
        op.state === 'awaiting_confirmation' ||
        (op.state === 'unknown' && !op.reviewed),
    )
  )
}

export type SessionCommand =
  | import('./queue').QueueCommand
  | { kind: 'message'; text: string; expectedTurnId: string | null; images?: string[] }
  | { kind: 'interrupt'; expectedTurnId: string }

export type CommandRecord = { id: string; state: OperationState; reviewed?: boolean }
export type CommandControl = {
  thread: import('./session').ThreadSummary
  permitted: boolean
  approvalPermitted: boolean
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
