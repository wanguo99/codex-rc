import type { CommandControl } from './operation'

export type PlanRequest = 'steps' | 'proposal'

// Keep a discussion request separate from a progress check, including on retry.
export function planRequestKind(control: CommandControl | null): PlanRequest | undefined {
  const t = control?.thread
  if (!control?.inputVersion || !t || t.needsAttention || t.pendingCount) return
  const idle = t.status === 'idle' && !t.activeTurnId
  if (t.collaborationMode === 'plan')
    return idle && t.modeRevision && !t.proposalPending && !t.flags.length ? 'proposal' : undefined
  // New RC threads may have a verified revision before the first mode notification.
  if (
    (t.collaborationMode === 'default' || (!t.collaborationMode && t.modeRevision)) &&
    (idle || (t.status === 'active' && t.activeTurnId))
  )
    return 'steps'
}
