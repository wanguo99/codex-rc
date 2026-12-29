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

export type ChecklistAttempt = {
  before?: string | null
  turn: string | null
  previous: SessionDetails['plan']
  ended?: boolean
  expired?: boolean
}

// A revision can change because a plan moved to history. Conversely a report
// of identical steps has a new receipt. Only this turn's receipt is conclusive.
export function checklistReport(attempt: ChecklistAttempt | undefined, data: SessionDetails) {
  if (!attempt || !data.planReportId || attempt.before === data.planReportId) return ''
  if (data.planIssue) return data.planIssue
  const { plan } = data
  if (!plan?.steps.length || (attempt.turn && attempt.turn !== plan.turnId)) return ''
  const old = attempt.previous?.steps
  const same =
    old?.length === plan.steps.length &&
    old.every((item, i) => item.step === plan.steps[i].step && item.status === plan.steps[i].status)
  return same ? '已收到本轮清单，阶段和进度未变。' : '已收到本轮清单。'
}
