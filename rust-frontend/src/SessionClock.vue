<script setup lang="ts">
import { computed, type VNodeRef } from 'vue'
import { briefTime, sessionTime } from './conversationTime'
import { isKnownTime } from './domain/sessionSorting'
import { observeVisibility } from './observeVisibility'
const props = defineProps<{ time?: number | null; kind: string; track: boolean }>()
const emit = defineEmits<{ visible: [boolean] }>()
let observer: IntersectionObserver | undefined
const date = computed(() => {
  if (!isKnownTime(props.time)) return null
  const result = new Date(props.time * 1000)
  return Number.isNaN(result.getTime()) ? null : result
})
const description = computed(
  () => props.kind + '时间' + (date.value ? '：' + sessionTime(date.value) : '未知'),
)
// Vue releases the template ref both on unmount and when a row becomes active.
const trackVisibility: VNodeRef = (element) => {
  if (element instanceof Element) {
    observer ??= observeVisibility(element, (visible) => emit('visible', visible))
  } else if (observer) {
    observer.disconnect()
    observer.takeRecords()
    observer = undefined
    emit('visible', false)
  }
}
</script>
<template>
  <span
    :ref="track ? trackVisibility : undefined"
    class="time"
    :title="description"
    :aria-label="description"
    role="group"
  >
    <time v-if="date" :datetime="date.toISOString()">{{ briefTime(date) }}</time><template v-else>—</template>
  </span>
</template>
