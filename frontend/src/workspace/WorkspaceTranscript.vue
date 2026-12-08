<script setup lang="ts">
import { computed } from 'vue'
import ChatItem from '../ChatItem.vue'
import TurnActivity from '../TurnActivity.vue'
import TranscriptBlock from '../TranscriptBlock.vue'
import WorkingIndicator from '../WorkingIndicator.vue'
import TurnCompletion from '../TurnCompletion.vue'
import { messageKey, type MessageMatch } from '../messageSearch'
import { transcriptBlocks, recordCount, VIRTUALIZE_AFTER } from '../transcript'
import { sessionKey, type SessionRef } from '../domain/scope'
import type { ActivityPage, ItemContentPage } from '../domain/session'
import type { LiveActivity } from '../liveTranscript'
import type { useTranscriptReader } from './transcriptStore'

type ContentField = 'text' | 'output'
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
  outgoing: { id: string; text: string; startedAtMs: number }[]
  activeTurnId?: string | null
  activeTurnStartedAt?: number | null
  activityLoader: ActivityLoader
  contentLoader: ContentLoader
  itemLoader: ItemLoader
}>()
const emit = defineEmits<{ toggleExecution: [] }>()

// The reader is owned by the workbench for the entire component lifetime.
// Bind its DOM refs here without creating a second scroll or history store.
const { transcript, chat, content, error: transcriptError, busy: transcriptBusy } = props.reader
function bindContent(node: unknown) {
  content.value = node instanceof HTMLElement ? node : null
}
const scopeKey = computed(() => sessionKey(props.scope.target, props.scope.epoch, props.scope.threadId))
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
            :pinned="block.key === matchedBlock || (showExecution && block.key === latestBlock)"
            :signature="block.signature"
          >
            <ChatItem
              v-for="item in block.items"
              :key="item.id"
              :item="item"
              :message-anchor="messageKey(block.turn.id, item.id)"
              :match="block.key === matchedBlock && item.id === messageMatch?.itemId"
              :actual-model="block.turn.actualModel"
              :load-content="itemLoader(scope, block.turn.id, item.id)"
            />
            <template v-if="block.key === latestBlock && !archived">
              <TurnActivity
                v-if="showExecution"
                :connected="connected"
                :running="block.turn.status === 'inProgress'"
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
            <TurnCompletion v-if="block.last" :turn="block.turn" />
          </TranscriptBlock>
        </template>
        <ChatItem
          v-for="item in outgoing"
          :key="item.id"
          :item="{ id: item.id, type: 'userMessage', text: item.text, startedAtMs: item.startedAtMs }"
        />
      </div>
    </div>
  </div>
  <WorkingIndicator
    v-if="!archived && activeTurnId"
    class="transcript-status"
    :started-at="activeTurnStartedAt"
  />
</template>
