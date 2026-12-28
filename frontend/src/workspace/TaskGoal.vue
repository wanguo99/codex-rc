<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { GOAL_LIMIT, goalContent, goalThreadIdle } from '../domain/composer'
import type { GoalChange, PlanProposal, SessionDetails, ThreadSummary } from '../domain/session'
import type { CommandRecord } from '../domain/operation'
import { formatDuration } from '../turnTiming'
import { TaskProposal } from '../features/tasks'

type Change = GoalChange['change']
const props = defineProps<{
  data: SessionDetails
  thread: ThreadSummary
  launch?: CommandRecord['goalStart']
  draft?: PlanProposal
  stale: boolean
  writable: boolean
  busy: boolean
  planMode: boolean
  startBlocked: string
}>()
const change = defineModel<Change>('change')
const goal = computed(() => props.data.goal)
const elapsed = ref(0)
// Only time can advance between native reports. Re-reading an unchanged
// snapshot must not keep resetting the clock to zero.
watch(
  [
    () => goal.value?.status,
    () => goal.value?.timeUsedSeconds,
    () => goal.value?.revision ?? goal.value?.objective,
  ],
  ([status, seconds], _, cleanup) => {
    elapsed.value = 0
    if (status !== 'active' || seconds == null) return
    const observed = Date.now()
    const timer = window.setInterval(() => {
      if (!document.hidden) elapsed.value = Math.max(0, Math.floor((Date.now() - observed) / 1000))
    }, 1000)
    cleanup(() => window.clearInterval(timer))
  },
  { immediate: true },
)
const usage = computed(() => {
  const { tokensUsed, tokenBudget, timeUsedSeconds } = goal.value ?? {}
  const rows = [
    ['已用 Token', tokensUsed?.toLocaleString()],
    ['Token 预算', tokenBudget?.toLocaleString()],
    ['累计用时', timeUsedSeconds == null ? null : formatDuration(timeUsedSeconds + elapsed.value)],
  ] as const
  return rows.filter(([, value]) => value != null)
})
const emit = defineEmits<{
  confirm: [objective?: string, creationMode?: GoalChange['creationMode'], replace?: boolean]
}>()
const objective = defineModel<string>('objective', { required: true })
const content = computed(() => goalContent(objective.value, props.data.attachmentSupported))
const attachmentNotice = `目标超过 ${GOAL_LIMIT} 个字符。确认后，全文将保存到目标设备的 Codex 附件目录，任务目标只引用该文件。`
const unavailable = computed(() => goal.value?.attachment === 'unavailable')
const expanded = ref(false)
const longGoal = computed(() => {
  const text = goal.value?.objective ?? ''
  return text.length > 100 || text.split('\n').length > 4
})
const example = '修复手机登录页。在 320 像素宽的屏幕上，输入框和登录按钮都要完整可见。'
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
  const options: Change[] = unavailable.value ? [] : ['edit']
  if (goal.value?.status === 'active') options.push('pause')
  if (goal.value?.status === 'paused' && !props.planMode && !unavailable.value) options.push('resume')
  return options.concat('clear')
})
const editing = computed(() => props.draft || change.value === 'create' || change.value === 'edit')
const choices = computed(() => props.data.creationModes && (props.draft || change.value === 'create'))
const launchBlock = computed(() => {
  const t = props.thread
  if (t.needsAttention || t.pendingCount || t.flags.length) return '请先处理待交互请求。'
  if (t.status !== 'idle' || t.activeTurnId) return '请等会话空闲后再开始。'
  if (!t.modeRevision) return '会话模式待核对，暂时只能创建暂停目标。'
  return ''
})
const execution = computed(() => {
  const t = props.thread
  if (t.needsAttention || t.pendingCount) return '会话正在等待你的处理。'
  if (t.status === 'active' && t.activeTurnId) return '会话正在执行。可在工作计划中查看阶段进度。'
  if (props.launch === 'observed') return '已收到新一轮启动事件。请在对话中查看执行结果。'
  if (props.launch === 'sent') return '已发送一次启动消息，请在对话中查看执行情况。'
  if (props.launch === 'unknown') return '启动消息结果待核对，请先查看操作记录，避免重复发送。'
  if (props.launch === 'skipped') return '未能确认仍可启动，已停止补发。请核对对话和目标状态。'
  return t.status === 'idle' ? '当前会话空闲，尚未确认目标正在执行。' : '正在核对会话执行状态。'
})
const canChange = computed(
  () => props.writable && props.data.hasGoals && (!goal.value || goal.value.updatedAt != null),
)
const canRedraft = computed(
  () =>
    goal.value?.status === 'active' &&
    !!goal.value.revision &&
    !unavailable.value &&
    props.launch !== 'unknown' &&
    goalThreadIdle(props.thread),
)
// Keep the intent the user chose even if a turn starts during editing.
const replacing = ref(false)
const canConfirm = computed(
  () =>
    canChange.value &&
    !props.busy &&
    !props.stale &&
    (!replacing.value || (canRedraft.value && objective.value !== goal.value?.objective)) &&
    !(props.draft && (goal.value || props.startBlocked)) &&
    !(unavailable.value && (editing.value || change.value === 'resume')) &&
    !(props.planMode && (change.value === 'create' || change.value === 'resume')) &&
    (!editing.value || (content.value.valid && content.value.text !== goal.value?.objective)),
)
function stage(action: Change) {
  if (!canChange.value || props.busy || props.stale) return
  expanded.value = false
  replacing.value = action === 'edit' && canRedraft.value
  objective.value = action === 'edit' && !unavailable.value ? (goal.value?.objective ?? '') : ''
  change.value = action
}
function confirmChange() {
  if (choices.value || !canConfirm.value) return
  emit('confirm', editing.value ? content.value.text : undefined, undefined, replacing.value)
}
</script>

