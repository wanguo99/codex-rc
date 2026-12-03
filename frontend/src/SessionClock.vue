<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { ThreadSummary } from './types'
const props = defineProps<{
  thread: ThreadSummary
  ready: boolean
  scope: string
  archived?: boolean
  lookup: (thread: ThreadSummary, archived?: boolean) => Promise<number | null>
}>()
const root = ref<HTMLElement | null>(null)
const fetched = ref<number | null>(null)
let observer: IntersectionObserver | undefined
let visible = false
let generation = 0
let reading = false
const value = computed(() => props.thread.lastMessageAt ?? fetched.value)
const date = computed(() => {
  if (typeof value.value !== 'number' || !Number.isFinite(value.value)) return null
  const result = new Date(value.value * 1000)
  return Number.isNaN(result.getTime()) ? null : result
})
const label = computed(() => {
  const d = date.value
  if (!d) return '—'
  const clock = d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  return d.toDateString() === new Date().toDateString()
    ? clock
    : d.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' }) + ' ' + clock
})
async function load() {
  if (
    !visible ||
    !props.ready ||
    reading ||
    value.value != null ||
    (!props.archived && props.thread.status !== 'notLoaded')
  )
    return
  const started = generation
  reading = true
  try {
    const time = await props.lookup(props.thread, props.archived)
    if (started === generation) fetched.value = time
  } finally {
    if (started === generation) reading = false
  }
}
watch(
  () =>
    JSON.stringify([
      props.scope,
      props.thread.id,
      props.thread.updatedAt,
      props.thread.recencyAt,
      props.thread.status,
      props.archived,
      props.thread.lastMessageAt,
    ]),
  () => {
    generation++
    reading = false
    fetched.value = null
    void load()
  },
)
watch(
  () => props.ready,
  () => void load(),
)
onMounted(() => {
  if (!root.value) return
  observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting
    if (visible) void load()
  })
  observer.observe(root.value)
})
onBeforeUnmount(() => {
  generation++
  observer?.disconnect()
})
</script>
<template>
  <span
    ref="root"
    class="time"
    :title="
      date ? '最后一条消息：' + date.toLocaleString('zh-CN', { hour12: false }) : '最后一条消息时间未知'
    "
  >
    <time v-if="date" :datetime="date.toISOString()">{{ label }}</time><template v-else>—</template>
  </span>
</template>
