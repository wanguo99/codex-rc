import { goalThreadIdle } from './composer'
import { operationBlocked, type CommandControl } from './operation'
import type { GoalChange, SessionDetails, ThreadSummary } from './session'

export function goalStartBlock(t: ThreadSummary) {
  if (t.needsAttention || t.pendingCount || t.pendingUncertain || t.flags.length)
    return '请先处理待交互请求。'
  if (t.status !== 'idle' || t.activeTurnId) return '请等会话空闲后再开始。'
  if (!t.modeRevision) return '会话模式待核对，暂时只能创建暂停目标。'
  return ''
}

// Compare both the panel and the authorized control with the mode the user
// confirmed. Either may already reflect a newer turn than the other.
export function checkGoalChange(
  control: CommandControl,
  thread: ThreadSummary,
  priorMode: ThreadSummary['modeRevision'],
  action: GoalChange['change'],
  creationMode: GoalChange['creationMode'],
  goal: SessionDetails['goal'] | undefined,
  stale: boolean,
  replace?: boolean,
) {
  const changed =
    stale ||
    (control.thread.goalRevision != null &&
      thread.goalRevision != null &&
      control.thread.goalRevision !== thread.goalRevision)
  if (
    !control.settingsPermitted ||
    !control.thread.attached ||
    operationBlocked(control.operations, null) ||
    (!replace && changed)
  )
    throw new Error('目标暂不可修改，请核对操作记录。')
  if (
    replace &&
    (changed ||
      action !== 'edit' ||
      !goal?.revision ||
      !goalThreadIdle(control.thread) ||
      !goalThreadIdle(thread))
  )
    throw new Error('会话或目标状态已变化，未替换目标。请核对后重试。')
  if (
    creationMode === 'start' &&
    [control.thread, thread].some((t) => t.modeRevision !== priorMode || goalStartBlock(t))
  )
    throw new Error('会话状态已变化，请核对后再开始。')
  if (
    (action === 'create' || action === 'resume') &&
    (thread.collaborationMode === 'plan' || control.thread.collaborationMode === 'plan')
  )
    throw new Error('请先退出 Plan 模式，再手动创建或恢复目标。')
}
