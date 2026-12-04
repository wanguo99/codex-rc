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
