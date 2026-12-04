<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import { request } from './api'
import MessageTimestamp from './MessageTimestamp.vue'
import type { HistorySearchPage, ItemContentPage } from './domain/session'
type Match = HistorySearchPage['matches'][number]
const props = defineProps<{
  threadId: string
  initialQuery: string
  connected: boolean
  threadApiBase?: string
  archived?: boolean
  canLocate?: (turnId: string, itemId: string) => boolean
  searchPage?: (query: string, cursor: string | null, signal: AbortSignal) => Promise<HistorySearchPage>
  readItem?: (turnId: string, itemId: string, offset: number, signal: AbortSignal) => Promise<ItemContentPage>
}>()
const base = () => props.threadApiBase ?? '/api/v1/threads/' + encodeURIComponent(props.threadId)
const emit = defineEmits<{ close: []; locate: [turnId: string, itemId: string, query: string] }>()
const query = ref(props.initialQuery),
  searched = ref(''),
  matches = ref<Match[]>([]),
  scanned = ref(0),
  partial = ref(0),
  cursor = ref<string | null>(null),
  busy = ref(false),
  error = ref(''),
  complete = ref(false)
const preview = ref<{ target: Match; text: string; next: number | null } | null>(null)
let controller: AbortController | null = null,
  previewController: AbortController | null = null
