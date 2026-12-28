<script setup lang="ts">
import { computed, ref, useTemplateRef } from 'vue'
import { usePlanRequest } from '../application/commands/usePlanRequest'
import type { TaskContext } from './TaskProgress.vue'
import type { PlanProposal, ThreadSummary } from '../domain/session'
import PlanToolSettings from './PlanToolSettings.vue'

const props = defineProps<
  Pick<TaskContext, 'scope' | 'environment' | 'requestPlan' | 'mode'> & {
    thread: ThreadSummary
    preview?: PlanProposal
    hasPlan: boolean
    receivedSteps: boolean
    busy: boolean
    writable: boolean
  }
>()
const emit = defineEmits<{ goal: [proposal?: PlanProposal] }>()
const releasing = ref(false)
const settings = useTemplateRef('settings')
const { sending, discussing, locked, request, hint, update } = usePlanRequest(props, releasing)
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
        @click="update"
      >
        {{ sending ? '正在发送…' : hasPlan ? '更新计划' : '生成计划' }}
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
    <PlanToolSettings
      ref="settings"
      v-model:releasing="releasing"
      :scope="scope"
      :thread="scope.threadId === thread.id ? thread : undefined"
      :received-steps="receivedSteps"
      :label="environment"
      :disabled="!writable || busy || sending"
    />
  </section>
</template>
<style scoped>
.plan-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}
.plan-row button {
  padding: 4px 2px;
  line-height: 1.3;
}
@media (min-width: 761px) and (pointer: fine) {
  .plan-row button {
    min-height: 36px;
  }
}
.plan-controls > p {
  margin-top: 6px;
  font-size: 13px;
}
</style>
