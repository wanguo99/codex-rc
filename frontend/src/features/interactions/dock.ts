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
  mustVerify: boolean
  lastReadAt: number
  lastStatus: RequestScopeStatus
}
export const keyOf = ({ target, epoch, threadId }: SessionRef) => sessionKey(target, epoch, threadId)
export type Entry = { group: Group; response?: OperationState } & (
  InteractionCard | { key: string; request?: undefined; batch?: undefined }
)
