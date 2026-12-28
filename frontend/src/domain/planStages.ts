import type { PlanStageOrder } from './appearance'
import type { SessionDetails, ThreadSummary } from './session'

// A turn change can arrive before its detail read. Do not credit the old
// list's completion count to the new turn, even briefly.
export function currentSteps(data: SessionDetails, thread: ThreadSummary) {
  const { plan } = data
  const id = thread.activeTurnId
  return thread.attached && plan && (!id || id === plan.turnId) ? plan.steps : []
}

// Keep native indices for numbering and the current step in either list.
function rank({ status }: { status: string }) {
  return status === 'inProgress' ? 0 : status === 'completed' ? 2 : 1
}
export function orderedStages(order: PlanStageOrder, items: NonNullable<SessionDetails['plan']>['steps']) {
  const rows = items.map((step, index) => ({ ...step, index }))
  if (order === 'unfinished') return rows.sort((a, b) => rank(a) - rank(b))
  return order === 'forward' ? rows : rows.reverse()
}
