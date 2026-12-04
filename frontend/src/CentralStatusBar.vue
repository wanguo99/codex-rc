<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import StatusStrip from './StatusStrip.vue'
import CentralQuotaDetails from './CentralQuotaDetails.vue'
import type { Limits } from './domain/usage'
import type { ThreadSummary } from './domain/session'
const props = defineProps<{
  thread: Pick<ThreadSummary, 'id'> &
    Partial<
      Pick<ThreadSummary, 'model' | 'reasoningEffort' | 'permissionProfile' | 'contextRemainingPercent'>
    >
  limits: Limits | null
  quotaStale: boolean
  canOpenSettings?: boolean
}>()
const emit = defineEmits<{ settings: [] }>()
const quotaOpen = ref(false)
watch(
  () => props.thread.id,
  () => {
    quotaOpen.value = false
  },
)
const modelText = computed(() =>
  [props.thread.model ?? '模型未知', props.thread.reasoningEffort].filter(Boolean).join(' · '),
)
const quotaText = computed(() => {
  const windows = props.limits?.available ? (props.limits.items[0]?.windows ?? []) : []
  return (
    windows
      .map((w) => {
        const d = w.durationMinutes
        const label = d ? (d % 1440 === 0 ? d / 1440 + 'd' : d % 60 === 0 ? d / 60 + 'h' : d + 'm') + ' ' : ''
        return label + Math.max(0, Math.min(100, 100 - w.usedPercent)) + '%'
      })
      .join(' · ') || '—'
  )
})
</script>
<template>
  <StatusStrip class="central-status-footer">
    <template #primary>
      <button
        class="status-control model-control"
        :title="modelText"
        aria-label="模型与权限"
        :disabled="!canOpenSettings"
        @click="emit('settings')"
      >
        {{ modelText }} ▾
      </button>
      <button
        class="status-control quota-control"
        :title="'额度 ' + quotaText + (quotaStale ? ' · 上次读取' : '')"
        @click="quotaOpen = true"
      >
        额度 {{ quotaText }}<span v-if="quotaStale"> · 旧</span> ▾
      </button>
    </template>
    <template #secondary>
      <span class="status-control context-control">
        上下文 {{ thread.contextRemainingPercent == null ? '—' : thread.contextRemainingPercent + '%' }}
      </span>
      <button
        class="status-control permission-control"
        aria-label="选择权限模式"
        :disabled="!canOpenSettings"
        :title="'权限 ' + (thread.permissionProfile ?? '未知')"
        @click="emit('settings')"
      >
        权限 {{ thread.permissionProfile ?? '未知' }} ▾
      </button>
    </template>
  </StatusStrip>
  <CentralQuotaDetails v-if="quotaOpen" :limits="limits" :stale="quotaStale" @close="quotaOpen = false" />
</template>
