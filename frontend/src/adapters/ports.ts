import type {
  EnvironmentSummary,
  EnvironmentCatalogResult,
  CatalogQuery,
  CatalogPage,
} from '../domain/environment'
import type { IdentityContext, SessionRef, EnvironmentScope, EnvironmentVersions } from '../domain/scope'
import type { PreferencePort } from '../domain/preferences'
import type { HistoryPage } from '../domain/session'

export type AuthState = {
  authenticated: boolean
  method: 'password' | 'token' | 'ssh'
  mustChangePassword: boolean
  identity: IdentityContext | null
}
export type LoginInput = { username: string; password: string; remember: boolean }
export type PendingSummary = {
  threadId: string
  title: string
  pendingKeys: string[]
  pendingCount: number
  pendingUncertain: boolean
  attached: boolean
  blockingAttention: boolean | null
}
export type PendingIndexSnapshot = EnvironmentScope & {
  revision: number
  complete: boolean
  items: PendingSummary[]
}

export type WorkspaceEvent = { kind: 'versions'; versions: EnvironmentVersions } | { kind: 'disconnected' }

export interface WorkspaceReader extends PreferencePort {
  readonly environmentLabels: boolean
  readonly passwordEndpoint: string
  identity(signal: AbortSignal): Promise<AuthState>
  login(input: LoginInput): Promise<void>
  logout(): Promise<void>
  listEnvironments(signal: AbortSignal): Promise<EnvironmentSummary[]>
  loadCatalog(query: CatalogQuery, signal: AbortSignal): Promise<EnvironmentCatalogResult[]>
  readCatalogPage(
    scope: EnvironmentScope,
    query: CatalogQuery,
    cursor: string,
    signal: AbortSignal,
  ): Promise<CatalogPage>
  readTranscript(ref: SessionRef, query: { archived: boolean }, signal: AbortSignal): Promise<HistoryPage>
  readPendingIndex(scope: EnvironmentScope, signal: AbortSignal): Promise<PendingIndexSnapshot>
  subscribe(identity: IdentityContext, listener: (event: WorkspaceEvent) => void): () => void
}