<template>
  <p v-if="!data.hasGoals" class="muted">
    当前后台暂时无法提供目标信息。请刷新重试，或检查 Codex 是否支持任务目标。
  </p>
  <template v-else>
    <section v-if="draft" class="task-card">
      <strong>根据工作计划创建目标</strong>
      <p>请核对范围和验收条件。可直接修改下方的目标内容。</p>
      <details>
        <summary tabindex="0">查看方案原文</summary>
        <p class="task-text" dir="auto">{{ draft.text }}</p>
      </details>
    </section>
    <template v-else>
      <p v-if="planMode && (!goal || (goal.status === 'paused' && !unavailable))" class="muted">
        {{
          goal
            ? '退出 Plan 模式后可恢复目标。'
            : '当前处于 Plan 模式。可从工作计划核对方案并创建目标，或退出 Plan 模式后手动创建。'
        }}
      </p>
      <section v-if="goal && !editing" class="task-card">
        <div class="task-line">
          <strong>{{ goal.attachment === 'file' ? '预期结果 · 附件全文' : '预期结果' }}</strong>
          <span class="task-status">{{ statuses[goal.status ?? ''] ?? goal.status ?? '状态未知' }}</span>
        </div>
        <p v-if="unavailable" class="caution" role="status">
          目标附件暂时无法读取，请刷新重试。读取成功后才能编辑或恢复目标。
        </p>
        <p v-else class="task-text" dir="auto" :class="{ clipped: longGoal && !expanded }">
          {{ goal.objective }}
        </p>
        <button
          v-if="longGoal && !unavailable"
          type="button"
          class="outline"
          :aria-expanded="expanded"
          @click="expanded = !expanded"
        >
          {{ expanded ? '收起目标' : '展开完整目标' }}
        </button>
        <p v-if="goal.status === 'active'" class="muted" role="status">{{ execution }}</p>
        <p v-if="goal.status === 'paused' && !unavailable" class="muted">
          目标已暂停。恢复后，Codex 可以继续推进。
        </p>
      </section>
      <template v-if="!change && !goal">
        <section class="task-card">
          <strong>希望 Codex 达成什么结果？</strong>
          <p>目标跨轮次生效。会话空闲时，Codex 可自动继续，直到完成或遇到阻碍。</p>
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
        <dl v-if="usage.length">
          <div v-for="[label, value] in usage" :key="label">
            <dt>{{ label }}</dt>
            <dd>{{ value }}</dd>
          </div>
        </dl>
        <small v-if="usage.length" class="muted">
          <template v-if="goal.status === 'active' && goal.tokensUsed === 0">
            Codex 当前报告此目标已用 0 Token。
          </template>
          <template v-else-if="goal.tokensUsed != null || goal.tokenBudget != null">
            Token 仅反映用量，完成状态由 Codex 报告。
          </template>
          <template v-if="goal.status === 'active' && goal.timeUsedSeconds != null">
            用时在本地递增，收到 Codex 新统计后校准。
          </template>
        </small>
        <TaskProposal v-if="data.adoptedProposal" :proposal="data.adoptedProposal" title="开工时的方案" />
        <div v-if="canChange" class="task-line">
          <button
            v-for="action in actions"
            :key="action"
            :class="action === 'resume' ? 'primary' : action === 'clear' ? 'outline stop' : 'outline'"
            type="button"
            :disabled="busy || stale"
            @click="stage(action)"
          >
            {{ action === 'edit' && canRedraft ? '重新制定目标' : labels[action] }}
          </button>
        </div>
      </template>
      <p v-if="!canChange" class="muted">
        {{ goal && goal.updatedAt == null ? '无法核对目标版本，仅可查看。' : '当前连接只可查看目标。' }}
      </p>
    </template>
    <form v-if="change || draft" @submit.prevent="confirmChange">
      <template v-if="editing">
        <div class="task-line">
          <strong>{{ replacing ? '重新制定目标' : change ? labels[change] : '目标内容' }}</strong>
          <button
            v-if="replacing && goal"
            type="button"
            class="outline"
            :disabled="busy || objective === goal.objective"
            @click="objective = goal.objective"
          >
            还原原文
          </button>
          <button
            v-else-if="!draft"
            type="button"
            class="outline"
            :disabled="busy || !!objective"
            @click="objective = example"
          >
            填入示例
          </button>
        </div>
        <template v-if="replacing && goal">
          <p class="muted">已带入原文，修改并确认后生效。</p>
          <details class="original-goal">
            <summary>查看原目标</summary>
            <p class="task-text" dir="auto">{{ goal.objective }}</p>
          </details>
        </template>
        <p v-else-if="!draft" class="muted">说明要解决的问题，以及怎样才算完成。</p>
        <textarea
          v-model="objective"
          aria-label="目标内容"
          required
          :aria-invalid="!!content.excess"
          :rows="draft || replacing ? 6 : 5"
          placeholder="写下预期结果和验收条件…"
          :disabled="busy"
        />
        <small class="muted">{{ content.length }} / {{ content.limit }}</small>
        <p v-if="content.excess" role="alert" class="error">{{ content.error }}输入内容已保留。</p>
        <p v-else-if="content.useAttachment" role="status" class="muted">{{ attachmentNotice }}</p>
      </template>
      <strong v-else-if="change">确认{{ labels[change] }}？</strong>
      <template v-if="choices">
        <!-- A pending goal temporarily locks mode changes. The parent shows its progress. -->
        <template v-if="!busy">
          <p v-if="draft && startBlocked" role="status" class="caution">{{ startBlocked }}</p>
          <p v-else-if="stale" role="status" class="caution">目标已变化，请核对后再提交。</p>
          <p v-else-if="launchBlock" role="status" class="caution">{{ launchBlock }}</p>
        </template>
        <p class="muted">
          {{ draft && planMode ? '两种方式都会退出 Plan 模式。' : '' }}选择「仅创建目标」会保存为暂停状态。
        </p>
        <p class="muted">
          开始执行会消耗额度。若 2 秒后仍未开工，RC 会核对会话是否空闲，确认后只发一次启动消息。
        </p>
        <div class="task-line goal-choices">
          <button
            type="button"
            class="outline"
            :disabled="!canConfirm"
            @click="emit('confirm', content.text, 'paused')"
          >
            仅创建目标
          </button>
          <button
            type="button"
            class="primary"
            :disabled="!canConfirm || !!launchBlock"
            @click="emit('confirm', content.text, 'start')"
          >
            创建并开始
          </button>
        </div>
        <button v-if="!draft" type="button" class="outline" :disabled="busy" @click="change = undefined">
          取消
        </button>
      </template>
      <template v-else-if="draft">
        <p v-if="!busy && startBlocked" role="status" class="caution">{{ startBlocked }}</p>
        <p v-else-if="!busy" class="caution">
          {{ planMode ? '确认后将退出 Plan 模式并创建目标。' : '确认后将创建目标。' }}Codex
          可能立即开始工作并消耗额度。
        </p>
        <button type="submit" class="primary" :disabled="!canConfirm">按计划创建目标并开始</button>
      </template>
      <template v-else-if="change">
        <p v-if="stale" role="status" class="caution">目标已变化，请保留需要的内容，取消后核对最新目标。</p>
        <p v-else-if="replacing && !canRedraft" class="caution" role="status">
          会话状态已变化，草稿已保留。请在空闲时核对。
        </p>
        <p v-else-if="replacing" class="caution">替换后可能立即开工并消耗额度。</p>
        <p v-else class="caution">{{ explanations[change] }}</p>
        <div class="task-line">
          <button type="button" class="outline" :disabled="busy" @click="change = undefined">取消</button>
          <button
            type="submit"
            :class="change === 'clear' ? 'outline stop' : 'primary'"
            :disabled="!canConfirm"
          >
            {{ replacing ? '确认替换目标' : '确认' + labels[change] }}
          </button>
        </div>
      </template>
    </form>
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
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
}
form .task-line button {
  flex: initial;
}
.original-goal p {
  max-height: min(26dvh, 180px);
  overflow-y: auto;
  user-select: text;
}
@media (max-height: 640px) {
  .original-goal + textarea {
    height: clamp(96px, 20dvh, 128px);
  }
}
form .goal-choices button {
  flex: 1 1 6em;
  min-height: 44px;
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
</style>
