import type { EnvironmentScope, SessionRef } from '../domain/scope'
import type { CommandRecord } from '../domain/operation'

export interface PlanTool {
  enabled: boolean | null
  effective: boolean | null
  writable: boolean
  revision: string | null
  reason: 'unsupported' | 'profile' | 'overridden' | 'unverified' | null
  pendingOperationId?: string | null
}
export interface PlanRelease {
  state: 'ready' | 'busy' | 'pending' | 'goal' | 'waiting' | 'unavailable' | 'unsaved'
  enabled: boolean | null
  revision: string | null
  pendingOperationId?: string | null
}
export interface PlanSettingsPort {
  read(scope: EnvironmentScope, signal: AbortSignal): Promise<PlanTool>
  change(
    scope: EnvironmentScope,
    enabled: boolean,
    expectedRevision: string,
    onId: (id: string) => void,
  ): Promise<CommandRecord>
  check(
    scope: EnvironmentScope,
    id: string,
    signal: AbortSignal,
    review: boolean,
    ready: () => boolean,
  ): Promise<CommandRecord>
}
export interface PlanReleasePort {
  inspect(scope: SessionRef, signal: AbortSignal): Promise<PlanRelease>
  release(scope: SessionRef, expectedRevision: string, onId: (id: string) => void): Promise<CommandRecord>
  check(scope: SessionRef, id: string, signal: AbortSignal): Promise<CommandRecord>
}

// Both entry points share the same stateless transport. Keep code loading
// separate from inspection so merely opening either panel never writes.
export interface PlanToolsPort {
  settings(): Promise<PlanSettingsPort>
  release(): Promise<PlanReleasePort>
}
export const planToolsKey = Symbol()
