<script setup lang="ts">
import { computed } from 'vue'
import type { useServiceUpdates } from './serviceUpdates'
const props = defineProps<{ updates: ReturnType<typeof useServiceUpdates>; restarting: boolean }>()
const current = computed(() => props.updates.status.value)
const phase = computed(() => current.value?.installPhase ?? current.value?.state)
const message = computed(() => {
  const u = props.updates
  if (u.outcome.value) return u.outcome.value
  if (u.pending.value === 'install') return '正在提交更新…'
  if (props.restarting || phase.value === 'restarting') return '正在重启服务，等待连接…'
  if (u.reconnecting.value) return '正在重新连接，核对更新进度…'
  switch (phase.value) {
    case 'queued':
      return '已排队，等待开始更新'
    case 'downloading':
      return current.value?.source === 'local' ? '正在读取本地更新包' : '正在下载更新包'
    case 'verifying':
      return '正在校验更新包'
    case 'installing':
      return '正在备份并安装更新'
    case 'switching':
      return '正在安装并重启服务'
    default:
      return '正在核对更新状态…'
  }
})
const download = computed(() => {
  const { downloadedBytes: n, totalBytes: size } = current.value ?? {}
  if (phase.value !== 'downloading' || n == null || !size || n < 0 || n > size) return
  return {
    percent: Math.floor((n / size) * 100),
    text: (n / 1e6).toFixed(1) + ' / ' + (size / 1e6).toFixed(1) + ' MB',
  }
})
</script>
<template>
  <aside class="update-float" aria-label="更新进度">
    <div>
      <strong role="status">{{ message }}</strong>
      <small v-if="download">{{ download.text }} · {{ download.percent }}%</small>
      <progress v-if="!updates.outcome.value" aria-label="更新进度" :value="download?.percent" max="100" />
    </div>
    <button type="button" aria-label="收起更新进度" @click="updates.progressOpen.value = false">×</button>
  </aside>
</template>
<style scoped>
.update-float {
  position: fixed;
  z-index: 1000;
  top: calc(env(safe-area-inset-top, 0px) + 6px);
  left: 50%;
  transform: translateX(-50%);
  width: min(320px, calc(100% - 96px));
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 5px 4px 5px 12px;
  background: var(--panel);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 14px;
  box-shadow: 0 4px 16px #03121730;
  pointer-events: none;
  font-size: 13px;
}
.update-float div {
  flex: 1;
  min-width: 0;
}
small {
  display: block;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}
progress {
  display: block;
  width: 100%;
  height: 5px;
  margin-top: 4px;
  accent-color: var(--focus);
}
button {
  pointer-events: auto;
  width: 40px;
  height: 40px;
  background: transparent;
  color: var(--muted);
  border: 0;
  font-size: 20px;
}
</style>
