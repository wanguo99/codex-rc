import type { EnvironmentSummary } from '../domain/environment'
import type { Endpoint, SshInput, SshPlatform } from './enrollment'

type State = Exclude<EnvironmentSummary['connection'], 'unknown'>
export type ManagedTarget = {
  id: string
  label: string
  status: 'unconfigured' | 'disabled'
  manageable: boolean
  configRevision?: number
  connectionState?: State
  lastVerifiedAt?: number | null
}
export type RecoveryPolicy = 'legacy' | 'disabled' | 'enabled'
export type ConnectionStatus = {
  targetId: string
  state: State
  operationId?: string | null
  lastVerifiedAt?: number | null
  errorCode: string | null
  connectionEpoch?: string | null
  progress?: 'waiting' | 'checking' | 'starting' | null
  manuallyDisconnected?: boolean
  recoveryPolicy?: RecoveryPolicy
  recoveryRevision?: number
  binding?: Endpoint & { sshPlatform?: SshPlatform; hostFingerprint?: string }
}
export type PublicKey = { revision: number; publicKey: string; hasPrivateKey: boolean }
export type Candidate = PublicKey & { id: string }
export type CredentialState = {
  active: PublicKey | null
  candidate: Candidate | null
  savedPassword: { revision: string } | null
  canRememberPassword: boolean
}
export type Credential =
  | SshInput
  | { method: 'saved_password'; revision: string }
  | { method: 'dedicated'; revision: number }
  | { method: 'candidate'; candidateId: string; revision: number }

export interface CredentialPort {
  credentials(id: string, signal: AbortSignal): Promise<CredentialState>
  generate(id: string, publicKey: string | null, signal: AbortSignal): Promise<PublicKey>
  prepare(id: string, revision: number, signal: AbortSignal): Promise<Candidate>
  discard(id: string, candidate: string, signal: AbortSignal): Promise<void>
  forget(id: string, revision: string, signal: AbortSignal): Promise<void>
  connect(id: string, credential: Credential, signal: AbortSignal): Promise<ConnectionStatus>
}
export interface ConnectionPort extends CredentialPort {
  list(signal: AbortSignal): Promise<ManagedTarget[]>
  status(id: string, signal: AbortSignal): Promise<ConnectionStatus>
  reconnect(id: string, signal: AbortSignal): Promise<ConnectionStatus>
  disconnect(id: string, epoch: string, signal: AbortSignal): Promise<ConnectionStatus>
  recovery(
    id: string,
    policy: RecoveryPolicy,
    revision: number,
    epoch: string | null,
    signal: AbortSignal,
  ): Promise<ConnectionStatus>
  rename(id: string, label: string, revision: number, signal: AbortSignal): Promise<void>
  remove(id: string, signal: AbortSignal): Promise<void>
  failure(error: unknown): {
    expired: boolean
    inaccessible: boolean
    missing: boolean
    needsCredentials: boolean
    message: string
  }
}
