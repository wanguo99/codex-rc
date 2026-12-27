import { computed, nextTick, reactive, ref, shallowRef, watch, type Ref } from 'vue'
import type { SessionRef } from '../../domain/scope'
import type { HistoryPage } from '../../domain/session'
import { findMessages, messageKey, type MessageMatch } from '../../messageSearch'

type ReadingView = {
  selected: Readonly<Ref<SessionRef | null>>
  transcript: Readonly<Ref<HistoryPage | null>>
  chat: Readonly<Ref<HTMLElement | null>>
  following: Ref<boolean>
  positionNode(node: HTMLElement): void
}

/** Local matching only. The separate history dialog supplies the explicit
 * lookup that may move the reader to an already loaded item. */
export function useLoadedSearch(
  reader: ReadingView,
  archived: Readonly<Ref<boolean>>,
  closeSessionDialog: () => void,
) {
  const { selected, transcript, chat } = reader
  const messageSearchOpen = ref(false)
  const query = ref('')
  const messageMatch = shallowRef<MessageMatch | null>(null)
  // Only chat expansions participate. The history dialog reads its own independent preview.
  const expanded = reactive(new Map<string, string>())
  function updateExpandedText(key: string, text?: string) {
    if (text === undefined) expanded.delete(key)
    else expanded.set(key, text)
  }
  const findLoaded = (text: string) => findMessages(transcript.value?.turns ?? [], text, expanded)
  const messageMatches = computed(() => findLoaded(query.value))
  const messageQuery = computed({
    get: () => query.value,
    set(text: string) {
      query.value = text
      messageMatch.value = null
      const latest = messageMatches.value.at(-1)
      if (latest) void jumpToMessage(latest)
    },
  })
  const messageIndex = computed(() =>
    messageMatches.value.findIndex((match) => match.key === messageMatch.value?.key),
  )
  watch([selected, archived], () => {
    expanded.clear()
    closeMessageSearch()
  })
  function closeMessageSearch() {
    messageSearchOpen.value = false
    messageMatch.value = null
    query.value = ''
  }
  async function jumpToMessage(match: MessageMatch) {
    const scope = selected.value
    if (!scope) return
    reader.following.value = false
    messageMatch.value = match
    await nextTick()
    const viewport = chat.value
    if (!viewport || selected.value !== scope || messageMatch.value !== match) return
    const node = [...viewport.querySelectorAll<HTMLElement>('[data-message-key]')].find(
      (el) => el.dataset.messageKey === match.key,
    )
    if (!node) return
    reader.positionNode(node)
  }
  function stepMessage(direction: number) {
    const matches = messageMatches.value
    if (!matches.length) return
    const current = messageIndex.value < 0 && direction < 0 ? 0 : messageIndex.value
    void jumpToMessage(matches[(current + direction + matches.length) % matches.length])
  }
  function locateHistoryMessage(turnId: string, itemId: string, searched: string) {
    const key = messageKey(turnId, itemId)
    const match = findLoaded(searched).find((item) => item.key === key)
    if (!match) return
    closeSessionDialog()
    // Keep the explicitly chosen result even when a later message also matches.
    query.value = searched
    void jumpToMessage(match)
  }
  return {
    messageSearchOpen,
    messageQuery,
    messageMatch,
    messageMatches,
    messageIndex,
    closeMessageSearch,
    stepMessage,
    findLoaded,
    updateExpandedText,
    locateHistoryMessage,
  }
}
