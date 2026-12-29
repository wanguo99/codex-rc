import { computed, nextTick, onBeforeUnmount, reactive, ref, watch, watchEffect, type Ref } from 'vue'
import { sessionKey, type SessionRef } from '../../domain/scope'
import type { HistoryPage } from '../../domain/session'
import { messageKey, type MessageMatch } from '../../messageSearch'
import { createTranscriptBlocks, withDeliveries, recordCount, VIRTUALIZE_AFTER } from '../../transcript'

type TimelineProps = {
  reader: {
    transcript: Readonly<Ref<HistoryPage | null>>
    chat: Readonly<Ref<HTMLElement | null>>
    extraPins: Ref<ReadonlySet<string>>
    following: Ref<boolean>
    positionNode(node: HTMLElement, offset?: number): void
  }
  scope: SessionRef
  archived: boolean
  activeTurnId?: string | null
  outgoing: Parameters<typeof withDeliveries>[1]
  messageMatch: MessageMatch | null
  renderAllMessages: boolean
  updateExpandedText(key: string, text?: string): void
}

export function useTimelineView(props: TimelineProps) {
  const { transcript, chat } = props.reader
  const scopeKey = computed(() =>
    JSON.stringify([sessionKey(props.scope.target, props.scope.epoch, props.scope.threadId), props.archived]),
  )
  const transcriptBlocks = createTranscriptBlocks()
  const blocks = computed(() => {
    const turns = transcript.value?.turns ?? []
    const active = props.activeTurnId
    return transcriptBlocks(
      active && !turns.some((turn) => turn.id === active)
        ? [...turns, { id: active, status: 'inProgress', items: [] }]
        : turns,
    )
  })
  const latestBlock = computed(() => blocks.value.at(-1)?.key)
  const expanded = ref<string | null>(null)
  const expandedMessages = reactive(new Set<string>())
  function onExpandedText(key: string, text?: string) {
    if (text === undefined) expandedMessages.delete(key)
    else expandedMessages.add(key)
    props.updateExpandedText(key, text)
  }
  watchEffect(() => {
    const pins = new Set(expandedMessages)
    if (props.messageMatch) pins.add(props.messageMatch.key)
    if (expanded.value) {
      const block = blocks.value.find((row) => row.key === expanded.value)
      if (block?.items[0]) pins.add(messageKey(block.turn.id, block.items[0].id))
    }
    for (const delivery of props.outgoing) {
      if (delivery.state === 'confirmed') continue
      if (delivery.before) pins.add(delivery.before)
      if (delivery.provisionalEcho) pins.add(delivery.provisionalEcho)
    }
    props.reader.extraPins.value = pins
  })
  onBeforeUnmount(() => {
    props.reader.extraPins.value = new Set()
  })

  watch(
    scopeKey,
    () => {
      expanded.value = null
      expandedMessages.clear()
    },
    { flush: 'sync' },
  )
  async function toggleHistory(key: string, event: MouseEvent) {
    const button = event.currentTarget as HTMLButtonElement
    const opened = scopeKey.value
    const top = button.getBoundingClientRect().top
    const next = expanded.value === key ? null : key
    props.reader.following.value = false
    expanded.value = next
    await nextTick()
    if (scopeKey.value !== opened || !button.isConnected || expanded.value !== next || !chat.value) return
    props.reader.positionNode(button, top)
    button.focus({ preventScroll: true })
  }
  // Placement is view-only. Failed or uncertain sends must not enter the
  // authoritative history used by export, search, recall or live patch merging.
  const rows = computed(() => withDeliveries(blocks.value, props.outgoing, messageKey))
  const virtualize = computed(
    () => !props.renderAllMessages && recordCount(transcript.value?.turns ?? []) > VIRTUALIZE_AFTER,
  )
  const matchedBlock = computed(() => {
    const match = props.messageMatch
    return match
      ? rows.value.find(
          (block) => block.turn?.id === match.turnId && block.items.some((item) => item.id === match.itemId),
        )?.key
      : undefined
  })
  return { scopeKey, rows, virtualize, expanded, matchedBlock, latestBlock, toggleHistory, onExpandedText }
}
