export type PlatformRole = 'admin' | 'user'
export type ManagedUser = {
  id: string
  username: string
  enabled: boolean
  platformRole: PlatformRole
  departed: boolean
  mustChangePassword: boolean
}
export type Ticket = {
  id: string
  username: string
  purpose: 'invite' | 'recovery'
  expiresAt: number
}
export type Enrollment = { username: string; platformRole: PlatformRole }
export type Invitation = { username: string; expiresInSeconds: number }
export interface AdministrationPort {
  directory(
    tickets: boolean,
    signal: AbortSignal,
  ): Promise<{
    users: ManagedUser[]
    tickets: Ticket[]
    unavailable: string[]
  }>
  create(input: Enrollment & { password: string }, signal: AbortSignal): Promise<void>
  generate(input: Enrollment, signal: AbortSignal): Promise<string>
  changeRole(id: string, role: PlatformRole, signal: AbortSignal): Promise<void>
  setEnabled(id: string, enabled: boolean, signal: AbortSignal): Promise<void>
  offboard(id: string, signal: AbortSignal): Promise<void>
  temporaryPassword(id: string, password: string, signal: AbortSignal): Promise<void>
  issue(
    ticket: Invitation | { username: string },
    signal: AbortSignal,
  ): Promise<{ username: string; code: string; expiresAt: number }>
  revoke(id: string, signal: AbortSignal): Promise<void>
  failure(error: unknown): { expired: boolean; inaccessible: boolean; message: string }
}
