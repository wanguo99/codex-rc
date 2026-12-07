<script setup lang="ts">
import type { SessionStatusTone } from './domain/sessionStatus'

defineProps<{ tone: SessionStatusTone }>()
const labels: Record<SessionStatusTone, string> = {
  waiting: '待交互',
  running: '工作中',
  idle: '活跃且空闲',
  cold: '非活跃或状态未知',
}
</script>

<template>
  <span class="session-status-dot" :class="tone" :title="labels[tone]" aria-hidden="true"></span>
</template>
