import type { EnvironmentScope } from '../domain/scope'
import type { Limits } from '../domain/usage'

export interface UsageReadPort {
  readLimits(scope: EnvironmentScope, signal: AbortSignal, onFirstDispatch?: () => void): Promise<Limits>
}
