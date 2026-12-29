<script setup lang="ts">
import type { ContentField } from './domain/session'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import ChatItem from './ChatItem.vue'
import type { Item, ActivityPage, ItemContentPage } from './types'

const props = defineProps<{
  connected: boolean
  inlineOutput?: boolean
  historical?: boolean
  liveItems?: Item[]
  loadPage: (cursor: string | null, signal: AbortSignal) => Promise<ActivityPage>
  loadContent?: (
    itemId: string,
    field: ContentField,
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
const completeOutputs = ref(new Map<string, string>())
const outputErrors = ref(new Map<string, string>())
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
// Keep one selected output segment resident. A new segment replaces the previous one.
const segment = ref<{ id: string; text: string; next: number | null; offset: number } | null>(null)
const reading = ref('')
async function readOutput(id: string) {
  const read = props.loadContent
  if (!read || !props.connected || outputRequest) return
  const current = (outputRequest = new AbortController())
  reading.value = id
  outputErrors.value.clear()
  const start = segment.value?.id === id ? (segment.value.next ?? 0) : 0
  let offset: number | null = start
  let text = ''
  try {
    for (let count = 0; count < 4 && offset !== null; count++) {
      const page: ItemContentPage = await read(id, 'output', offset, current.signal)
      if (current.signal.aborted) return
      if (page.nextOffset !== null && page.nextOffset <= offset) throw new Error('输出分页位置未推进。')
      text += page.text
      offset = page.nextOffset
    }
    segment.value = { id, text, next: offset, offset: start }
  } catch (e) {
    if (!current.signal.aborted) outputErrors.value.set(id, (e as Error).message)
  } finally {
    if (outputRequest === current) {
      outputRequest = null
      reading.value = ''
    }
  }
}
const renderedItems = computed(() =>
  visibleItems.value.map((item) => {
    const selected = segment.value
    if (selected?.id === item.id)
      return { ...item, output: selected.text, truncatedOutput: selected.next !== null }
    const output = completeOutputs.value.get(item.id)
    return output === undefined ? item : { ...item, output, truncatedOutput: false }
  }),
)
const outputView = ref<HTMLElement | null>(null)
// The first live snapshot may already be present when the lazy panel mounts.
watch(
  outputView,
  (view) => {
    if (props.inlineOutput && view) view.scrollTop = view.scrollHeight
  },
  { flush: 'post' },
)
watch(renderedItems, async () => {
  if (!props.inlineOutput) return
  const before = outputView.value
  if (before && before.scrollHeight - before.clientHeight - before.scrollTop > 16) return
  await nextTick()
  const view = outputView.value
  if (view) view.scrollTop = view.scrollHeight
})

let outputRequest: AbortController | null = null
function stopOutputs() {
  reading.value = ''
  outputRequest?.abort()
  outputRequest = null
}
async function fillOutputs() {
  const read = props.loadContent
  if (!props.inlineOutput || !read || !props.connected || outputRequest) return
  const current = new AbortController()
  outputRequest = current
  try {
    // Read one output page at a time within the original turn/connection scope.
    while (!current.signal.aborted) {
      const next = visibleItems.value.find(
        (item) =>
          item.truncatedOutput &&
          item.status !== 'inProgress' &&
          item.status !== 'pending' &&
          !completeOutputs.value.has(item.id) &&
          !outputErrors.value.has(item.id),
      )
      if (!next) break
      try {
        let offset: number | null = 0
        const parts: string[] = []
        while (offset !== null) {
          const page = await read(next.id, 'output', offset, current.signal)
          if (current.signal.aborted) return
          if (page.nextOffset !== null && page.nextOffset <= offset) throw new Error('输出分页位置未推进。')
          parts.push(page.text)
          offset = page.nextOffset
        }
        completeOutputs.value.set(next.id, parts.join(''))
      } catch (e) {
        if (!current.signal.aborted) outputErrors.value.set(next.id, (e as Error).message)
      }
    }
  } finally {
    if (outputRequest === current) outputRequest = null
  }
}
watch(
  [visibleItems, () => props.connected],
  ([, connected]) => {
    if (connected) void fillOutputs()
    else {
      stopOutputs()
      outputErrors.value.clear()
    }
  },
  { immediate: true },
)
onBeforeUnmount(stopOutputs)

const visited = new Set<string>()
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
    if (!previous) visited.clear()
    if (previous && page.nextCursor && (page.nextCursor === previous || visited.has(page.nextCursor)))
      throw new Error('执行记录分页游标未推进。')
    if (previous) visited.add(previous)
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
  <div
    class="turn-activity activity-body"
    :style="historical ? { maxHeight: '50dvh', overflow: 'auto' } : undefined"
    :class="{ 'activity-body-inline': inlineOutput }"
  >
    <div v-if="cursor || error" class="activity-actions">
      <button v-if="cursor" class="outline" :disabled="loading || !connected" @click="load(true)">
        加载更早执行记录
      </button>
      <button v-if="error" class="outline" :disabled="loading || !connected" @click="load(!!cursor)">
        重试
      </button>
    </div>
    <p v-if="loading && !visibleItems.length" class="muted small" role="status">正在加载执行记录…</p>
    <p v-if="error" class="error small" role="alert">{{ error }}</p>
    <p v-if="!connected && !loaded" class="muted small">后台未连接，暂时无法加载。</p>
    <p v-if="loaded && !visibleItems.length && !cursor" class="muted small">本轮暂无可用执行记录。</p>
    <div
      v-if="renderedItems.length"
      ref="outputView"
      :class="{ 'activity-scroll': inlineOutput }"
      :role="inlineOutput ? 'region' : undefined"
      :aria-label="inlineOutput ? '执行输出' : undefined"
      :tabindex="inlineOutput ? 0 : undefined"
    >
      <template v-for="item in renderedItems" :key="item.id"
        ><ChatItem
          :item="item"
          :inline-activity="inlineOutput || historical"
          :output-error="outputErrors.get(item.id)"
          :load-content="
            loadContent ? (field, offset, signal) => loadContent!(item.id, field, offset, signal) : undefined
          "
        />
        <template v-if="historical && loadContent">
          <small v-if="segment?.id === item.id && segment.offset"
            >仅显示当前分段，从偏移 {{ segment.offset }} 开始。</small
          >
          <button
            v-if="item.truncatedOutput"
            type="button"
            class="outline"
            :disabled="!!reading || !connected"
            @click="readOutput(item.id)"
          >
            {{
              reading === item.id ? '正在读取…' : segment?.id === item.id ? '查看下一段输出' : '查看完整输出'
            }}
          </button>
        </template></template
      >
    </div>
  </div>
</template>
