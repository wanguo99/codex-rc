<script setup lang="ts">
import { computed, ref } from 'vue'
import type { GoalChange, SessionDetails } from '../domain/session'
import { formatDuration } from '../turnTiming'

type Change = GoalChange['change']
const props = defineProps<{
  goal: SessionDetails['goal']
  supported?: boolean
  writable: boolean
  busy: boolean
}>()
const change = defineModel<Change>('change')
const emit = defineEmits<{ confirm: [objective?: string] }>()
const objective = ref('')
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
  create: '确认后，Codex 可能立即开始工作并消耗额度。',
  edit: '新内容将替换原目标。如果目标已激活，Codex 可能立即执行并消耗额度。',
  pause: '暂停后 Codex 不再为此目标自动推进，当前轮仍可能继续。',
  resume: '恢复后，Codex 可能立即继续工作并消耗额度。',
  clear: '清除后会保留对话记录，当前轮仍可能继续。要再次使用此目标，需要重新创建。',
}
const editing = computed(() => change.value === 'create' || change.value === 'edit')
const canChange = computed(
  () => props.writable && props.supported && (!props.goal || props.goal.updatedAt != null),
)
const canConfirm = computed(
  () =>
    canChange.value &&
    !props.busy &&
    (!editing.value || (!!objective.value.trim() && objective.value.trim() !== props.goal?.objective)),
)
function stage(action: Change) {
  if (!canChange.value || props.busy) return
  expanded.value = false
  objective.value = props.goal?.objective ?? ''
  change.value = action
}
</script>

<template>
  <p v-if="!supported" class="muted">
    当前后台暂时无法提供目标信息。请刷新重试，或检查 Codex 是否支持任务目标。
  </p>
  <template v-else>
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
      <strong>示例 · 写清结果和验收条件</strong>
      <p class="task-sample">{{ example }}</p>
      <button v-if="canChange" type="button" class="primary" :disabled="busy" @click="stage('create')">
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
      <div v-if="canChange" class="task-line">
        <button class="outline" type="button" :disabled="busy" @click="stage('edit')">编辑目标</button>
        <button
          v-if="goal.status === 'active'"
          class="outline"
          type="button"
          :disabled="busy"
          @click="stage('pause')"
        >
          暂停目标
        </button>
        <button
          v-if="goal.status === 'paused'"
          class="primary"
          type="button"
          :disabled="busy"
          @click="stage('resume')"
        >
          恢复目标
        </button>
        <button class="outline stop" type="button" :disabled="busy" @click="stage('clear')">清除目标</button>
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
      <p class="caution">{{ explanations[change] }}</p>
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
form {
  display: grid;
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
