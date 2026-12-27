import type { CatalogPage, CatalogQuery } from '../../domain/environment'
import type { EnvironmentScope } from '../../domain/scope'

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
export type CatalogFailure = (
  cause: unknown,
) => 'expired' | 'denied' | 'transient' | 'conflict' | 'unsupported' | undefined
