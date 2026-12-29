import type { StageSort } from '../../appearance'
import type { TaskPanelPort } from '../../ports/tasks'
import type { ModeSwitch, usePlanMode, PlanCommands } from '../../application/commands/usePlanMode'
import type { PlanRequest } from '../../domain/planRequest'
import type { ThreadSummary } from '../../domain/session'
import type { SessionRef } from '../../domain/scope'
import type { CommandRecord } from '../../domain/operation'

export type TaskContext = {
  preview?: boolean
  adapter: TaskPanelPort
  scope: SessionRef
  catalogThread?: ThreadSummary
  current: (signal?: AbortSignal) => boolean
  writable: (signal?: AbortSignal) => boolean
  changeGoal: PlanCommands['changeGoal']
  reviewGoal: (scope: SessionRef, result: CommandRecord) => void
  environment: string
  stageSort: StageSort
  requestPlan?: (scope: SessionRef, text: string, signal: AbortSignal, kind: PlanRequest) => Promise<string>
  mode?: ModeSwitch
  back?: () => void
  startPlan: ReturnType<typeof usePlanMode>['startPlan']
}
