import type { EnvironmentSummary } from '../domain/environment'

export interface EnvironmentPort {
  listEnvironments(signal: AbortSignal): Promise<EnvironmentSummary[]>
}
