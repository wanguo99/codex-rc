<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useTemplateRef, watch } from 'vue'
import type { TaskContext } from './TaskProgress.vue'
import type { PlanProposal, SessionDetails, ThreadSummary } from '../domain/session'
import PlanToolSettings from './PlanToolSettings.vue'

const props = defineProps<
  Pick<TaskContext, 'scope' | 'environment' | 'requestPlan' | 'mode'> & {
    thread: ThreadSummary
    data: SessionDetails
    preview?: PlanProposal
    hasPlan: boolean
    receivedSteps: boolean
    busy: boolean
    writable: boolean
  }
>()
const emit = defineEmits<{ goal: [proposal?: PlanProposal]; recheck: [] }>()
const sending = ref(false)
const releasing = ref(false)
const settings = useTemplateRef('settings')
defineExpose({ pending: computed(() => sending.value || releasing.value || settings.value?.pending) })
const proposalSent = ref(false)
const check = ref<{
  before?: string | null
  turn: string | null
  input?: string | null
  reply?: string | null
  previous: SessionDetails['plan']
  reason?: string
}>()
const result = ref('')
const lifetime = new AbortController()
onBeforeUnmount(() => lifetime.abort())
const discussing = computed(() => props.thread.collaborationMode === 'plan')
const locked = computed(() => props.busy || sending.value || releasing.value || props.mode?.changing)
// Neither a changed proposal nor moving steps to history confirms a checklist.
// The native notification can precede the reply to the message request.
const report = computed(() => {
  const attempt = check.value
  const { planReportId, planIssue, plan } = props.data
  if (!attempt || !planReportId || planReportId === attempt.before) return ''
  if (planIssue) return planIssue
  if (!plan || (attempt.turn && attempt.turn !== plan.turnId)) return ''
  const previous = attempt.previous?.steps
  const same =
    previous?.length === plan.steps.length &&
    previous.every((item, i) => item.step === plan.steps[i].step && item.status === plan.steps[i].status)
  return same ? '已收到本轮清单，阶段和进度未变。' : '已收到本轮清单。'
})
const waiting = computed(() => !!check.value && !check.value.reason && !report.value)
const request = computed(() =>
  locked.value || proposalSent.value || waiting.value ? undefined : props.requestPlan,
)
const hint = computed(() => {
  if (sending.value) return discussing.value ? '正在发送方案请求' : '正在发送计划请求'
  if (result.value) return result.value
  if (proposalSent.value) return '已发送，等待 Codex 回复'
  if (!discussing.value) {
    if (waiting.value) return '已发送，等待 Codex 上报阶段清单。'
    if (props.data.planIssue) return '计划未更新。' + props.data.planIssue
    if (report.value) return report.value
    if (check.value?.reason) return check.value.reason
  }
  if (locked.value) return ''
  if (discussing.value && props.thread.activeTurnId) return '本轮结束后可请求方案'
  if (!props.requestPlan) return '请核对会话模式、待办和权限'
  return ''
})
async function update(regenerate = false) {
  const send = request.value
  if (!send) return
  const plan = discussing.value
  if (regenerate && (plan || !window.confirm('向 Codex 发消息重新划分阶段？收到有效清单前会保留原进度。')))
    return
  result.value = ''
  sending.value = true
  const { thread, data } = props
  const before = thread.proposalRevision
  if (!plan)
    check.value = {
      before: data.planReportId,
      turn: thread.activeTurnId,
      input: props.mode?.snapshot?.inputVersion,
      reply: thread.lastAgentVersion,
      previous: data.plan ?? data.lastPlan,
    }
  const text = plan
    ? `请根据已讨论的需求和反馈${props.hasPlan ? '修订' : '生成'}方案，按阶段列出实施步骤和验收条件。只讨论，不执行任务或修改文件。`
    : (regenerate
        ? '请按已确认的需求、方案和实际进度重新生成计划，可重新划分阶段。'
        : '请按已确认的方案和实际进度核对计划，保持阶段原顺序。') +
      '请调用 update_plan，每个阶段一项，一次上报完整清单，即使进度未变也请重新上报。已完成的保留并标为 completed，当前阶段为 in_progress，其余为 pending。保留 Goal，不重复执行。' +
      (thread.activeTurnId ? '从当前进度继续，每完成一个阶段就更新完整清单。' : '只核对进度，不启动开发。') +
      '工具不可用时请说明并在对话中列出进度。'
  try {
    result.value = await send(props.scope, text, lifetime.signal, plan ? 'proposal' : 'steps')
    if (result.value) check.value = undefined
    proposalSent.value = !result.value && plan && discussing.value && before === props.thread.proposalRevision
  } finally {
    sending.value = false
  }
}
watch([discussing, () => props.thread.proposalRevision], () => (proposalSent.value = false))
// After a send the visible row may temporarily fall back to a stale catalog.
// Only the verified control can bind or finish a turn. A short clarification
// can start and finish while the message receipt is still in flight.
watch([() => props.mode?.snapshot, sending, () => props.busy], ([control, posting, reading]) => {
  const attempt = check.value
  if (posting || !control?.permitted || !control.thread.attached) return
  const { activeTurnId: turn, status, lastAgentVersion: reply } = control.thread
  if (!turn && status === 'idle') proposalSent.value = false
  if (!attempt) return
  if (discussing.value || (turn && attempt.turn && attempt.turn !== turn)) {
    check.value = undefined
  } else if (turn) {
    attempt.turn = turn
  } else if (
    !reading &&
    waiting.value &&
    status === 'idle' &&
    (attempt.turn ||
      (control.inputVersion &&
        attempt.input &&
        control.inputVersion !== attempt.input &&
        reply &&
        reply !== attempt.reply))
  ) {
    attempt.reason = '本轮已结束，未收到新的阶段清单。请检查计划工具设置。'
    emit('recheck')
  }
})
watch(
  () => waiting.value && !sending.value,
  (pending, _, cleanup) => {
    if (!pending) return
    const timer = window.setTimeout(() => {
      if (!check.value) return
      check.value.reason = '已等待 60 秒，尚未收到新清单。可刷新核对或检查计划工具设置。'
      if (!props.busy) emit('recheck')
    }, 60000)
    cleanup(() => window.clearTimeout(timer))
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
      @click="update(true)"
    >
      重新生成计划
    </button>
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
.plan-controls .regenerate {
  float: right;
  background: transparent;
  border: none;
  color: var(--chat-link);
  padding: 0 4px;
  font-size: 13px;
}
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
