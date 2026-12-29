import type { CommandRecord, OperationState } from '../../domain/operation'
import type { RequestWindowSnapshot } from '../../domain/interactionWindows'
import type { Answer, Pending } from '../../domain/session'
import type { SessionRef } from '../../domain/scope'

export interface PanelProps {
  busy: boolean
  read: (scope: SessionRef, signal: AbortSignal, current: () => boolean) => Promise<RequestWindowSnapshot>
  responseState: (scope: SessionRef, key: string) => OperationState | undefined
  respond: (
    scope: SessionRef,
    request: Pending,
    answer: Answer,
    current: () => boolean,
  ) => Promise<CommandRecord>
}

export interface InlineProps extends PanelProps {
  scope: SessionRef & { hints?: readonly string[] }
  title: string
  environment: string
  revision: number
  pendingKeys: readonly string[]
  hiddenKeys: readonly string[]
  complete: boolean
  connected: boolean
  preview?: boolean
}
