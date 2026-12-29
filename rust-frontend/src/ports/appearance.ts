import type { PersonalSettings } from '../domain/appearance'

export interface PersonalSnapshot {
  revision: number
  settings: Partial<PersonalSettings> | null
}

export interface AppearancePort {
  deviceLifetime(): AbortSignal
  read(signal: AbortSignal, once: boolean): Promise<PersonalSnapshot>
  save(revision: number, settings: PersonalSettings): Promise<PersonalSnapshot>
  failure(error: unknown): { conflict?: boolean; retryAfterMs?: number; skipRead?: boolean }
}
