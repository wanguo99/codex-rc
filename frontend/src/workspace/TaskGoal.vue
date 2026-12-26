<script setup lang="ts">
import { computed, ref } from 'vue'
import type { GoalChange, PlanProposal, SessionDetails } from '../domain/session'
import { formatDuration } from '../turnTiming'
import TaskProposal from './TaskProposal.vue'

type Change = GoalChange['change']
const props = defineProps<{
  goal: SessionDetails['goal']
  adoptedProposal?: PlanProposal | null
  stale: boolean
  supported?: boolean
  writable: boolean
  busy: boolean
  planMode: boolean
  startBlocked: string
}>()
const change = defineModel<Change>('change')
const draft = defineModel<{ source: PlanProposal; objective: string }>('draft')
const emit = defineEmits<{ confirm: [objective?: string] }>()
const objective = ref('')
const draftLength = computed(() => Array.from(draft.value?.objective ?? '').length)
const canStart = computed(
  () =>
    !props.busy &&
    !props.startBlocked &&
    props.supported &&
    !props.goal &&
    props.writable &&
    !!draft.value?.objective.trim() &&
    draftLength.value <= 4000,
)
const expanded = ref(false)
const longGoal = computed(() => {
  const text = props.goal?.objective ?? ''
  return text.length > 100 || text.split('\n').length > 4
})
const example = '修复登录页在手机上的排版。屏幕宽度为 320 像素时，输入框和登录按钮都要完整可见。'
const statuses: Record<string, string> = {
  active: '已激活',
  paused: '已暂停',
  blocked: '受阻',
  complete: '已完成',
  usageLimited: '用量受限',
  budgetLimited: '预算受限',
}
const labels: Record<Change, string> = {
  create: '创建目标',
  edit: '编辑目标',
  pause: '暂停目标',
  resume: '恢复目标',
  clear: '清除目标',
}
const explanations: Record<Change, string> = {
  create: '确认后，Codex 可能立即执行并消耗额度。',
  edit: '将替换原目标。已激活的目标可能立即执行并消耗额度。',
  pause: '暂停后 Codex 不再为此目标自动推进，当前轮仍可能继续。',
  resume: '恢复后，Codex 可能立即继续工作并消耗额度。',
  clear: '清除后保留对话记录，当前轮仍可能继续。再次使用需重新创建。',
}
const actions = computed(() => {
  const options: Change[] = ['edit']
  if (props.goal?.status === 'active') options.push('pause')
  if (props.goal?.status === 'paused' && !props.planMode) options.push('resume')
  return options.concat('clear')
})
const editing = computed(() => change.value === 'create' || change.value === 'edit')
const canChange = computed(
  () => props.writable && props.supported && (!props.goal || props.goal.updatedAt != null),
)
const canConfirm = computed(
  () =>
    canChange.value &&
    !props.busy &&
    !props.stale &&
    !(props.planMode && (change.value === 'create' || change.value === 'resume')) &&
    (!editing.value || (!!objective.value.trim() && objective.value.trim() !== props.goal?.objective)),
)
function stage(action: Change) {
  if (!canChange.value || props.busy || props.stale) return
  expanded.value = false
  objective.value = props.goal?.objective ?? ''
  change.value = action
}
</script>

