<script setup lang="ts">
import { computed, ref } from 'vue'
import { briefTime, messageTime } from './conversationTime'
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
const short = computed(() =>
  date.value ? (started.value ? '' : '完成 ') + briefTime(date.value, true) : '时间未知',
)
const full = computed(() => {
  if (!date.value) return 'Codex 未提供该消息的准确时间'
  return (
    (started.value ? '开始：' : '完成：') +
    messageTime(date.value) +
    (started.value && valid(props.completedAtMs) && props.completedAtMs !== props.startedAtMs
      ? ' · 完成：' + messageTime(new Date(props.completedAtMs!))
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
