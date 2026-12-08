import type { EnvironmentScope } from './scope'

export type Organization = {
  pins: string[]
  manualOrder: string[]
  seen: Record<string, string | null>
}
export type PreferenceSnapshot = EnvironmentScope & {
  scope: string | null
  revision: number
  writable: boolean
  temporary: boolean
  data: Organization
}
export interface PreferencePort {
  readPreferences(scope: EnvironmentScope, signal: AbortSignal): Promise<PreferenceSnapshot>
  writePreferences(current: PreferenceSnapshot, data: Organization): Promise<PreferenceSnapshot>
}
export const emptyOrganization = (): Organization => ({
  pins: [],
  manualOrder: [],
  seen: {},
})
