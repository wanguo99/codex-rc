import type { IdentityContext } from '../domain/scope'

export type AuthState = {
  authenticated: boolean
  mustChangePassword: boolean
  promptLibraryAccess: boolean
  manageThreads: boolean
  deleteThreads: boolean
  accountTickets?: boolean
  accountRecovery?: boolean
  publicRegistration?: boolean
  manageUpdates?: boolean
  canOffboard?: boolean
  rememberDays?: number
  randomInitialPassword?: boolean
  identity: IdentityContext | null
  account?: {
    name: string
    roleLabel: string
    workspace?: string
    canChangePassword: boolean
    platformAdmin?: boolean
  }
}
export type LoginInput = { username: string; password: string; remember: boolean }

export type LogoutResult = 'ended' | 'active' | 'replaced'
export type LogoutExchange = (device: string, write: boolean, signal: AbortSignal) => Promise<LogoutResult>

export interface IdentityPort {
  identity(signal: AbortSignal): Promise<AuthState>
  login(input: LoginInput, signal: AbortSignal): Promise<void>
  logout: LogoutExchange
  bindSessionDevice(id: string | null, invalidate?: boolean): void
  bindMutationReadiness(handler: (() => boolean) | null): void
  resetReadConnection(): void
  readonly expiredEvent: string
}
