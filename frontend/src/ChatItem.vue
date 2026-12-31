<script setup lang="ts">
import type { ContentField } from './domain/session'
import { computed, ref, onBeforeUnmount, watch } from 'vue'
import type { Item, ItemContentPage } from './types'
import type { OutgoingMessage } from './workspace/outgoingMessages'
import AttachmentPreview from './attachmentViewer'
import MessageContent from './MessageContent.vue'
import MessageTimestamp from './MessageTimestamp.vue'
import OutputReview from './OutputReview.vue'
import { copyText } from './clipboard'
import { observeVisibility } from './observeVisibility'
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
type CopyField = 'text' | 'output'
const copyFeedback = ref<{ field: CopyField; copied: boolean } | null>(null)
let copyTimer: number | undefined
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
const extra = ref<{ text: string; nextOffset: number | null }>(),
  contentError = ref(''),
  loading = ref(false)
const shownText = computed(() => extra.value?.text ?? props.item.text ?? '')
const imageBox = ref<HTMLElement>()
const previews = ref<string[]>([])
const failed = ref(false)
const local = computed(() => props.delivery?.images)
const userText = computed(() => {
  const text = shownText.value
  const lines = props.item.imageLines
  if (lines?.length)
    return text
      .split('\n')
      .filter((s, i) => s !== '[image]' || !lines.includes(i))
      .join('\n')
  return local.value?.length ? text.split('\n').slice(0, -local.value.length).join('\n') : text
})
let imageRead: AbortController | undefined
async function readImages() {
  if (!props.loadContent) return
  failed.value = false
  imageRead?.abort()
  const request = (imageRead = new AbortController())
  try {
    const result = await props.loadContent('images', 0, request.signal)
    if (request.signal.aborted) return
    previews.value = (result.images ?? []).filter(
      (img): img is string => !!img?.startsWith('data:image/jpeg;base64,'),
    )
    failed.value = previews.value.length !== props.item.imageLines?.length
    if (!failed.value) props.delivery?.releaseImages?.()
  } catch {
    if (!request.signal.aborted) failed.value = true
  }
}
if (props.item.type === 'userMessage')
  watch(
    [imageBox, () => props.item.clientId, () => props.item.imageLines?.join(',')],
    ([box], _, cleanup) => {
      failed.value = false
      previews.value = []
      if (!box || !props.item.imageLines?.length) return
      const observer = observeVisibility(box, (visible) => {
        if (visible) {
          observer.disconnect()
          void readImages()
        }
      })
      cleanup(() => {
        observer.disconnect()
        imageRead?.abort()
      })
    },
  )
const shownOutput = computed(() => props.item.output ?? '')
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
let contentRequest: AbortController | undefined
onBeforeUnmount(() => {
  if (extra.value && props.messageAnchor) emit('expandedText', props.messageAnchor)
  imageRead?.abort()
  contentRequest?.abort()
  clearTimeout(copyTimer)
})
async function moreText() {
  if (!props.loadContent || loading.value) return
  loading.value = true
  const ctl = (contentRequest = new AbortController())
  contentError.value = ''
  try {
    const prior = extra.value
    const offset = prior?.nextOffset ?? 0
    const r = await props.loadContent('text', offset, ctl.signal)
    if (ctl.signal.aborted) return
    extra.value = { text: (prior?.text ?? '') + r.text, nextOffset: r.nextOffset }
    if (props.messageAnchor) emit('expandedText', props.messageAnchor, extra.value.text)
  } catch (e) {
    if (!ctl.signal.aborted) contentError.value = (e as Error).message
  } finally {
    loading.value = false
  }
}
const canLoadText = computed(
  () =>
    props.item.status !== 'inProgress' &&
    !!props.loadContent &&
    props.item.truncatedText &&
    extra.value?.nextOffset !== null,
)
async function copy(field: CopyField) {
  const copied = await copyText(field === 'output' ? shownOutput.value : shownText.value)
  copyFeedback.value = { field, copied }
  clearTimeout(copyTimer)
  copyTimer = window.setTimeout(() => (copyFeedback.value = null), 1500)
}
function copyLabel(field: CopyField, label: string) {
  if (copyFeedback.value?.field !== field) return label
  return copyFeedback.value.copied ? '已' + label : '复制失败'
}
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
        <!-- Keep the thumbnail slot while its lazy component loads. A transient
             collapse can clamp scrollTop and stop following live messages. -->
        <div v-if="item.imageLines?.length || local?.length" ref="imageBox" style="min-height: 110px">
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
