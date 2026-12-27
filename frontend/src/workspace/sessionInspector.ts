import type { ContentField } from '../domain/session'
import type { Ref } from 'vue'
import type { WorkspaceReadPort } from '../adapters/ports'
import type { SessionRef } from '../domain/scope'
import { useLoadedSearch } from '../features/conversation'
import type { useSessionDialogs } from './sessionDialogs'
import type { useTranscriptReader } from './transcriptStore'

// Message inspection uses the workbench's single reader and scopedRead guard.
// Do not create a second session selection, history cache or transport.
export function useSessionInspector(
  adapter: WorkspaceReadPort,
  reader: ReturnType<typeof useTranscriptReader>,
  archived: Readonly<Ref<boolean>>,
  { detailRef, historySearchRef, closeSessionDialog }: ReturnType<typeof useSessionDialogs>,
) {
  const search = useLoadedSearch(reader, archived, closeSessionDialog)
  function searchHistoryPage(text: string, cursor: string | null, signal: AbortSignal) {
    const scope = historySearchRef.value
    if (!scope) throw new Error('会话已切换。')
    return reader.scopedRead(scope, signal, (current) =>
      adapter.searchHistory(scope, { text, cursor, archived: archived.value }, current),
    )
  }
  function historyItem(turnId: string, itemId: string, offset: number, signal: AbortSignal) {
    const scope = historySearchRef.value
    if (!scope) throw new Error('会话已切换。')
    return itemLoader(scope, turnId, itemId)('text', offset, signal)
  }
  function loadDetails(signal: AbortSignal) {
    const scope = detailRef.value
    if (!scope) throw new Error('会话已切换。')
    return reader.scopedRead(scope, signal, (current) => adapter.readSessionDetails(scope, current))
  }
  function detailActivity(turnId: string, cursor: string | null, signal: AbortSignal) {
    const scope = detailRef.value
    if (!scope) throw new Error('会话已切换。')
    return activityLoader(scope, turnId)(cursor, signal)
  }
  function activityLoader(ref: SessionRef, turn: string) {
    const archivedView = archived.value
    return (cursor: string | null, signal: AbortSignal) =>
      reader.scopedRead(ref, signal, (scoped) =>
        adapter.readActivity(ref, turn, { archived: archivedView, ...(cursor ? { cursor } : {}) }, scoped),
      )
  }
  function contentLoader(ref: SessionRef, turn: string) {
    const archivedView = archived.value
    return (item: string, field: ContentField, offset: number, signal: AbortSignal) =>
      reader.scopedRead(ref, signal, (scoped) =>
        adapter.readItemContent(ref, turn, item, { archived: archivedView, field, offset }, scoped),
      )
  }
  function itemLoader(ref: SessionRef, turn: string, item: string) {
    const load = contentLoader(ref, turn)
    return (field: ContentField, offset: number, signal: AbortSignal) => load(item, field, offset, signal)
  }
  return {
    ...search,
    searchHistoryPage,
    historyItem,
    loadDetails,
    detailActivity,
    activityLoader,
    contentLoader,
    itemLoader,
  }
}
