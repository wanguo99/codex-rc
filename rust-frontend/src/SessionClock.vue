<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { isKnownTime } from './domain/sessionSorting'
import { observeVisibility } from './observeVisibility'
const props = defineProps<{ time?: number | null; kind: string }>()
const emit = defineEmits<{ visible: [boolean] }>()
const root = ref<HTMLElement | null>(null)
let observer: IntersectionObserver | undefined
const date = computed(() => {
  if (!isKnownTime(props.time)) return null
  const result = new Date(props.time * 1000)
  return Number.isNaN(result.getTime()) ? null : result
})
const description = computed(
  () =>
    props.kind +
    '时间' +
    (date.value ? '：' + date.value.toLocaleString('zh-CN', { hour12: false }) : '未知'),
)
const label = computed(() => {
  const d = date.value
  if (!d) return '—'
  const clock = d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  return d.toDateString() === new Date().toDateString()
    ? clock
    : d.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' }) + ' ' + clock
})
onMounted(() => {
  if (!root.value) return
  observer = observeVisibility(root.value, (visible) => emit('visible', visible))
})
onBeforeUnmount(() => {
  observer?.disconnect()
  emit('visible', false)
})
</script>
<template>
  <span ref="root" class="time" :title="description" :aria-label="description" role="group">
    <time v-if="date" :datetime="date.toISOString()">{{ label }}</time><template v-else>—</template>
  </span>
</template>
