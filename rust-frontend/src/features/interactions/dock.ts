import { questionSummary, UNKNOWN_INTERACTION } from '../../domain/interactionWindows'
import type { PanelProps } from './panel'
import type { Answer, Pending } from '../../domain/session'
import { sessionKey, type SessionRef } from '../../domain/scope'
import type { OperationState } from '../../domain/operation'
import type {
  InteractionCard,
  PendingDraft,
  RequestScopeStatus,
  RequestSource,
  RequestWindowSnapshot,
} from '../../domain/interactionWindows'

export type Group = {
  source: RequestSource
  automatic: boolean
  snapshot: RequestWindowSnapshot | null
  error: string
  notices: Map<string, string>
  windowErrors: Map<string, string>
  drafts: Map<string, PendingDraft>
  loading: boolean
  refresh: boolean
  urgent: boolean
  unavailable: boolean
  mustVerify: boolean
  lastReadAt: number
  lastStatus: RequestScopeStatus
}
export const keyOf = ({ target, epoch, threadId }: SessionRef) => sessionKey(target, epoch, threadId)
export type Entry = { group: Group; response?: OperationState } & (
  InteractionCard | { key: string; request?: undefined; batch?: undefined }
)

export interface DockProps extends PanelProps {
  sources: RequestSource[]
  status: (scope: SessionRef) => RequestScopeStatus
  previewQueued?: (scope: SessionRef, request: Pending, answer: Answer) => (() => void) | undefined
  automatic: (scope: SessionRef) => boolean
  canNotify: (scope: SessionRef) => boolean
  layoutKey?: string
}

export function previewTitle(entry: Entry) {
  const title = questionSummary(entry.request) || (entry.request?.title ?? '待处理交互')
  if (entry.response === 'unknown') return '结果待核对 · ' + title
  if (entry.request && entry.group.windowErrors.has(entry.request.key)) return '提交未完成 · ' + title
  if (entry.request?.submitted || entry.response) return '已提交，等待确认'
  return title
}
export function requestError(entry: Entry) {
  return entry.response === 'unknown'
    ? UNKNOWN_INTERACTION
    : entry.request && entry.group.windowErrors.get(entry.request.key)
}