function closePreview() {
  previewController?.abort()
  preview.value = null
}
function stop() {
  controller?.abort()
  controller = null
  busy.value = false
}
onBeforeUnmount(() => {
  stop()
  previewController?.abort()
})
async function search(continueSearch = false) {
  if (busy.value || !props.connected || !query.value.trim()) return
  if (!continueSearch) {
    searched.value = query.value.trim()
    matches.value = []
    scanned.value = 0
    partial.value = 0
    cursor.value = null
    complete.value = false
    closePreview()
  }
  if (continueSearch && (!cursor.value || query.value.trim() !== searched.value)) return
  const current = new AbortController()
  controller = current
  busy.value = true
  error.value = ''
  try {
    const requestedCursor = cursor.value
    const page = props.searchPage
      ? await props.searchPage(searched.value, requestedCursor, current.signal)
      : await request<HistorySearchPage>(
          base() + '/history-search',
          {
            query: searched.value,
            cursor: cursor.value,
            ...(props.threadApiBase ? { archived: !!props.archived } : {}),
          },
          'POST',
          current.signal,
        )
    if (current.signal.aborted) return
    if (requestedCursor && page.nextCursor === requestedCursor) throw new Error('历史搜索分页未推进。')
    const seen = new Set(matches.value.map((m) => JSON.stringify([m.turnId, m.itemId])))
    for (const item of page.matches) {
      const key = JSON.stringify([item.turnId, item.itemId])
      if (!seen.has(key)) {
        seen.add(key)
        matches.value.push(item)
      }
    }
    scanned.value += page.scanned
    partial.value += page.partialCount
    cursor.value = page.nextCursor ?? null
    complete.value = !cursor.value
    if (page.limitReached) error.value = '已达本次 100 页扫描上限；结果不代表全部历史。'
    if (matches.value.length >= 200) {
      error.value = '结果已达 200 条上限，请缩小搜索词。'
      matches.value = matches.value.slice(0, 200)
      complete.value = true
      cursor.value = null
    }
  } catch (e) {
    if (!current.signal.aborted) error.value = (e as Error).message
  } finally {
    if (controller === current) {
      controller = null
      busy.value = false
    }
  }
}
async function read(match: Match, more = false) {
  previewController?.abort()
  const current = new AbortController()
  previewController = current
  const offset =
    more && preview.value?.target.itemId === match.itemId && preview.value.target.turnId === match.turnId
      ? (preview.value.next ?? 0)
      : 0
  try {
    const params = new URLSearchParams({
      turnId: match.turnId,
      field: 'text',
      offset: String(offset),
      ...(props.threadApiBase ? { archived: String(!!props.archived) } : {}),
    })
    const data = props.readItem
      ? await props.readItem(match.turnId, match.itemId, offset, current.signal)
      : await request<ItemContentPage>(
          base() + '/items/' + encodeURIComponent(match.itemId) + '?' + params,
          undefined,
          'GET',
          current.signal,
        )
    if (current.signal.aborted) return
    preview.value = {
      target: match,
      text: (offset ? (preview.value?.text ?? '') : '') + data.text,
      next: data.nextOffset,
    }
  } catch (e) {
    if (!current.signal.aborted) error.value = (e as Error).message
  }
}
</script>
<template>
  <div class="modal-scrim" @click.self="emit('close')">
    <section
      class="dialog history-search-dialog"
      role="dialog"
      aria-modal="true"
      aria-label="搜索会话历史"
      @keydown.esc.stop.prevent="emit('close')"
    >
      <header class="dialog-header">
        <div>
          <h2>搜索会话历史</h2>
          <p class="muted small">仅当前会话；逐页读取，不建立全文索引。</p>
        </div>
        <button class="dialog-close icon-btn" aria-label="关闭历史搜索" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body">
        <div class="history-search-controls">
          <input
            v-model="query"
            maxlength="300"
            aria-label="历史搜索词"
            placeholder="搜索更早的文字消息"
          /><button class="primary" :disabled="busy || !connected || !query.trim()" @click="search()">
            开始搜索</button
          ><button v-if="busy" class="outline" @click="stop">停止</button>
        </div>
        <p class="muted small" role="status">
          已扫描 {{ scanned }} 项，匹配 {{ matches.length }} 条{{ complete ? ' · 已结束' : '' }}。<span
            v-if="partial"
          >
            {{ partial }} 项过长，仅匹配前 100000 字。</span
          >
        </p>
        <p v-if="error" class="error">{{ error }}</p>
        <div class="history-search-results">
          <article v-for="item in matches" :key="JSON.stringify([item.turnId, item.itemId])">
            <div class="muted small">
              {{ item.role === 'user' ? '你' : 'Codex' }}
              <MessageTimestamp :started-at-ms="item.startedAtMs" :completed-at-ms="item.completedAtMs" />
            </div>
            <p>{{ item.excerpt }}</p>
            <button class="outline" @click="read(item)">查看原消息</button>
            <button
              class="outline"
              :disabled="canLocate && !canLocate(item.turnId, item.itemId)"
              @click="emit('locate', item.turnId, item.itemId, searched)"
            >
              {{ canLocate && !canLocate(item.turnId, item.itemId) ? '未加载到聊天区' : '定位已加载消息' }}
            </button>
          </article>
        </div>
        <button
          v-if="cursor && !complete"
          class="outline"
          :disabled="busy || !connected || query.trim() !== searched"
          @click="search(true)"
        >
          继续搜索更早历史
        </button>
        <div v-if="preview" class="history-search-preview">
          <header>
            <strong>原消息（独立阅读，不改变当前历史）</strong
            ><button class="outline" @click="closePreview">关闭</button>
          </header>
          <pre>{{ preview.text }}</pre>
          <button v-if="preview.next != null" class="outline" @click="read(preview.target, true)">
            加载更多原文
          </button>
        </div>
      </div>
    </section>
  </div>
</template>
<style scoped>
.history-search-controls {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.history-search-controls input {
  flex: 1;
  min-width: 160px;
}
.history-search-results {
  max-height: 36vh;
  overflow: auto;
  display: grid;
  gap: 8px;
}
.history-search-results article {
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px;
  overflow-wrap: anywhere;
}
.history-search-preview {
  margin-top: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px;
}
.history-search-preview header {
  display: flex;
  justify-content: space-between;
  gap: 6px;
}
.history-search-preview pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  max-height: 28vh;
  overflow: auto;
}
</style>
