<script setup lang="ts">
import type { ContentField } from '../domain/session'
import {
  computed,
  defineAsyncComponent,
  nextTick,
  onBeforeUnmount,
  reactive,
  ref,
  useId,
  watch,
  watchEffect,
} from 'vue'
import ChatItem from '../ChatItem.vue'
import TranscriptBlock from '../TranscriptBlock.vue'
import TurnCompletion from '../TurnCompletion.vue'
import { messageKey, type MessageMatch } from '../messageSearch'
import { createTranscriptBlocks, withDeliveries, recordCount, VIRTUALIZE_AFTER } from '../transcript'
import { sessionKey, type SessionRef } from '../domain/scope'
import type { ActivityPage, ItemContentPage } from '../domain/session'
import type { OutgoingMessage } from './outgoingMessages'
import type { LiveActivity } from '../liveTranscript'
import type { useTranscriptReader } from './transcriptStore'

const ReplyNavigation = defineAsyncComponent(() => import('./ReplyNavigation.vue'))
const TurnActivity = defineAsyncComponent(() => import('../TurnActivity.vue'))
type ActivityLoader = (
  scope: SessionRef,
  turn: string,
) => (cursor: string | null, signal: AbortSignal) => Promise<ActivityPage>
type ContentLoader = (
  scope: SessionRef,
  turn: string,
) => (item: string, field: ContentField, offset: number, signal: AbortSignal) => Promise<ItemContentPage>
type ItemLoader = (
  scope: SessionRef,
  turn: string,
  item: string,
) => (field: ContentField, offset: number, signal: AbortSignal) => Promise<ItemContentPage>

const props = defineProps<{
  reader: ReturnType<typeof useTranscriptReader>
  scope: SessionRef
  archived: boolean
  connected: boolean
  showExecution: boolean
  liveActivity: LiveActivity | null
  renderAllMessages: boolean
  messageMatch: MessageMatch | null
  outgoing: OutgoingMessage[]
  activeTurnId?: string | null
  activityLoader: ActivityLoader
  contentLoader: ContentLoader
  itemLoader: ItemLoader
  updateExpandedText: (key: string, text?: string) => void
}>()
const emit = defineEmits<{
  read: []
  toggleExecution: []
  deliveryAction: [id: string, origin: HTMLElement]
}>()
function deliveryAction(id: string, origin: HTMLElement) {
  emit('deliveryAction', id, origin)
}

// The reader is owned by the workbench for the entire component lifetime.
// Bind its DOM refs here without creating a second scroll or history store.
const { transcript, gaps, chat, content, error: transcriptError, busy: transcriptBusy } = props.reader
function bindContent(node: unknown) {
  content.value = node instanceof HTMLElement ? node : null
}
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
const panelPrefix = useId()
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
  const top = button.getBoundingClientRect().top
  const next = expanded.value === key ? null : key
  props.reader.following.value = false
  expanded.value = next
  await nextTick()
  if (!button.isConnected || expanded.value !== next || !chat.value) return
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
function tapText(event: MouseEvent) {
  if (
    !event.defaultPrevented &&
    event.target instanceof Element &&
    !event.target.closest(
      'button,a,input,textarea,select,label,summary,[contenteditable],[role=button],[role=switch],[role=link],[tabindex]:not(.transcript)',
    ) &&
    window.getSelection()?.isCollapsed
  )
    emit('read')
}
</script>

