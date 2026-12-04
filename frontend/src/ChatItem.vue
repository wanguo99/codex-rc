<script setup lang="ts">
import { computed, ref, onBeforeUnmount } from 'vue'
import type { Item, ItemContentPage } from './types'
import MessageContent from './MessageContent.vue'
import MessageTimestamp from './MessageTimestamp.vue'
import { copyText } from './markdown'
import { request } from './api'
const props = defineProps<{
  item: Item
  time?: string
  archived?: boolean
  threadApiBase?: string
  threadId?: string
  turnId?: string
  actualModel?: string | null
  match?: boolean
  messageAnchor?: string
  loadContent?: (field: 'text' | 'output', offset: number, signal: AbortSignal) => Promise<ItemContentPage>
}>()
const copied = ref(false)
const labels: Record<string, string> = {
  commandExecution: '命令执行',
  fileChange: '文件修改',
  plan: '计划',
  mcpToolCall: '工具调用',
}
const statuses: Record<string, string> = {
  inProgress: '执行中',
  completed: '已完成',
  failed: '失败',
  declined: '已拒绝',
  interrupted: '已中断',
  pending: '等待中',
}
const status = computed(() => statuses[props.item.status ?? ''] ?? props.item.status ?? '')
const extra = ref<Record<string, { text: string; nextOffset: number | null }>>({}),
  contentError = ref(''),
  loading = ref(false)
const shownText = computed(() => extra.value.text?.text ?? props.item.text ?? '')
const shownOutput = computed(() => extra.value.output?.text ?? props.item.output ?? '')
const diffLines = computed(() => shownOutput.value.split('\n'))
let contentRequest: AbortController | undefined
onBeforeUnmount(() => contentRequest?.abort())
async function more(field: 'text' | 'output') {
  if ((!props.loadContent && (!props.threadId || !props.turnId)) || loading.value) return
  loading.value = true
  const ctl = (contentRequest = new AbortController())
  contentError.value = ''
  try {
    const prior = extra.value[field]
    const offset = prior?.nextOffset ?? 0
    const r = props.loadContent
      ? await props.loadContent(field, offset, ctl.signal)
      : await request<{ text: string; nextOffset: number | null }>(
          `${props.threadApiBase ?? `/api/v1/threads/${encodeURIComponent(props.threadId!)}`}/items/${encodeURIComponent(props.item.id)}?turnId=${encodeURIComponent(props.turnId!)}&field=${field}&offset=${offset}${props.archived ? '&archived=true' : ''}`,
          undefined,
          'GET',
          ctl.signal,
        )
    if (ctl.signal.aborted) return
    extra.value[field] = { text: (prior?.text ?? '') + r.text, nextOffset: r.nextOffset }
  } catch (e) {
    if (!ctl.signal.aborted) contentError.value = (e as Error).message
  } finally {
    loading.value = false
  }
}
function canMore(field: 'text' | 'output') {
  return (
    props.item.status !== 'inProgress' &&
    (!!props.loadContent || (!!props.threadId && !!props.turnId)) &&
    Boolean(field === 'text' ? props.item.truncatedText : props.item.truncatedOutput) &&
    (!extra.value[field] || extra.value[field].nextOffset !== null)
  )
}
async function copy() {
  copied.value = await copyText(shownOutput.value || shownText.value || '')
  if (copied.value)
    window.setTimeout(() => {
      copied.value = false
    }, 1500)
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
        @click="copy"
      >
        {{ copied ? '已复制' : '复制' }}
      </button>
    </div>
    <div class="bubble">{{ shownText }}</div>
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
      <button class="copy-message" title="复制消息" @click="copy">{{ copied ? '已复制' : '复制' }}</button>
    </div>
    <div class="bubble"><MessageContent :text="shownText" /></div>
  </div>
  <details v-else-if="item.type !== 'agentMessage'" class="tool-item">
    <summary>
      <span class="tool-type">{{ labels[item.type] ?? item.type }}</span><span class="tool-preview">{{
        item.text
      }}</span
      ><span
        class="tool-state"
        :class="{ 'tool-failed': item.status === 'failed' || item.status === 'declined' }"
        >{{ status }}</span
      >
    </summary>
    <div class="tool-content">
      <div class="tool-details-heading">
        <span v-if="item.exitCode !== null && item.exitCode !== undefined">退出码 {{ item.exitCode }}</span
        ><span v-if="item.durationMs != null">{{ (item.durationMs / 1000).toFixed(1) }} 秒</span
        ><button class="copy-tool" @click="copy">{{ copied ? '已复制' : '复制内容' }}</button>
      </div>
      <pre v-if="item.text">{{ shownText }}</pre>
      <MessageContent v-if="item.type === 'plan' && item.text" :text="shownText" />
      <pre
        v-if="item.output && item.type === 'fileChange'"
        class="diff-view"
      ><template v-for="(line,i) in diffLines" :key="i"><span :class="{'diff-add':line.startsWith('+')&&!line.startsWith('+++'),'diff-delete':line.startsWith('-')&&!line.startsWith('---')}">{{line}}<br></span></template></pre>
      <pre v-else-if="item.output">{{ shownOutput }}</pre>
    </div>
  </details>
  <div v-if="item.truncatedText || item.truncatedOutput" class="content-truncated">
    <small class="muted">内容较长，当前为节选。</small
    ><button v-if="canMore('text')" class="outline" :disabled="loading" @click="more('text')">
      加载完整文本</button
    ><button v-if="canMore('output')" class="outline" :disabled="loading" @click="more('output')">
      加载更多输出
    </button>
    <p v-if="contentError" class="error">{{ contentError }}</p>
  </div>
</template>
