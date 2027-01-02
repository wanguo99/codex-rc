<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { formatDuration } from './turnTiming'
const props = defineProps<{ startedAt?: number | null; retryProgress?: string | null }>()
const now = ref(Date.now())
let timer: number | undefined
const elapsed = computed(() => {
  if (typeof props.startedAt !== 'number' || !Number.isFinite(props.startedAt) || props.startedAt <= 0)
    return null
  const seconds = Math.max(0, Math.floor((now.value - props.startedAt * 1000) / 1000))
  return formatDuration(seconds)
})
onMounted(() => {
  timer = window.setInterval(() => {
    now.value = Date.now()
  }, 1000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>
<template>
  <div class="working">
    <span class="processing-dot" aria-hidden="true"></span>
    <span v-if="retryProgress != null" role="status" class="retrying">Reconnecting… {{ retryProgress }}</span>
    <span v-else>Codex 正在处理<span v-if="!elapsed">…</span></span>
    <span v-if="elapsed" class="working-elapsed" aria-label="已运行时长">{{ elapsed }}</span>
  </div>
</template>
<style scoped>
.working {
  flex-wrap: wrap;
  gap: 5px;
  color: var(--muted);
}
.retrying {
  color: var(--warning);
  font-weight: 600;
}
.working-elapsed {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
</style>
