<script setup lang="ts">
import type { ContentField } from '../domain/session'
import { computed, defineAsyncComponent, nextTick, ref, useId, watch } from 'vue'
import ChatItem from '../ChatItem.vue'
import TranscriptBlock from '../TranscriptBlock.vue'
import WorkingIndicator from '../WorkingIndicator.vue'
import TurnCompletion from '../TurnCompletion.vue'
import { messageKey, type MessageMatch } from '../messageSearch'
import { transcriptBlocks, recordCount, VIRTUALIZE_AFTER } from '../transcript'
import { sessionKey, type SessionRef } from '../domain/scope'
import type { ActivityPage, ItemContentPage } from '../domain/session'
import type { OutgoingMessage } from './outgoingMessages'
import type { LiveActivity } from '../liveTranscript'
import type { useTranscriptReader } from './transcriptStore'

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
  activeTurnStartedAt?: number | null
  activityLoader: ActivityLoader
  contentLoader: ContentLoader
  itemLoader: ItemLoader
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
const { transcript, chat, content, error: transcriptError, busy: transcriptBusy } = props.reader
function bindContent(node: unknown) {
  content.value = node instanceof HTMLElement ? node : null
}
const scopeKey = computed(() =>
  JSON.stringify([sessionKey(props.scope.target, props.scope.epoch, props.scope.threadId), props.archived]),
)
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
const panelPrefix = useId()
watch(
  scopeKey,
  () => {
    expanded.value = null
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
  chat.value.scrollTop += button.getBoundingClientRect().top - top
  button.focus({ preventScroll: true })
}
// Placement is view-only. Failed or uncertain sends must not enter the
// authoritative history used by export, search, recall or live patch merging.
const placement = computed(() => {
  const before = new Map<string, OutgoingMessage[]>()
  const echoes = new Map<string, OutgoingMessage>()
  const tail: OutgoingMessage[] = []
  for (const item of props.outgoing) {
    if (item.provisionalEcho) echoes.set(item.provisionalEcho, item)
    else if (item.before) before.set(item.before, [...(before.get(item.before) ?? []), item])
    else tail.push(item)
  }
  return { before, echoes, tail }
})
const virtualize = computed(
  () => !props.renderAllMessages && recordCount(transcript.value?.turns ?? []) > VIRTUALIZE_AFTER,
)
const matchedBlock = computed(() => {
  const match = props.messageMatch
  return match
    ? blocks.value.find(
        (block) => block.turn.id === match.turnId && block.items.some((item) => item.id === match.itemId),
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
        <p v-if="transcriptError" class="error" role="alert">{{ transcriptError }}</p>
        <button
          v-if="transcript?.nextCursor"
          class="outline"
          :disabled="transcriptBusy"
          @click="reader.older"
        >
          加载更早消息
        </button>
        <p v-if="transcriptBusy && !transcript" class="muted" role="status">正在读取消息…</p>
        <template v-if="scope">
          <TranscriptBlock
            v-for="block in blocks"
            :key="scopeKey + block.key"
            :root="chat"
            :enabled="virtualize"
            :pinned="
              block.key === expanded ||
              block.key === matchedBlock ||
              (showExecution && block.key === latestBlock)
            "
            :signature="block.signature"
          >
            <template v-for="item in block.items" :key="item.id">
              <ChatItem
                v-for="prior in placement.before.get(messageKey(block.turn.id, item.id))"
                :key="prior.id"
                :item="prior"
                @delivery-action="deliveryAction"
                :delivery="prior"
              />
              <ChatItem
                :item="item"
                @delivery-action="deliveryAction"
                :delivery="placement.echoes.get(messageKey(block.turn.id, item.id))"
                :message-anchor="messageKey(block.turn.id, item.id)"
                :match="block.key === matchedBlock && item.id === messageMatch?.itemId"
                :actual-model="block.turn.actualModel"
                :load-content="itemLoader(scope, block.turn.id, item.id)"
              />
            </template>
            <div v-if="block.last && block.turn.status === 'failed'" class="turn-failure" role="status">
              {{ block.turn.failureMessage || '本轮执行失败。' }}
            </div>
            <template v-if="block.key === latestBlock && !archived">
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
        <ChatItem
          v-for="item in placement.tail"
          :key="item.id"
          :item="item"
          @delivery-action="deliveryAction"
          :delivery="item"
        />
      </div>
    </div>
    <div
      v-if="reader.showStart.value || reader.showLatest.value"
      class="transcript-jumps"
      :class="{ idle: reader.jumpsIdle.value }"
    >
      <button v-if="reader.showStart.value" type="button" aria-label="跳到回复开头" @click="reader.jumpStart">
        <span aria-hidden="true">↑</span> 回复开头
      </button>
      <button
        v-if="reader.showLatest.value"
        class="jump-latest"
        type="button"
        aria-label="跳到最新消息"
        @click="reader.jumpLatest"
      >
        <span aria-hidden="true">↓</span> 最新
      </button>
    </div>
  </div>
  <WorkingIndicator
    v-if="!archived && activeTurnId"
    class="transcript-status"
    :started-at="activeTurnStartedAt"
    :retry-progress="transcript?.turns.find((turn) => turn.id === activeTurnId)?.retryProgress"
  />
</template>

<style>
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

.transcript-jumps {
  position: absolute;
  top: clamp(0px, 100% - 96px, 48px);
  right: 14px;
  bottom: 10px;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  z-index: 3;
  pointer-events: none;
}
.transcript-jumps.idle:not(:focus-within) {
  opacity: 0;
  visibility: hidden;
}
@media (prefers-reduced-motion: no-preference) {
  .transcript-jumps.idle:not(:focus-within) {
    transition:
      opacity 160ms ease-out,
      visibility 0s 160ms;
  }
}
.transcript-jumps button {
  display: flex;
  align-items: center;
  gap: 5px;
  pointer-events: auto;
  border: 1px solid var(--dialog-border);
  background: color-mix(in srgb, var(--floating-bg) 65%, transparent);
  opacity: 0.68;
  color: var(--text);
  border-radius: 22px;
  padding: 0 11px;
  min-height: 40px;
  font-size: 13px;
  font-weight: 500;
}
.transcript-jumps .jump-latest {
  margin-top: auto;
}
.transcript-jumps button:is(:active, :focus-visible) {
  opacity: 1;
  background: var(--floating-bg);
}
@media (hover: hover) {
  .transcript-jumps button:hover {
    opacity: 1;
    background: var(--floating-bg);
  }
}
.transcript-jumps span {
  font-size: 18px;
  color: var(--chat-link);
}
</style>
