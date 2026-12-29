import { request } from '../http/client'
import type { ApiSchema as Schema } from './schema'
import { normalizeThread } from './sessions'
import { mergeActiveCatalog, type CatalogQuery, type CatalogPage } from '../../domain/environment'
import { sessionConnectionChanged, type EnvironmentScope, type SessionRef } from '../../domain/scope'
import type { SessionTimes } from '../../domain/session'
import { get, getWorkspace, targetPath, threadPath, checkThread, matchesEnvironment } from './requests'

const CATALOG_PAGE_SIZE = 30

export async function scanCatalog(scope: EnvironmentScope) {
  const result = await request<Schema<'TargetScan'>>('/api/v2' + targetPath(scope.target) + '/scan', {})
  if (!matchesEnvironment(scope, result)) throw new Error('扫描期间连接已变化。')
}

async function targetPage(target: string, query: CatalogQuery, cursor: string | null, signal: AbortSignal) {
  const params = new URLSearchParams({
    search: query.search,
    archived: String(query.archived),
    limit: String(CATALOG_PAGE_SIZE),
  })
  if (cursor !== null) params.set('cursor', cursor)
  const page = await getWorkspace<Schema<'TargetPage'>>(targetPath(target) + '/threads?' + params, signal)
  if (page.targetId !== target || !page.epoch) throw sessionConnectionChanged()
  return {
    target,
    epoch: page.epoch,
    rows: page.threads.map(normalizeThread),
    nextCursor: page.nextCursor ?? null,
    loadedIds: page.loadedIds,
    loadedComplete: page.loadedComplete,
  }
}

export async function readActiveCatalog(target: string, signal: AbortSignal): Promise<CatalogPage> {
  const page = await getWorkspace<Schema<'TargetPage'>>(targetPath(target) + '/active-threads', signal)
  if (page.targetId !== target || !page.epoch || page.nextCursor !== null)
    throw new Error('活跃会话范围已变化。')
  const remaining = new Set(page.loadedIds)
  if (
    remaining.size !== page.loadedIds.length ||
    remaining.size !== page.threads.length ||
    page.threads.some((row) => !remaining.delete(row.id))
  )
    throw new Error('活跃会话目录不完整。')
  return {
    target,
    epoch: page.epoch,
    rows: page.threads.map(normalizeThread),
    loadedIds: page.loadedIds,
    loadedComplete: page.loadedComplete,
    nextCursor: null,
  }
}

async function searchPage(target: string, query: CatalogQuery, cursor: string | null, signal: AbortSignal) {
  // Native title hits and the general catalog have independently signed cursors.
  // Never reuse one with the other query, or restart an exhausted stream.
  const [titleCursor, listCursor]: [string | null, string | null] = cursor ? JSON.parse(cursor) : [null, null]
  const terms = query.search.split(/\s+/).sort((a, b) => b.length - a.length)
  const [indexed, catalog] = await Promise.all([
    !cursor || titleCursor ? targetPage(target, { ...query, search: terms[0] }, titleCursor, signal) : null,
    !cursor || listCursor ? targetPage(target, { ...query, search: '' }, listCursor, signal) : null,
  ])
  const page = indexed && catalog ? mergeActiveCatalog(indexed, catalog) : (indexed ?? catalog)
  if (!page) throw new Error('会话搜索分页已失效')
  const next = [indexed?.nextCursor ?? null, catalog?.nextCursor ?? null]
  return {
    ...page,
    nextCursor: next.some(Boolean) ? JSON.stringify(next) : null,
    indexedHits: terms.length === 1 ? indexed?.rows.map((row) => row.id) : undefined,
  }
}

export function readTargetCatalog(
  target: string,
  query: CatalogQuery,
  signal: AbortSignal,
): Promise<CatalogPage> {
  return query.search ? searchPage(target, query, null, signal) : targetPage(target, query, null, signal)
}

export async function readCatalogPage(
  scope: EnvironmentScope,
  query: CatalogQuery,
  cursor: string | null,
  signal: AbortSignal,
): Promise<CatalogPage> {
  const page =
    cursor && query.search
      ? await searchPage(scope.target, query, cursor, signal)
      : await targetPage(scope.target, query, cursor, signal)
  if (page.epoch !== scope.epoch) throw sessionConnectionChanged()
  return page
}

export async function readMessageTime(
  ref: SessionRef,
  archived: boolean,
  signal: AbortSignal,
): Promise<SessionTimes> {
  const path = threadPath(ref)
  const result = await get<Schema<'TargetMessageTime'>>(
    path + '/message-time?' + new URLSearchParams({ archived: String(archived) }),
    signal,
  )
  checkThread(ref, result)
  return { lastMessageAt: result.lastMessageAt ?? null, lastInputAt: result.lastInputAt ?? null }
}
