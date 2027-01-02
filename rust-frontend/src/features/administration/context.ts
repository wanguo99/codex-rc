import type { IdentityContext } from '../../domain/scope'

export type AdministrationContext = {
  panel: 'targets' | 'users' | null
  identity: IdentityContext
  identityCurrent: (identity: IdentityContext, signal?: AbortSignal) => boolean
  identityWriteReady: (identity: IdentityContext, signal?: AbortSignal) => boolean
  name: string
  admin: boolean
  accountTickets: boolean
  accountRecovery: boolean
  canOffboard: boolean
  randomPassword: boolean
  verifySensitive: (identity: IdentityContext, signal: AbortSignal) => Promise<boolean>
}
