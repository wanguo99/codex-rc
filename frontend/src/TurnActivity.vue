<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ChatItem from './ChatItem.vue'
import type { Item, ActivityPage, ItemContentPage } from './types'

const props = defineProps<{
  connected: boolean
  running?: boolean
  liveItems?: Item[]
  loadPage: (cursor: string | null, signal: AbortSignal) => Promise<ActivityPage>
  loadContent?: (
    itemId: string,
    field: 'text' | 'output',
    offset: number,
    signal: AbortSignal,
  ) => Promise<ItemContentPage>
}>()
const loaded = ref(false)
const loading = ref(false)
const error = ref('')
const items = ref<Item[]>([])
const cursor = ref<string | null>(null)
const recent = ref<Item[]>([])
watch(
  () => props.liveItems,
  (snapshot) => {
    recent.value = snapshot
      ? [...new Map([...recent.value, ...snapshot].map((item) => [item.id, item])).values()].slice(-30)
      : []
  },
  { immediate: true },
)
function longerPreview(live?: string, saved?: string) {
  return saved && saved.startsWith(live ?? '') ? saved : live
}
const visibleItems = computed(() => {
  const merged = new Map(items.value.map((item) => [item.id, item]))
  for (const item of recent.value) {
    const stored = merged.get(item.id)
    // The persisted page can have a longer preview than the bounded live frame.
    const text = longerPreview(item.text, stored?.text)
    const output = longerPreview(item.output, stored?.output)
    merged.set(item.id, {
      ...stored,
      ...item,
      text,
      output,
      truncatedText:
        text !== item.text ? stored?.truncatedText : (item.truncatedText ?? stored?.truncatedText),
      truncatedOutput:
        output !== item.output ? stored?.truncatedOutput : (item.truncatedOutput ?? stored?.truncatedOutput),
    })
  }
  return [...merged.values()]
})

let controller: AbortController | null = null
function cancel() {
  controller?.abort()
  controller = null
  loading.value = false
}
async function load(earlier = false) {
  if (loading.value || !props.connected || (earlier && !cursor.value)) return
  loading.value = true
  const current = new AbortController()
  controller = current
  error.value = ''
  try {
    const previous = earlier ? cursor.value : null
    const page = await props.loadPage(previous, current.signal)
    if (current.signal.aborted) return
    if (previous && page.nextCursor === previous) throw new Error('执行记录分页游标未推进。')
    const ordered = earlier ? [...page.items, ...items.value] : page.items
    items.value = [...new Map(ordered.map((item) => [item.id, item])).values()]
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

watch(
  () => props.connected,
  (connected, _previous, onCleanup) => {
    if (connected) void load()
    onCleanup(cancel)
  },
  { immediate: true },
)
</script>

<template>
  <div class="turn-activity activity-body">
    <div v-if="cursor || error" class="activity-actions">
      <button v-if="cursor" class="outline" :disabled="loading || !connected" @click="load(true)">
        加载更早执行记录
      </button>
      <button v-if="error" class="outline" :disabled="loading || !connected" @click="load()">重试</button>
    </div>
    <p v-if="loading && !visibleItems.length" class="muted small" role="status">正在加载执行记录…</p>
    <p v-if="error" class="error small" role="alert">{{ error }}</p>
    <p v-if="!connected && !loaded" class="muted small">后台未连接，暂时无法加载。</p>
    <p v-if="loaded && !visibleItems.length && !cursor" class="muted small">本轮暂无可用执行记录。</p>
    <ChatItem
      v-for="item in visibleItems"
      :key="item.id"
      :item="item"
      :live="running"
      :load-content="
        loadContent ? (field, offset, signal) => loadContent!(item.id, field, offset, signal) : undefined
      "
    />
  </div>
</template>
