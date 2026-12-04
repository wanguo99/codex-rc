<script setup lang="ts">
import { useDialogFocus } from './dialogFocus'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
defineProps<{ limits: Schema<'LimitsResponse'> | null; stale: boolean }>()
const emit = defineEmits<{ close: [] }>()
const { dialog, trap } = useDialogFocus()
const remaining = (w: Schema<'QuotaWindow'>) => Math.max(0, Math.min(100, 100 - w.usedPercent))
function duration(w: Schema<'QuotaWindow'>) {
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
  <div class="modal-scrim" @click.self="emit('close')">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-label="账户额度"
      @keydown="trap"
      @keydown.esc.stop="emit('close')"
    >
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
              <small class="muted"
                >重置时间：{{ w.resetsAt ? new Date(w.resetsAt * 1000).toLocaleString() : '未知' }}</small
              >
            </div>
          </section>
        </template>
        <p v-else class="muted">账户额度不可用（并非无限额度）。</p>
        <p v-if="limits?.updatedAt" class="muted small">
          更新于 {{ new Date(limits.updatedAt * 1000).toLocaleTimeString() }} · 每 30 秒刷新
        </p>
      </div>
    </section>
  </div>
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