<template>
  <div class="transcript-wrap">
    <div
      ref="chat"
      class="transcript"
      :class="{ 'follow-latest': reader.following.value }"
      role="region"
      aria-label="会话消息"
      tabindex="0"
      @click="tapText"
      @wheel.passive="reader.intent"
      @pointerdown.self="reader.intent"
      @touchmove.passive="reader.intent"
      @keydown.self="reader.intent"
      @scroll.passive="reader.scroll"
    >
      <div :ref="bindContent" class="transcript-content">
        <div
          v-if="transcriptError"
          :class="reader.retryHistory.value ? 'muted small history-error' : 'error'"
          role="alert"
        >
          {{ transcriptError }}
          <button
            v-if="reader.retryHistory.value"
            type="button"
            class="outline"
            :disabled="transcriptBusy"
            @click="reader.retryHistory.value()"
          >
            重试读取
          </button>
          <details v-if="reader.historyDetail.value" :key="reader.historyDetail.value">
            <summary>读取详情</summary>
            {{ reader.historyDetail.value }}
          </details>
        </div>
        <button
          v-if="transcript?.nextCursor"
          class="outline"
          :disabled="transcriptBusy"
          @click="reader.older"
        >
          {{ reader.trimmedTop.value ? '重新加载已收起的更早消息' : '加载更早消息' }}
        </button>
        <small v-if="reader.historyLimited.value" class="muted" role="status"
          >历史较长，已暂停自动加载。</small
        >
        <p v-if="transcriptBusy && !transcript" class="muted" role="status">正在读取消息…</p>
        <template v-if="scope">
          <TranscriptBlock
            v-for="block in rows"
            :key="scopeKey + (block.renderKey ?? block.key)"
            :root="chat"
            :enabled="virtualize"
            :pinned="
              block.key === expanded ||
              block.key === matchedBlock ||
              (showExecution && block.key === latestBlock)
            "
            :signature="block.signature"
          >
            <template v-for="item in block.items" :key="block.delivery?.id ?? item.id">
              <button
                v-if="block.turn && gaps.has(messageKey(block.turn.id, item.id))"
                class="outline"
                :disabled="transcriptBusy"
                @click="reader.fillGap(gaps.get(messageKey(block.turn!.id, item.id))!)"
              >
                {{
                  reader.trimmedGaps.value.has(gaps.get(messageKey(block.turn.id, item.id))!)
                    ? '重新加载已收起的记录'
                    : '部分消息尚未同步 · 继续加载中间记录'
                }}
              </button>
              <ChatItem
                :item="item"
                @delivery-action="deliveryAction"
                :delivery="block.delivery"
                :message-anchor="block.turn && messageKey(block.turn.id, item.id)"
                @expanded-text="onExpandedText"
                :match="block.key === matchedBlock && item.id === messageMatch?.itemId"
                :actual-model="block.turn?.actualModel"
                :load-content="block.turn && itemLoader(scope, block.turn.id, item.id)"
              />
            </template>
            <div v-if="block.last && block.turn.status === 'failed'" class="turn-failure" role="status">
              {{ block.turn.failureMessage || '本轮执行失败。' }}
            </div>
            <template v-if="block.last && block.key === latestBlock && !archived">
              <TurnActivity
                v-if="showExecution"
                :connected="connected"
                inline-output
                :live-items="liveActivity?.turnId === block.turn.id ? liveActivity.items : undefined"
                :load-page="activityLoader(scope, block.turn.id)"
                :load-content="contentLoader(scope, block.turn.id)"
              />
              <button
                class="outline execution-switch"
                role="switch"
                :aria-checked="showExecution"
                @click="emit('toggleExecution')"
              >
                <span class="execution-switch-track" aria-hidden="true"></span>
                实时执行记录
              </button>
            </template>
            <template v-else-if="block.last && block.turn.hasActivity !== false">
              <button
                type="button"
                class="outline execution-switch"
                :aria-expanded="expanded === block.key"
                :aria-controls="panelPrefix + encodeURIComponent(block.key)"
                @click="toggleHistory(block.key, $event)"
              >
                执行记录 <span aria-hidden="true">{{ expanded === block.key ? '▴' : '▾' }}</span>
              </button>
              <div :id="panelPrefix + encodeURIComponent(block.key)" :hidden="expanded !== block.key">
                <TurnActivity
                  v-if="expanded === block.key"
                  historical
                  :connected="connected"
                  :load-page="activityLoader(scope, block.turn.id)"
                  :load-content="contentLoader(scope, block.turn.id)"
                />
              </div>
            </template>
            <TurnCompletion v-if="block.last" :turn="block.turn" />
          </TranscriptBlock>
        </template>
      </div>
    </div>
    <ReplyNavigation v-if="reader.progress.value !== undefined || reader.showLatest.value" :reader="reader" />
  </div>
</template>

<style>
.history-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  overflow-wrap: anywhere;
}
.history-error summary {
  cursor: pointer;
  padding: 8px 0;
}
.turn-failure {
  white-space: pre-wrap;
  width: fit-content;
  max-width: min(92%, 48rem);
  margin-block: 8px;
  padding: 9px 13px;
  border: 1px solid var(--danger-border);
  border-radius: 4px 14px 14px;
  background: var(--danger-bg);
  color: var(--danger);
  font-size: 14px;
  line-height: 1.5;
  overflow-wrap: anywhere;
}
</style>
