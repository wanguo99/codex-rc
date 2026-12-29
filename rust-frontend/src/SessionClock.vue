<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { briefTime, sessionTime } from './conversationTime'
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
  () => props.kind + '时间' + (date.value ? '：' + sessionTime(date.value) : '未知'),
)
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
    <time v-if="date" :datetime="date.toISOString()">{{ briefTime(date) }}</time><template v-else>—</template>
  </span>
</template>
