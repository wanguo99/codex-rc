<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { quotaResetSummary, type Limits } from '../../domain/usage'

const props = defineProps<{
  limits: Limits | null
  stale: boolean
  mode: 'resetTime' | 'resetCountdown' | 'both'
}>()
const now = ref(new Date())
const summary = computed(() => quotaResetSummary(props.limits, now.value, props.mode))
function tick() {
  if (!document.hidden) now.value = new Date()
}
let timer: number
onMounted(() => {
  timer = window.setInterval(tick, 30000)
  document.addEventListener('visibilitychange', tick)
})
onBeforeUnmount(() => {
  window.clearInterval(timer)
  document.removeEventListener('visibilitychange', tick)
})
</script>
<template>
  <span
    class="status-control quota-reset-control"
    :title="'额度重置时间（浏览器本地时间）：' + summary.detail + (stale ? ' · 上次读取' : '')"
  >
    <span v-for="(part, index) in summary.compact.split(' · ')" :key="index" class="reset-window"
      >{{ index ? ' · ' : '重置 ' }}{{ part }}</span
    ><template v-if="stale"> · 旧</template>
  </span>
</template>

<style scoped>
.reset-window {
  display: inline-block;
  max-width: 100%;
  font-variant-numeric: tabular-nums;
}
</style>
