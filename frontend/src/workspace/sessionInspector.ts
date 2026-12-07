import { computed, nextTick, ref, watch, type Ref } from 'vue'
import type { WorkspaceReadPort } from '../adapters/ports'
import type { SessionRef } from '../domain/scope'
import { findMessages, messageKey } from '../messageSearch'
import type { useTranscriptReader } from './transcriptStore'

// Message inspection uses the workbench's single reader and scopedRead guard.
// Do not create a second session selection, history cache or transport.
export function useSessionInspector(
  adapter: WorkspaceReadPort,
  reader: ReturnType<typeof useTranscriptReader>,
  archived: Readonly<Ref<boolean>>,
) {
  const { selected, transcript, chat } = reader
  const detailRef = ref<SessionRef | null>(null)
  const historySearchRef = ref<SessionRef | null>(null)
  const messageSearchOpen = ref(false)
  const messageQuery = ref('')
  const messageMatch = ref('')
  const messageMatches = computed(() => findMessages(transcript.value?.turns ?? [], messageQuery.value))
  const messageIndex = computed(() =>
    messageMatches.value.findIndex((match) => match.key === messageMatch.value),
  )
  const canSearchHistory = computed(() => !archived.value || adapter.archivedHistorySearch)
  watch([selected, archived], () => {
    detailRef.value = historySearchRef.value = null
    closeMessageSearch()
  })
  function closeMessageSearch() {
    messageSearchOpen.value = false
    messageMatch.value = messageQuery.value = ''
  }
  watch(messageQuery, () => {
    messageMatch.value = ''
    if (messageMatches.value.length) void jumpToMessage(messageMatches.value.at(-1)!.key)
  })
  async function jumpToMessage(key: string) {
    const scope = selected.value
    reader.following.value = false
    messageMatch.value = key
    await nextTick()
    if (!scope || selected.value !== scope || messageMatch.value !== key) return
    const node = [...(chat.value?.querySelectorAll<HTMLElement>('[data-message-key]') ?? [])].find(
      (el) => el.dataset.messageKey === key,
    )
    node?.scrollIntoView({ block: 'center', inline: 'nearest' })
  }
  function stepMessage(direction: number) {
    const matches = messageMatches.value
    if (matches.length)
      void jumpToMessage(matches[(messageIndex.value + direction + matches.length) % matches.length].key)
  }
  function canLocateMessage(turnId: string, itemId: string) {
    return !!transcript.value?.turns.some(
      (turn) => turn.id === turnId && turn.items.some((item) => item.id === itemId),
    )
  }
  function locateHistoryMessage(turnId: string, itemId: string) {
    if (!canLocateMessage(turnId, itemId)) return
    historySearchRef.value = null
    void jumpToMessage(messageKey(turnId, itemId))
  }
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
    return (item: string, field: 'text' | 'output', offset: number, signal: AbortSignal) =>
      reader.scopedRead(ref, signal, (scoped) =>
        adapter.readItemContent(ref, turn, item, { archived: archivedView, field, offset }, scoped),
      )
  }
  function itemLoader(ref: SessionRef, turn: string, item: string) {
    const load = contentLoader(ref, turn)
    return (field: 'text' | 'output', offset: number, signal: AbortSignal) =>
      load(item, field, offset, signal)
  }
  return {
    detailRef,
    historySearchRef,
    messageSearchOpen,
    messageQuery,
    messageMatches,
    messageIndex,
    canSearchHistory,
    closeMessageSearch,
    stepMessage,
    canLocateMessage,
    locateHistoryMessage,
    searchHistoryPage,
    historyItem,
    loadDetails,
    detailActivity,
    activityLoader,
    contentLoader,
    itemLoader,
  }
}
