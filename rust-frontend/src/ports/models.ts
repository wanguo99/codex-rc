import type { SessionRef } from '../domain/scope'
import type { ModelCatalog, PermissionCatalog } from '../domain/usage'

export interface ModelCatalogPort<T = SessionRef> {
  readModels(ref: T, signal: AbortSignal): Promise<ModelCatalog>
  readProfiles(ref: T, signal: AbortSignal): Promise<PermissionCatalog>
}

// The standalone dialog can use an explicit API base. Workspace reads always
// use a scoped SessionRef and recheck the current pending index in the adapter.
export interface StandaloneCatalogPort extends ModelCatalogPort<string> {
  deviceLifetime(): AbortSignal
}
export const standaloneCatalogKey = Symbol()
