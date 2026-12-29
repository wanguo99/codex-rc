import type { ProjectFilePort } from './projectFiles'
import type { SessionRef } from '../domain/scope'
import type { Pending, Answer } from '../domain/session'
import type {
  CommandControl,
  CommandRecord,
  SessionCommand,
  OperationHistoryItem,
  OperationHistoryQuery,
  OperationHistoryPage,
} from '../domain/operation'

export type InteractionSnapshot = {
  attached: boolean
  needsAttention: boolean
  pendingUncertain: boolean
  permitted: boolean
  messagePermitted: boolean
  pending: Pending[]
  operations: CommandRecord[]
}

export interface OperationHistoryPort {
  readOperationHistory(
    target: string,
    query: OperationHistoryQuery,
    signal: AbortSignal,
  ): Promise<OperationHistoryPage>
  reviewOperation(
    item: OperationHistoryItem,
    signal: AbortSignal,
    ready?: () => boolean,
  ): Promise<CommandRecord>
}
export interface CommandReadPort {
  readCollaboration(
    ref: SessionRef,
    signal: AbortSignal,
  ): Promise<{
    mode: 'default' | 'plan' | null
    revision: string | null
    supported: boolean
  }>
  readInteractionPreview(
    ref: SessionRef,
    signal: AbortSignal,
  ): Promise<Pick<InteractionSnapshot, 'attached' | 'needsAttention' | 'pendingUncertain' | 'pending'>>
  readInteractions(ref: SessionRef, signal: AbortSignal): Promise<InteractionSnapshot>
}
export interface CommandPort extends ProjectFilePort, CommandReadPort {
  changeGoal(
    ref: SessionRef,
    change: import('../domain/session').GoalChange,
    onId: (id: string) => void,
  ): Promise<CommandRecord>
  submitInteraction(
    ref: SessionRef,
    key: string,
    answer: Answer & { contextVersion: string },
    onId: (id: string) => void,
  ): Promise<CommandRecord>
  readCommandControl(ref: SessionRef, signal: AbortSignal): Promise<CommandControl>
  readCommand(ref: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord>
  submitCommand(ref: SessionRef, command: SessionCommand, onId: (id: string) => void): Promise<CommandRecord>
}
