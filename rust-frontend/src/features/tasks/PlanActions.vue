<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import { usePlanRequest, type usePlanReceipt } from '../../application/commands/usePlanRequest'
import type { TaskContext } from './context'
import type { PlanProposal, SessionDetails, ThreadSummary } from '../../domain/session'
import { useTaskView } from './useTaskView'

const props = defineProps<
  Pick<TaskContext, 'scope' | 'environment' | 'requestPlan' | 'mode'> & {
    thread: ThreadSummary
    receipt?: ReturnType<typeof usePlanReceipt>
    data: SessionDetails
    preview?: PlanProposal
    hasPlan: boolean
    receivedSteps: boolean
    busy: boolean
    writable: boolean
  }
>()
const emit = defineEmits<{ goal: [proposal?: PlanProposal]; recheck: [] }>()
const releasing = ref(false)
const { component: PlanToolSettings, failed } = useTaskView(
  () => true,
  () => import('../planTools'),
)
const settings = useTemplateRef<{ readonly pending: boolean }>('settings')
const { sending, discussing, locked, request, hint, update } = usePlanRequest(
  props,
  releasing,
  () => emit('recheck'),
  props.receipt,
)
function regenerate() {
  if (
    request.value &&
    !discussing.value &&
    window.confirm('向 Codex 发消息重新划分阶段？收到有效清单前会保留原进度。')
  )
    void update(true)
}
defineExpose({ pending: computed(() => sending.value || releasing.value || settings.value?.pending) })
</script>

<template>
  <section class="plan-controls" aria-label="计划操作">
    <div class="plan-row">
      <button
        type="button"
        class="outline plan-mode"
        :title="discussing ? '退出方案讨论，切回普通模式' : '只讨论方案，不执行任务'"
        :disabled="!mode?.enabled || locked || !writable"
        @click="mode?.toggle()"
      >
        {{ mode?.changing ? '切换中…' : discussing ? '关闭 Plan' : '开启 Plan' }}
      </button>
      <button
        type="button"
        class="plan-request"
        :title="
          discussing ? '发消息整理方案' : thread.activeTurnId ? '追加消息核对进度' : '发消息整理阶段清单'
        "
        :class="preview ? 'outline' : 'primary'"
        :disabled="!request"
        @click="update()"
      >
        {{ sending ? '正在发送…' : (hasPlan ? '更新' : '生成') + (discussing ? '方案' : '计划') }}
      </button>
      <button
        type="button"
        class="plan-goal"
        :title="preview ? '带入最新方案，确认后创建' : '先查看目标，再确认操作'"
        :class="preview ? 'primary' : 'outline'"
        :disabled="locked"
        @click="emit('goal', preview)"
      >
        {{ preview ? '创建目标' : '创建或执行' }}
      </button>
    </div>
    <p v-if="hint" class="muted" role="status">{{ hint }}</p>
    <button
      v-if="!discussing && (data.plan || data.lastPlan)"
      class="regenerate"
      type="button"
      :disabled="!request"
      @click="regenerate"
    >
      重新生成计划
    </button>
    <PlanToolSettings
      v-if="PlanToolSettings"
      ref="settings"
      v-model:releasing="releasing"
      :scope="scope"
      :thread="scope.threadId === thread.id ? thread : undefined"
      :received-steps="receivedSteps"
      :label="environment"
      :disabled="!writable || busy || sending"
    />
    <p v-else-if="failed" role="alert" class="error">计划工具设置加载失败，请刷新页面后重试。</p>
  </section>
</template>
<style scoped>
.plan-controls .regenerate {
  float: right;
  background: transparent;
  border: none;
  color: var(--chat-link);
  padding: 0 4px;
  font-size: 13px;
}
</style>
