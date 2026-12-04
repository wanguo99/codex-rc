<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
const props = defineProps<{ startedAt?: number | null; canInterrupt?: boolean }>()
const now = ref(Date.now())
let timer: number | undefined
const elapsed = computed(() => {
  if (typeof props.startedAt !== 'number' || !Number.isFinite(props.startedAt) || props.startedAt <= 0)
    return null
  const seconds = Math.max(0, Math.floor((now.value - props.startedAt * 1000) / 1000))
  const hours = Math.floor(seconds / 3600),
    minutes = Math.floor((seconds % 3600) / 60),
    remainder = seconds % 60
  return hours > 0
    ? `${hours}h ${minutes}m ${remainder}s`
    : minutes > 0
      ? `${minutes}m ${remainder}s`
      : `${remainder}s`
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
    <span>Codex 正在处理<span v-if="!elapsed">…</span></span>
    <span v-if="elapsed" class="working-elapsed" aria-label="已运行时长">{{ elapsed }}</span>
    <small v-if="canInterrupt" class="working-shortcut">· Esc 停止</small>
  </div>
</template>
<style scoped>
.working {
  flex-wrap: wrap;
  gap: 5px;
  color: var(--muted);
}
.working-elapsed {
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.working-shortcut {
  font-size: 11px;
  color: var(--muted);
  white-space: nowrap;
}
</style>
