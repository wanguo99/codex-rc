import type { TaskSection } from '../../domain/session'
import type { ApiSchema as Schema } from './schema'
import { normalizeHistoryPage } from './sessions'
import { sessionConnectionChanged, type SessionRef } from '../../domain/scope'
import { get, threadPath, checkThread } from './requests'

export async function readChildTranscript(
  ref: SessionRef,
  child: string,
  cursor: string | null,
  signal: AbortSignal,
) {
  const path = threadPath(ref) + '/children/' + encodeURIComponent(child)
  const params = new URLSearchParams({ epoch: ref.epoch, ...(cursor ? { cursor } : {}) })
  const page = await get<Schema<'TargetTranscript'>>(path + '/transcript?' + params, signal)
  if (page.targetId !== ref.target || page.epoch !== ref.epoch || page.threadId !== child)
    throw new Error('子智能体连接已变化。')
  return normalizeHistoryPage(page)
}

export async function readSessionDetails(ref: SessionRef, signal: AbortSignal, section?: TaskSection) {
  const result = await get<Schema<'TargetDetails'>>(
    threadPath(ref) + '/details' + (section ? '?section=' + section : ''),
    signal,
  )
  checkThread(ref, result)
  if (result.thread.id !== ref.threadId) throw sessionConnectionChanged()
  return {
    children: result.children?.items ?? [],
    moreChildren: result.children?.more,
    hasGoals: !!result.goal,
    hasChildren: !!result.children,
    plan: result.plan,
    lastPlan: result.lastPlan,
    planConfirmedAt: result.planConfirmedAt,
    lastPlanConfirmedAt: result.lastPlanConfirmedAt,
    planReportId: result.thread.planReportId,
    planIssue: result.planIssue,
    proposal: result.proposal,
    proposalPending: result.proposalPending,
    adoptedProposal: result.adoptedProposal,
    attachmentSupported: result.goal?.attachmentSupported === true,
    creationModes: result.goal?.creationModes === true,
    goal: result.goal?.goal ?? null,
    unavailable: section ? section !== 'plan' && !result[section] : !result.children || !result.goal,
  }
}
