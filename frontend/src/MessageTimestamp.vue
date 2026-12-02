<script setup lang="ts">
import { computed, ref } from 'vue'
const props = defineProps<{ startedAtMs?: number | null; completedAtMs?: number | null }>()
const expanded = ref(false)
function valid(value?: number | null) {
  return typeof value === 'number' && Number.isFinite(value) && !Number.isNaN(new Date(value).getTime())
}
const started = computed(() => valid(props.startedAtMs))
const time = computed(() =>
  started.value ? props.startedAtMs : valid(props.completedAtMs) ? props.completedAtMs : null,
)
const date = computed(() => (time.value == null ? null : new Date(time.value)))
const short = computed(() => {
  if (!date.value) return '时间未知'
  const now = new Date()
  const d = date.value
  const clock = d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  const prefix =
    d.toDateString() === now.toDateString()
      ? ''
      : d.toLocaleDateString('zh-CN', {
          ...(d.getFullYear() !== now.getFullYear() ? { year: 'numeric' } : {}),
          month: '2-digit',
          day: '2-digit',
        }) + ' '
  return (started.value ? '' : '完成 ') + prefix + clock
})
const full = computed(() => {
  if (!date.value) return 'Codex 未提供该消息的准确时间'
  const display = (d: Date) =>
    d.toLocaleString('zh-CN', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
      timeZoneName: 'short',
    })
  return (
    (started.value ? '开始：' : '完成：') +
    display(date.value) +
    (started.value && valid(props.completedAtMs) && props.completedAtMs !== props.startedAtMs
      ? ' · 完成：' + display(new Date(props.completedAtMs!))
      : '')
  )
})
</script>
<template>
  <button
    v-if="date"
    type="button"
    class="message-timestamp"
    :title="full"
    :aria-label="full"
    :aria-expanded="expanded"
    @click="expanded = !expanded"
  >
    <time :datetime="date.toISOString()">{{ short }}</time>
  </button>
  <span v-else class="timestamp-unknown" :title="full">时间未知</span>
  <span v-if="expanded && date" class="timestamp-full" role="status">{{ full }}</span>
</template>
