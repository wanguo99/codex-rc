<script setup lang="ts">
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import StatusStrip from './StatusStrip.vue'
import QuotaResetStatus from './QuotaResetStatus.vue'
import { quotaPercentSummary, type Limits } from './domain/usage'
import type { ThreadSummary } from './domain/session'
import type { StatusField } from './appearance'
const QuotaDetailsDialog = defineAsyncComponent(() => import('./QuotaDetailsDialog.vue'))
const props = defineProps<{
  thread: Pick<ThreadSummary, 'id'> &
    Partial<
      Pick<
        ThreadSummary,
        'model' | 'reasoningEffort' | 'permissionProfile' | 'contextRemainingPercent' | 'gitBranch'
      >
    >
  limits: Limits | null
  quotaStale: boolean
  canOpenSettings?: boolean
  fields: StatusField[]
  connected?: boolean
}>()
const emit = defineEmits<{ settings: [trigger: HTMLElement] }>()
function openSettings(event: MouseEvent) {
  if (event.currentTarget instanceof HTMLElement) emit('settings', event.currentTarget)
}
const model = computed(() => props.thread.model?.trim() || '模型未知')
const effort = computed(() => props.thread.reasoningEffort?.trim() || '默认')
const quotaOpen = ref(false)
watch(
  () => props.thread.id,
  () => {
    quotaOpen.value = false
  },
)
const isPrimary = (field: StatusField) => field === 'model' || field === 'effort' || field === 'quota'
const primaryFields = computed(() => props.fields.filter(isPrimary))
const secondaryFields = computed(() => {
  const fields: (StatusField | 'both')[] = props.fields.filter((field) => !isPrimary(field))
  const i = fields.indexOf('resetTime')
  if (i >= 0 && fields[i + 1] === 'resetCountdown') fields.splice(i, 2, 'both')
  return fields
})
const quotaText = computed(() => quotaPercentSummary(props.limits))
</script>
<template>
  <StatusStrip v-if="fields.length" class="session-status-bar">
    <template #primary>
      <template v-for="field in primaryFields" :key="field">
        <button
          v-if="field !== 'quota'"
          class="status-control model-control"
          :aria-label="field === 'model' ? '模型与权限：' + model : '推理强度：' + effort"
          :disabled="!canOpenSettings"
          @click="openSettings"
        >
          {{ field === 'model' ? model : effort }} ▾
        </button>
        <button
          v-else-if="quotaText !== '—'"
          class="status-control quota-control"
          :title="'额度 ' + quotaText + (quotaStale ? ' · 上次读取' : '')"
          @click="quotaOpen = true"
        >
          额度 {{ quotaText }}<span v-if="quotaStale"> · 旧</span> ▾
        </button>
      </template>
    </template>
    <template #secondary>
      <template v-for="field in secondaryFields" :key="field">
        <span v-if="field === 'context'" class="status-control context-control">
          上下文 {{ thread.contextRemainingPercent == null ? '—' : thread.contextRemainingPercent + '%' }}
        </span>
        <span
          v-else-if="field === 'git' && thread.gitBranch"
          class="status-control"
          :title="thread.gitBranch"
        >
          Git {{ thread.gitBranch }}
        </span>
        <span v-else-if="field === 'connection' && connected !== undefined" class="status-control">
          {{ connected ? '已连接' : '连接不可用' }}
        </span>
        <button
          v-else-if="field === 'permission'"
          class="status-control permission-control"
          :aria-label="'权限 ' + (thread.permissionProfile ?? '未知') + '，选择权限模式'"
          :disabled="!canOpenSettings"
          :title="'权限 ' + (thread.permissionProfile ?? '未知')"
          @click="openSettings"
        >
          权限 {{ thread.permissionProfile ?? '未知' }} ▾
        </button>
        <QuotaResetStatus
          v-else-if="field === 'both' || field === 'resetTime' || field === 'resetCountdown'"
          :mode="field"
          :limits="limits"
          :stale="quotaStale"
        />
      </template>
    </template>
  </StatusStrip>
  <QuotaDetailsDialog
    v-if="quotaOpen && quotaText !== '—'"
    :limits="limits"
    :stale="quotaStale"
    @close="quotaOpen = false"
  />
</template>
