import { request } from '../http/client'
import type { ApiSchema as Schema } from './schema'
import type { EnvironmentScope } from '../../domain/scope'
import type { DirectoryTreeQuery } from '../../domain/lifecycle'
import { get, targetPath, matchesEnvironment } from './requests'

export async function readCreationModels(scope: EnvironmentScope, signal: AbortSignal) {
  // This optional picker has its own retry button. Do not loop on a gateway failure.
  return request<Schema<'ModelsResponse'>>(
    '/api/v2' + targetPath(scope.target) + '/models?epoch=' + encodeURIComponent(scope.epoch),
    undefined,
    'GET',
    AbortSignal.any([signal, AbortSignal.timeout(15000)]),
    false,
  )
}

function checkDirectoryPage(
  scope: EnvironmentScope,
  result: Schema<'DirectoryCandidates'> | Schema<'DirectoryTreePage'>,
  cursor: string | null,
) {
  if (!matchesEnvironment(scope, result)) throw new Error('连接已变化。')
  if (cursor && result.nextCursor === cursor) throw new Error('目录分页未推进。')
}

export async function readDirectories(scope: EnvironmentScope, cursor: string | null, signal: AbortSignal) {
  const query = cursor ? '?' + new URLSearchParams({ cursor }) : ''
  const result = await get<Schema<'DirectoryCandidates'>>(
    targetPath(scope.target) + '/directories' + query,
    signal,
  )
  checkDirectoryPage(scope, result, cursor)
  return {
    ...scope,
    items: result.paths.map((cwd) => ({ id: cwd, cwd })),
    nextCursor: result.nextCursor,
    complete: !result.nextCursor,
  }
}

export async function createDirectory(
  scope: EnvironmentScope,
  input: { parent: string; name: string },
  signal: AbortSignal,
) {
  const result = await request<Schema<'DirectoryTreePage'>>(
    '/api/v2' + targetPath(scope.target) + '/directories',
    { connectionEpoch: scope.epoch, ...input } satisfies Schema<'CreateDirectoryBody'>,
    'POST',
    signal,
  )
  if (!matchesEnvironment(scope, result)) throw new Error('连接已变化，请刷新目录核对。')
  return { ...scope, ...result }
}

export async function browseDirectories(
  scope: EnvironmentScope,
  query: DirectoryTreeQuery,
  signal: AbortSignal,
) {
  const { directory, cursor } = query
  const result = await request<Schema<'DirectoryTreePage'>>(
    '/api/v2' + targetPath(scope.target) + '/directory-tree',
    { connectionEpoch: scope.epoch, directory, cursor } satisfies Schema<'DirectoryTreeBody'>,
    'POST',
    signal,
  )
  checkDirectoryPage(scope, result, cursor)
  return {
    ...scope,
    cwd: result.cwd,
    breadcrumbs: result.breadcrumbs,
    items: result.items,
    selectionToken: result.selectionToken,
    nextCursor: result.nextCursor,
  }
}
