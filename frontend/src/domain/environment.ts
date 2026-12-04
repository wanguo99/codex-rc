import type { EnvironmentRef, EnvironmentScope } from './scope'
import type { ThreadSummary } from './session'

export type EnvironmentSummary = EnvironmentRef & {
  label: string
  manageable: boolean
  creationRestricted?: boolean
  connection: 'offline' | 'connecting' | 'online' | 'failed' | 'unknown'
}
export type CatalogPage = EnvironmentScope & {
  rows: ThreadSummary[]
  nextCursor: string | null
  loadedIds: string[]
  loadedComplete: boolean
}
export type EnvironmentCatalogResult =
  (EnvironmentRef & { kind: 'loading' | 'unavailable' }) | { kind: 'ready'; page: CatalogPage }
export type CatalogQuery = { search: string; archived: boolean }
