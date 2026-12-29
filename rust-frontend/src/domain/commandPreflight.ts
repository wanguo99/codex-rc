import { operationBlocked, type CommandControl, type CommandRecord, type SessionCommand } from './operation'
import { planRequestKind, type PlanRequest } from './planRequest'

export class MessageInputChanged extends Error {}

// Only a peer's still-submitting message can be queued behind. Locally
// unresolved operations, unknown receipts and non-message writes stay blocking.
export function blocksSubmission(records: CommandRecord[], serial?: boolean) {
  return operationBlocked(
    serial ? records.filter((op) => op.action !== 'message' || op.state !== 'submitting') : records,
    null,
  )
}

export function messageReady(control: CommandControl) {
  const t = control.thread
  if (!t.canSend) return false
  if (t.status === 'active') return !!t.activeTurnId
  if (t.blockingAttention ?? t.needsAttention) return false
  if (t.status === 'systemError') return t.activeTurnId === null
  return t.status === 'idle'
}

export function prepareMessage(
  command: Extract<SessionCommand, { kind: 'message' }>,
  fresh: CommandControl,
  mode: CommandControl['thread']['collaborationMode'],
  planUpdate?: PlanRequest,
) {
  const t = fresh.thread
  // A peer may have ended the discussion. Never adopt another turn's
  // input version across a mode change, even if steering is supported.
  if (mode !== (t.collaborationMode ?? null))
    throw new MessageInputChanged('Plan 模式已变化，请核对后再发送。')
  if (planUpdate && planUpdate !== planRequestKind(fresh))
    throw new MessageInputChanged('会话状态已变化，请核对后再更新计划。')
  // Only an ordinary send may follow a running turn at preflight. A
  // stale idle view must never silently start a new turn after a fast reply.
  if (
    command.followCurrent &&
    fresh.serialMessages &&
    t.activeTurnId &&
    (!command.expectedTurnId || command.expectedTurnId === t.activeTurnId) &&
    fresh.inputVersion
  )
    command = { ...command, expectedTurnId: t.activeTurnId, inputVersion: fresh.inputVersion }
  if (
    fresh.permitted &&
    t.attached &&
    (command.expectedTurnId !== t.activeTurnId || command.inputVersion !== (fresh.inputVersion ?? undefined))
  )
    throw new MessageInputChanged(
      command.inputVersion && !fresh.inputVersion
        ? '无法核对输入版本，请刷新后再发送。'
        : '该会话已有新输入或新一轮，请核对后再发送。',
    )

  return command
}
