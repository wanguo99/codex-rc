<script setup lang="ts">
import { computed } from 'vue'
import type { Turn } from './domain/session'
import { completedTiming } from './turnTiming'

const props = defineProps<{ turn: Turn }>()
const timing = computed(() => completedTiming(props.turn))
const clock = computed(() =>
  timing.value?.date.toLocaleTimeString('en-US', { hour: 'numeric', minute: '2-digit', hour12: true }),
)
</script>

<template>
  <div v-if="timing" class="turn-completion" :title="timing.date.toLocaleString()">
    <span>Worked for {{ timing.duration }}</span>
    <span aria-hidden="true">•</span>
    <time :datetime="timing.date.toISOString()">{{ clock }}</time>
  </div>
</template>

<style scoped>
.turn-completion {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  margin: 8px 0 12px;
  color: var(--muted);
  font-size: 0.78rem;
  font-variant-numeric: tabular-nums;
}
</style>
