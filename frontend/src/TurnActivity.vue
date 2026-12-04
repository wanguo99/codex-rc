<script setup lang="ts">
import { onBeforeUnmount, ref } from 'vue'
import ChatItem from './ChatItem.vue'
import { request } from './api'
import type { Item, ActivityPage, ItemContentPage } from './types'

const props = defineProps<{
  archived?: boolean
  threadApiBase?: string
  threadId: string
  turnId: string
  time?: string
  connected: boolean
  summary?: boolean
  cachedCount?: number | null
  loadPage?: (cursor: string | null, signal: AbortSignal) => Promise<ActivityPage>
  loadContent?: (
    itemId: string,
    field: 'text' | 'output',
    offset: number,
    signal: AbortSignal,
  ) => Promise<ItemContentPage>
}>()
const open = ref(false),
  loaded = ref(false),
  loading = ref(false),
  error = ref('')
const items = ref<Item[]>([]),
  cursor = ref<string | null>(null)

let controller: AbortController | null = null
onBeforeUnmount(() => controller?.abort())
async function load(earlier = false) {
  if (loading.value || !props.connected || (earlier && !cursor.value)) return
  loading.value = true
  const current = new AbortController()
  controller = current
  error.value = ''
  try {
    const params = new URLSearchParams({ limit: '30' })
    if (props.archived) params.set('archived', 'true')
    const previous = earlier ? cursor.value : null
    if (previous) params.set('cursor', previous)
    const page = props.loadPage
      ? await props.loadPage(previous, current.signal)
      : await request<{ items: Item[]; nextCursor: string | null }>(
          `${props.threadApiBase ?? `/api/v1/threads/${encodeURIComponent(props.threadId)}`}/turns/${encodeURIComponent(props.turnId)}/activity?${params}`,
          undefined,
          'GET',
          current.signal,
        )
    if (current.signal.aborted) return
    if (previous && page.nextCursor === previous) throw new Error('执行记录分页游标未推进。')
    const merged = new Map<string, Item>()
    for (const item of [...page.items, ...(earlier ? items.value : [])]) merged.set(item.id, item)
    items.value = [...merged.values()]
    cursor.value = page.nextCursor
    loaded.value = true
  } catch (e) {
    if (!current.signal.aborted) error.value = (e as Error).message
  } finally {
    if (controller === current) {
      controller = null
      loading.value = false
    }
  }
}

function toggle() {
  open.value = !open.value
  if (!open.value) {
    controller?.abort()
    controller = null
    loading.value = false
  } else if (!loaded.value) void load()
}
</script>

<template>
  <div class="turn-activity">
    <div :class="{ 'activity-body': open }">
      <template v-if="open">
        <div class="activity-actions">
          <button v-if="cursor" class="outline" :disabled="loading || !connected" @click="load(true)">
            加载更早执行记录
          </button>
          <button class="outline" :disabled="loading || !connected" @click="load()">刷新执行记录</button>
        </div>
        <p v-if="loading" class="muted small" role="status">正在加载执行记录…</p>
        <p v-if="error" class="error small" role="alert">{{ error }}</p>
        <p v-if="!connected && !loaded" class="muted small">后台未连接，暂时无法加载。</p>
        <p v-if="loaded && !items.length && !cursor" class="muted small">本轮暂无可用执行记录。</p>
        <ChatItem
          v-for="item in items"
          :key="item.id"
          :item="item"
          :thread-id="threadId"
          :thread-api-base="threadApiBase"
          :archived="archived"
          :turn-id="turnId"
          :time="time"
          :load-content="
            loadContent ? (field, offset, signal) => loadContent!(item.id, field, offset, signal) : undefined
          "
        />
      </template>
      <button class="outline activity-toggle" :aria-expanded="open" @click="toggle">
        <span aria-hidden="true">{{ open ? '▴' : '▸' }}</span>
        {{ open ? '收起执行记录' : '查看本轮执行记录' }}
      </button>
    </div>
    <small v-if="summary && !open" class="muted activity-summary">{{
      cachedCount != null ? '缓存执行项 ' + cachedCount + '（可能不完整）' : '有执行活动，详情按需读取'
    }}</small>
  </div>
</template>
