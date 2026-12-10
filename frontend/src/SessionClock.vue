<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { ThreadSummary } from './types'
import { ApiError } from './api'
const props = defineProps<{
  thread: ThreadSummary
  ready: boolean
  scope: string
  archived?: boolean
  lookup: (thread: ThreadSummary, archived: boolean, signal: AbortSignal) => Promise<number | null>
}>()
const root = ref<HTMLElement | null>(null)
const fetched = ref<number | null>(null)
let observer: IntersectionObserver | undefined
let visible = false
let generation = 0
let controller: AbortController | undefined
let retryTimer: ReturnType<typeof setTimeout> | undefined
let attempted = false
let retries = 0
const value = computed(() => props.thread.lastMessageAt ?? (props.ready ? fetched.value : null))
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
function cancel() {
  generation++
  controller?.abort()
  controller = undefined
  clearTimeout(retryTimer)
  retryTimer = undefined
}
async function load() {
  if (
    !visible ||
    !props.ready ||
    controller ||
    retryTimer ||
    attempted ||
    value.value != null ||
    (!props.archived && props.thread.status !== 'notLoaded')
  )
    return
  const started = generation
  const ctl = (controller = new AbortController())
  try {
    const time = await props.lookup(props.thread, !!props.archived, ctl.signal)
    if (started === generation && !ctl.signal.aborted) {
      fetched.value = time
      attempted = true
    }
  } catch (error) {
    if (started !== generation || ctl.signal.aborted) return
    // Do not retry revoked or unknown thread identities, nor turn a timestamp
    // failure into a global dialog. A short, bounded retry helps shared budget
    // contention while the row is visible.
    const transient =
      (error instanceof ApiError && (error.transientRead || [429, 502, 503, 504].includes(error.status))) ||
      error instanceof TypeError ||
      (error instanceof DOMException && error.name === 'TimeoutError')
    if (visible && props.ready && retries < 2 && transient) {
      retries++
      retryTimer = setTimeout(() => {
        retryTimer = undefined
        void load()
      }, 600 * retries)
    } else if (!transient) attempted = true
  } finally {
    if (started === generation) controller = undefined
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
    cancel()
    attempted = false
    retries = 0
    fetched.value = null
    void load()
  },
)
watch(
  () => props.ready,
  (ready) => {
    if (!ready) {
      cancel()
      fetched.value = null
      attempted = false
      retries = 0
    } else void load()
  },
)
onMounted(() => {
  if (!root.value) return
  observer = new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting
    if (visible) void load()
    else {
      cancel()
      retries = 0
    }
  })
  observer.observe(root.value)
})
onBeforeUnmount(() => {
  cancel()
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
