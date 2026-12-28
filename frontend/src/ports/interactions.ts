import type { EnvironmentScope } from '../domain/scope'
export type PendingSummary = {
  threadId: string
  title: string
  pendingKeys: string[]
  pendingCount: number
  pendingUncertain: boolean
  attached: boolean
  blockingAttention: boolean | null
}
export type PendingIndexSnapshot = EnvironmentScope & {
  revision: number
  complete: boolean
  items: PendingSummary[]
}

export interface PendingIndexPort {
  readPendingIndex(
    scope: EnvironmentScope,
    signal: AbortSignal,
    onBusy?: () => void,
  ): Promise<PendingIndexSnapshot>
}
