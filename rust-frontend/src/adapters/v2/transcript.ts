import type { ContentField, HistoryPage } from '../../domain/session'
import { getWhenAvailable, request } from '../http/client'
import type { ApiSchema as Schema } from './schema'
import { normalizeHistoryPage, normalizeActivityPage, normalizeItemContent } from './sessions'
import type { TranscriptQuery } from '../../ports/transcript'
import type { SessionRef } from '../../domain/scope'
import { get, getWorkspace, threadPath, checkThread } from './requests'
import type { PendingIndexPort } from '../../ports/interactions'

export async function searchHistory(
  this: PendingIndexPort,
  ref: SessionRef,
  query: { text: string; cursor: string | null; archived: boolean; keywords?: boolean },
  signal: AbortSignal,
) {
  const result = await request<Schema<'HistorySearchPage'>>(
    '/api/v2' + threadPath(ref) + '/history-search',
    { query: query.text, cursor: query.cursor, archived: query.archived, keywords: query.keywords },
    'POST',
    signal,
  )
  await this.readPendingIndex(ref, signal)
  return result
}

export async function readTranscript(
  ref: SessionRef,
  query: TranscriptQuery,
  signal: AbortSignal,
): Promise<HistoryPage> {
  const path = threadPath(ref)
  const params = new URLSearchParams({
    archived: String(query.archived),
    ...(query.cursor ? { cursor: query.cursor } : {}),
  })
  const url = '/api/v2' + path + '/transcript?' + params
  const page = query.singleAttempt
    ? await request<Schema<'TargetTranscript'>>(url, undefined, 'GET', signal, false)
    : await getWhenAvailable<Schema<'TargetTranscript'>>(url, signal, query.onBusy)
  checkThread(ref, page)
  return normalizeHistoryPage(page, true)
}

export async function readActivity(
  this: PendingIndexPort,
  ref: SessionRef,
  turnId: string,
  query: { archived: boolean; cursor?: string },
  signal: AbortSignal,
) {
  const path = threadPath(ref)
  const params = new URLSearchParams({
    limit: '30',
    archived: String(query.archived),
    ...(query.cursor ? { cursor: query.cursor } : {}),
  })
  const page = await get<Schema<'ActivityPage'>>(
    path + '/turns/' + encodeURIComponent(turnId) + '/activity?' + params,
    signal,
  )
  await this.readPendingIndex(ref, signal)
  return normalizeActivityPage(page)
}

export async function readItemContent(
  this: PendingIndexPort,
  ref: SessionRef,
  turnId: string,
  itemId: string,
  query: { archived: boolean; field: ContentField; offset: number },
  signal: AbortSignal,
) {
  const path = threadPath(ref)
  const params = new URLSearchParams({
    turnId,
    archived: String(query.archived),
    ...(query.field === 'images' ? { images: 'true' } : { field: query.field }),
    offset: String(query.offset),
  })
  const read = query.field === 'images' ? getWorkspace : get
  const page = await read<Schema<'ItemContentResponse'>>(
    path + '/items/' + encodeURIComponent(itemId) + '?' + params,
    signal,
  )
  await this.readPendingIndex(ref, signal)
  return normalizeItemContent(page)
}
