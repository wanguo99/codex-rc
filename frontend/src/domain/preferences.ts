import type { EnvironmentScope } from './scope'
import type { Preferences } from '../preferences'

export type Organization = Omit<Preferences, 'collapsed'>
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
  hidden: [],
  manualOrder: [],
  seen: {},
  tags: [],
  tagAssignments: {},
})
