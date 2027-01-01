<script setup lang="ts">
import WorkspaceModal from '../../shared/ui/WorkspaceModal.vue'
import { quotaTimestamp, type Limits, type QuotaWindow } from '../../domain/usage'
defineProps<{ limits: Limits | null; stale: boolean; unsupported?: boolean; returnTo?: HTMLElement | null }>()
const emit = defineEmits<{ close: [] }>()
const remaining = (w: QuotaWindow) => Math.max(0, Math.min(100, 100 - w.usedPercent))
function duration(w: QuotaWindow) {
  const d = w.durationMinutes
  return d
    ? d % 1440 === 0
      ? d / 1440 + ' 天'
      : d % 60 === 0
        ? d / 60 + ' 小时'
        : d + ' 分钟'
    : w.kind === 'primary'
      ? '主额度'
      : '次额度'
}
</script>
<template>
  <WorkspaceModal label="账户额度" :return-to="returnTo" @close="emit('close')">
    <header class="dialog-header">
      <h2>账户额度</h2>
      <button class="icon-btn dialog-close" aria-label="关闭额度详情" @click="emit('close')">×</button>
    </header>
    <div class="dialog-body quota-details">
      <p v-if="stale" class="muted small">暂时无法更新，显示上次有效额度。</p>
      <template v-if="limits?.available">
        <section v-for="limit in limits.items" :key="limit.id" class="quota-detail">
          <strong>{{ limit.label }}</strong>
          <div v-for="w in limit.windows" :key="w.kind" class="quota-detail-window">
            <span>{{ duration(w) }} · 剩余 {{ remaining(w) }}%</span>
            <progress
              :value="remaining(w)"
              max="100"
              :aria-label="limit.label + ' ' + duration(w) + ' 剩余额度'"
            />
            <small class="muted">重置时间：{{ quotaTimestamp(w.resetsAt) }}</small>
          </div>
        </section>
      </template>
      <p v-else-if="unsupported" class="muted">当前服务暂不提供账户额度。</p>
      <p v-else class="muted">账户额度不可用（并非无限额度）。</p>
      <p v-if="limits?.updatedAt" class="muted small">
        更新于 {{ quotaTimestamp(limits.updatedAt, true) }} · 每 30 秒刷新
      </p>
    </div>
  </WorkspaceModal>
</template>
<style scoped>
.quota-details,
.quota-detail,
.quota-detail-window {
  display: grid;
  gap: 8px;
}
.quota-detail {
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.quota-detail-window progress {
  width: 100%;
  height: 10px;
  accent-color: var(--accent);
}
</style>