<template>
  <p v-if="!supported" class="muted">
    当前后台暂时无法提供目标信息。请刷新重试，或检查 Codex 是否支持任务目标。
  </p>
  <section v-else-if="draft && !goal" class="goal-preview">
    <div class="task-card">
      <strong>根据工作计划创建目标</strong>
      <p>请核对范围和验收条件。确认时只提交下方的目标内容。</p>
      <details>
        <summary tabindex="0">查看方案原文</summary>
        <p class="task-text" dir="auto">{{ draft.source.text }}</p>
      </details>
    </div>
    <div class="task-line">
      <strong>目标内容</strong>
      <span class="muted">{{ draftLength }} / 4000</span>
    </div>
    <textarea
      v-model="draft.objective"
      aria-label="目标内容"
      :aria-invalid="draftLength > 4000"
      rows="6"
      :disabled="busy"
    />
    <p v-if="draftLength > 4000" role="alert" class="error">请将目标精简到 4000 字以内，原文已完整保留。</p>
    <p v-if="!busy && startBlocked" role="status" class="caution">{{ startBlocked }}</p>
    <p v-else-if="!busy" class="caution">
      {{ planMode ? '确认后将退出 Plan 模式并创建目标。' : '确认后将创建目标。' }}Codex
      可能立即开始工作并消耗额度。
    </p>
    <button
      type="button"
      class="primary"
      :disabled="!canStart"
      @click="canStart && emit('confirm', draft.objective.trim())"
    >
      按计划创建目标并开始
    </button>
  </section>
  <template v-else>
    <p v-if="planMode && (!goal || goal.status === 'paused')" class="muted">
      {{
        goal
          ? '退出 Plan 模式后可恢复目标。'
          : '当前处于 Plan 模式。可从工作计划核对方案并创建目标，或退出 Plan 模式后手动创建。'
      }}
    </p>
    <section v-if="goal && !editing" class="task-card">
      <div class="task-line">
        <strong>预期结果</strong>
        <span class="task-status">{{ statuses[goal.status ?? ''] ?? goal.status ?? '状态未知' }}</span>
      </div>
      <p class="task-text" dir="auto" :class="{ clipped: longGoal && !expanded }">{{ goal.objective }}</p>
      <button
        v-if="longGoal"
        type="button"
        class="outline"
        :aria-expanded="expanded"
        @click="expanded = !expanded"
      >
        {{ expanded ? '收起目标' : '展开完整目标' }}
      </button>
      <p v-if="goal.status === 'active'" class="muted">会话空闲时，Codex 可自动继续推进此目标。</p>
      <p v-if="goal.status === 'paused'" class="muted">目标已暂停。恢复后，Codex 可以继续推进。</p>
    </section>
    <template v-if="!change && !goal">
      <section class="task-card">
        <strong>希望 Codex 达成什么结果？</strong>
        <p>设定一个跨轮次的目标。激活后，Codex 可以在会话空闲时自动继续，直到完成或遇到阻碍。</p>
      </section>
      <template v-if="!planMode">
        <strong>示例 · 写清结果和验收条件</strong>
        <p class="task-sample">{{ example }}</p>
      </template>
      <button
        v-if="canChange && !planMode"
        type="button"
        class="primary"
        :disabled="busy || stale"
        @click="stage('create')"
      >
        创建目标
      </button>
    </template>
    <template v-if="!change && goal">
      <template v-if="goal.tokensUsed != null || goal.tokenBudget != null || goal.timeUsedSeconds != null">
        <dl>
          <div v-if="goal.tokensUsed != null">
            <dt>已用 Token</dt>
            <dd>{{ goal.tokensUsed.toLocaleString() }}</dd>
          </div>
          <div v-if="goal.tokenBudget != null">
            <dt>Token 预算</dt>
            <dd>{{ goal.tokenBudget.toLocaleString() }}</dd>
          </div>
          <div v-if="goal.timeUsedSeconds != null">
            <dt>累计用时</dt>
            <dd>{{ formatDuration(goal.timeUsedSeconds) }}</dd>
          </div>
        </dl>
        <small v-if="goal.tokensUsed != null || goal.tokenBudget != null" class="muted"
          >Token 仅反映用量，完成状态由 Codex 报告。</small
        >
      </template>
      <TaskProposal v-if="adoptedProposal" :proposal="adoptedProposal" title="开工时的方案" />
      <div v-if="canChange" class="task-line">
        <button
          v-for="action in actions"
          :key="action"
          :class="action === 'resume' ? 'primary' : action === 'clear' ? 'outline stop' : 'outline'"
          type="button"
          :disabled="busy || stale"
          @click="stage(action)"
        >
          {{ labels[action] }}
        </button>
      </div>
    </template>
    <form
      v-if="change"
      @submit.prevent="canConfirm && emit('confirm', editing ? objective.trim() : undefined)"
    >
      <template v-if="editing">
        <div class="task-line">
          <strong>{{ labels[change] }}</strong>
          <button type="button" class="outline" :disabled="busy || !!objective" @click="objective = example">
            填入示例
          </button>
        </div>
        <p class="muted">说明要解决的问题，以及怎样才算完成。</p>
        <textarea
          v-model="objective"
          aria-label="目标内容"
          required
          maxlength="4000"
          rows="5"
          placeholder="写下预期结果和验收条件…"
          :disabled="busy"
        />
      </template>
      <strong v-else>确认{{ labels[change] }}？</strong>
      <p v-if="stale" role="status" class="caution">目标已变化，请保留需要的内容，取消后核对最新目标。</p>
      <p v-else class="caution">{{ explanations[change] }}</p>
      <div class="task-line">
        <button type="button" class="outline" :disabled="busy" @click="change = undefined">取消</button>
        <button
          type="submit"
          :class="change === 'clear' ? 'outline stop' : 'primary'"
          :disabled="!canConfirm"
        >
          确认{{ labels[change] }}
        </button>
      </div>
    </form>
    <p v-if="!canChange" class="muted">
      {{ goal && goal.updatedAt == null ? '无法核对目标版本，仅可查看。' : '当前连接只可查看目标。' }}
    </p>
  </template>
</template>

<style scoped>
dl {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin: 0;
}
dl div,
.task-line button {
  flex: auto;
}
dt {
  color: var(--muted);
  font-size: 12px;
}
dd {
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  margin: 3px 0 0;
}
form,
.goal-preview {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
}
form .task-line button {
  flex: initial;
}
textarea {
  padding: 10px;
  width: 100%;
  font-size: 16px;
  resize: vertical;
}
.caution {
  color: var(--warning);
  background: var(--warning-bg);
  padding: 10px;
  border-radius: 8px;
}
.task-line .stop {
  color: var(--danger);
  border-color: var(--danger-border);
}
.clipped {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 4;
  overflow: hidden;
}
</style>
