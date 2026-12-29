import type { CatalogPage, CatalogQuery } from '../domain/environment'
import type { SessionRef, EnvironmentScope } from '../domain/scope'
import type { SessionTimes } from '../domain/session'

// The workspace supplies a single authorized reader for the entire projection.
export interface CatalogSource {
  scanCatalog(scope: EnvironmentScope): Promise<void>
  readActiveCatalog(target: string, signal: AbortSignal): Promise<CatalogPage>
  readTargetCatalog(target: string, query: CatalogQuery, signal: AbortSignal): Promise<CatalogPage>
  readCatalogPage(
    scope: EnvironmentScope,
    query: CatalogQuery,
    cursor: string | null,
    signal: AbortSignal,
  ): Promise<CatalogPage>
}
export interface CatalogPort extends CatalogSource {
  readMessageTime(ref: SessionRef, archived: boolean, signal: AbortSignal): Promise<SessionTimes>
}
export type CatalogFailure = (
  cause: unknown,
) => 'expired' | 'denied' | 'transient' | 'conflict' | 'unsupported' | undefined
