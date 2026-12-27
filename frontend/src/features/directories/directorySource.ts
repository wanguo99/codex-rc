import type { EnvironmentScope } from '../../domain/scope'
import type { DirectoryPage, DirectoryTreePage, DirectoryTreeQuery } from '../../domain/lifecycle'

export interface DirectorySource {
  read(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal): Promise<DirectoryPage>
  browse(scope: EnvironmentScope, query: DirectoryTreeQuery, signal: AbortSignal): Promise<DirectoryTreePage>
  mkdir(
    scope: EnvironmentScope,
    input: { parent: string; name: string },
    signal: AbortSignal,
  ): Promise<DirectoryTreePage>
  notSent(error: unknown): boolean
}
