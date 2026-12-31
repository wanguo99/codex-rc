<script setup lang="ts">
import type { ContentField, Item, ItemContentPage } from './domain/session'
import { computed, useTemplateRef } from 'vue'
import type { OutgoingMessage } from './features/operations'
import AttachmentPreview from './shared/ui/attachmentViewer'
import MessageContent from './MessageContent.vue'
import MessageTimestamp from './MessageTimestamp.vue'
import OutputReview from './OutputReview.vue'
import { useMessageBody } from './features/conversation'
const props = defineProps<{
  item: Item
  delivery?: OutgoingMessage
  time?: string
  archived?: boolean
  threadId?: string
  turnId?: string
  actualModel?: string | null
  match?: boolean
  messageAnchor?: string
  inlineActivity?: boolean
  outputError?: string
  loadContent?: (field: ContentField, offset: number, signal: AbortSignal) => Promise<ItemContentPage>
}>()
const emit = defineEmits<{
  deliveryAction: [id: string, origin: HTMLElement]
  expandedText: [key: string, text?: string]
}>()
const labels: Record<string, string> = {
  commandExecution: '命令执行',
  fileChange: '文件修改',
  plan: '计划',
  mcpToolCall: '工具调用',
}
const actionLabels = { read: '读取', search: '搜索', listFiles: '列出文件' }
const statuses: Record<string, string> = {
  inProgress: '执行中',
  completed: '已完成',
  failed: '失败',
  declined: '已拒绝',
  interrupted: '已中断',
  pending: '等待中',
}
const status = computed(() => statuses[props.item.status ?? ''] ?? props.item.status ?? '')
const deliveryLabel = computed(() => {
  const delivery = props.delivery
  if (!delivery || delivery.state === 'confirmed') return ''
  if (delivery.state === 'queued') return '已排队，等待发送'
  if (delivery.state === 'rejected') return '发送失败'
  if (delivery.state === 'unknown') return delivery.reviewed ? '已核对，发送结果仍未知' : '发送结果待核对'
  return delivery.state === 'awaiting_confirmation' ? '已提交，等待确认' : '发送中'
})
const {
  shownText,
  shownOutput,
  canLoadText,
  contentError,
  loading,
  moreText,
  copy,
  copyLabel,
  local,
  userText,
  previews,
  failed,
  readImages,
} = useMessageBody(props, useTemplateRef<HTMLElement>('imageBox'), (...args) => emit('expandedText', ...args))
const diffLines = computed(() => shownOutput.value.split('\n'))
const diffStats = computed(() => {
  if (
    !props.inlineActivity ||
    props.item.type !== 'fileChange' ||
    !shownOutput.value ||
    props.item.truncatedOutput
  )
    return null
  let added = 0
  let removed = 0
  for (const line of diffLines.value) {
    if (line.startsWith('+') && !line.startsWith('+++ ')) added++
    if (line.startsWith('-') && !line.startsWith('--- ')) removed++
  }
  return added || removed ? { added, removed } : null
})
</script>
<template>
  <div
    v-if="item.type === 'userMessage'"
    class="message user"
    :data-message-key="messageAnchor"
    :class="{ 'message-match': match }"
  >
    <div class="message-meta">
      你 <MessageTimestamp :started-at-ms="item.startedAtMs" :completed-at-ms="item.completedAtMs" /><button
        class="copy-message"
        title="复制消息"
        @click="copy('text')"
      >
        {{ copyLabel('text', '复制') }}
      </button>
    </div>
    <div class="user-line">
      <span
        v-if="deliveryLabel"
        class="message-delivery"
        :data-state="delivery?.state"
        role="status"
        :title="deliveryLabel"
        :aria-label="deliveryLabel"
      >
        <svg
          v-if="delivery?.state === 'queued'"
          aria-hidden="true"
          width="17"
          height="17"
          viewBox="0 0 20 20"
          stroke="var(--chat-muted)"
          stroke-width="1.8"
          fill="none"
        >
          <circle cx="10" cy="10" r="8" />
          <path d="M10 5v5l3 2" stroke-linecap="round" />
        </svg>
        <button
          v-else-if="delivery?.message && (delivery.state === 'rejected' || delivery.state === 'unknown')"
          type="button"
          :aria-label="deliveryLabel"
          @click="emit('deliveryAction', delivery.id, $event.currentTarget as HTMLElement)"
        >
          {{ delivery.state === 'rejected' ? '!' : '?' }}
        </button>
        <span v-else aria-hidden="true">{{
          delivery?.state === 'rejected' ? '!' : delivery?.state === 'unknown' ? '?' : ''
        }}</span>
      </span>
      <div class="bubble">
        <template v-if="userText">{{ userText }}</template>
        <!-- Keep the loading slot while the thumbnail component is downloaded. -->
        <div
          v-if="item.imageLines?.length || local?.length"
          ref="imageBox"
          style="min-width: 140px; min-height: 110px"
        >
          <AttachmentPreview
            v-if="local?.length || previews.length"
            :images="local?.length ? local : previews"
            :files="[]"
            disabled
            history
          /><button v-if="failed && !local?.length" type="button" class="outline" @click="readImages">
            图片暂不可用 · 重试</button
          ><span
            v-else-if="!previews.length && !local?.length"
            style="display: grid; place-items: center; width: 140px; height: 110px"
            >加载图片…</span
          >
        </div>
      </div>
    </div>
  </div>
  <div
    v-else-if="item.type === 'agentMessage' && item.text"
    class="message agent"
    :data-message-key="messageAnchor"
    :class="{ 'message-match': match }"
  >
    <div class="message-meta">
      <span class="mini-mark">&gt;_</span> Codex
      <MessageTimestamp :started-at-ms="item.startedAtMs" :completed-at-ms="item.completedAtMs" />
      <span v-if="actualModel" class="message-model" :title="'该轮重路由模型：' + actualModel">{{
        actualModel
      }}</span>
      <button class="copy-message" title="复制消息" @click="copy('text')">
        {{ copyLabel('text', '复制') }}
      </button>
    </div>
    <div class="bubble">
      <MessageContent :text="shownText" :streaming="item.status === 'inProgress'" />
    </div>
  </div>
  <component
    :is="inlineActivity ? 'div' : 'details'"
    v-else-if="item.type !== 'agentMessage'"
    class="tool-item"
    :class="{ 'tool-item-inline': inlineActivity }"
  >
    <component :is="inlineActivity ? 'div' : 'summary'" class="tool-heading">
      <span class="tool-type">{{
        inlineActivity && item.activityActions?.length ? '探索' : (labels[item.type] ?? item.type)
      }}</span>
      <span v-if="!inlineActivity" class="tool-preview">{{ item.text }}</span>
      <span
        class="tool-state"
        :class="{ 'tool-failed': item.status === 'failed' || item.status === 'declined' }"
        >{{ status }}</span
      >
      <template v-if="diffStats">
        <span class="tool-change-add" :title="'新增 ' + diffStats.added + ' 行'">+{{ diffStats.added }}</span>
        <span class="tool-change-remove" :title="'删除 ' + diffStats.removed + ' 行'"
          >−{{ diffStats.removed }}</span
        >
      </template>
    </component>
    <ul v-if="inlineActivity && item.activityActions?.length" class="tool-actions">
      <li v-for="(action, index) in item.activityActions" :key="index">
        {{ actionLabels[action.type] }} <code v-if="action.text">{{ action.text }}</code>
      </li>
    </ul>
    <div class="tool-content">
      <div class="tool-details-heading">
        <span v-if="item.exitCode !== null && item.exitCode !== undefined">退出码 {{ item.exitCode }}</span>
        <span v-if="item.durationMs != null">{{ (item.durationMs / 1000).toFixed(1) }} 秒</span>
        <template v-if="item.type === 'commandExecution'">
          <button v-if="shownText" type="button" class="copy-tool" @click="copy('text')">
            {{ copyLabel('text', '复制命令') }}
          </button>
          <button v-if="shownOutput" type="button" class="copy-tool" @click="copy('output')">
            {{ copyLabel('output', '复制输出') }}
          </button>
        </template>
        <button
          v-else-if="shownOutput || shownText"
          type="button"
          class="copy-tool"
          @click="copy(shownOutput ? 'output' : 'text')"
        >
          {{
            copyLabel(
              shownOutput ? 'output' : 'text',
              item.type === 'fileChange' && shownOutput ? '复制差异' : '复制内容',
            )
          }}
        </button>
      </div>
      <pre v-if="item.text && (!inlineActivity || item.type !== 'plan')">{{ shownText }}</pre>
      <MessageContent
        v-if="item.type === 'plan' && item.text"
        :text="shownText"
        :streaming="item.status === 'inProgress'"
      />
      <OutputReview v-if="item.output">
        <pre
          v-if="item.type === 'fileChange'"
          class="diff-view"
        ><template v-for="(line,i) in diffLines" :key="i"><span :class="{'diff-add':line.startsWith('+')&&!line.startsWith('+++'),'diff-delete':line.startsWith('-')&&!line.startsWith('---')}">{{line}}<br></span></template></pre>
        <pre v-else>{{ shownOutput }}</pre>
      </OutputReview>
    </div>
  </component>
  <div v-if="canLoadText || item.truncatedOutput || outputError" class="content-truncated">
    <small v-if="canLoadText || (item.truncatedOutput && !outputError)" class="muted">
      内容较长，当前为节选。
    </small>
    <button v-if="canLoadText" class="outline" :disabled="loading" @click="moreText">加载完整文本</button>
    <p v-if="contentError" class="error">{{ contentError }}</p>
    <p v-if="outputError" class="error">完整输出读取失败。{{ outputError }}</p>
  </div>
</template>
