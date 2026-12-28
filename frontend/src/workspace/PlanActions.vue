<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'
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
const sending = ref(false)
const releasing = ref(false)
const settings = useTemplateRef('settings')
defineExpose({ pending: computed(() => sending.value || releasing.value || settings.value?.pending) })
const sent = ref(false)
const result = ref('')
const lifetime = new AbortController()
onBeforeUnmount(() => lifetime.abort())
const discussing = computed(() => props.thread.collaborationMode === 'plan')
const locked = computed(() => props.busy || sending.value || releasing.value || props.mode?.changing)
const request = computed(() => (locked.value || sent.value ? undefined : props.requestPlan))
const revision = computed(() =>
  discussing.value ? props.thread.proposalRevision : props.thread.planRevision,
)
const hint = computed(() => {
  if (sending.value) return discussing.value ? '正在发送方案请求' : '正在发送计划请求'
  if (sent.value) return '已发送，等待 Codex 回复'
  if (result.value) return result.value
  if (props.busy || props.mode?.changing || releasing.value) return ''
  if (discussing.value && props.thread.activeTurnId) return '本轮结束后可请求方案'
  if (!props.requestPlan) return '请核对会话模式、待办和权限'
  return ''
})
async function update() {
  const send = request.value
  if (!send) return
  result.value = ''
  sending.value = true
  const before = revision.value
  const plan = discussing.value
  const text = plan
    ? `请根据已讨论的需求和反馈${props.hasPlan ? '修订' : '生成'}方案，按阶段列出实施步骤和验收条件。只讨论，不执行任务或修改文件。`
    : '请按已确认的方案和实际进度调用 update_plan，每个阶段一项，按原顺序列出完整清单。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。' +
      (props.thread.activeTurnId
        ? '从当前进度继续，每完成一个阶段就更新完整清单。'
        : '只核对进度，不启动开发。') +
      '工具不可用时请说明并在对话中列出进度。'
  try {
    result.value = await send(props.scope, text, lifetime.signal, plan ? 'proposal' : 'steps')
    sent.value = !result.value && plan === discussing.value && before === revision.value
  } finally {
    sending.value = false
  }
}
// A peer switching mode can be the reason the send failed. Keep that error visible.
// A clarifying reply may also end the turn without publishing a new plan.
watch([discussing, revision], () => (sent.value = false))
watch(
  () => props.thread.activeTurnId,
  (turn) => {
    if (!turn) sent.value = false
  },
)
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
