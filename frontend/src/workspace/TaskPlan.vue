<script setup lang="ts">
import { computed, ref } from 'vue'
import type { PlanStageOrder, StageSort } from '../appearance'
import { copyText } from '../clipboard'
import TaskProposal from './TaskProposal.vue'
import type { SessionDetails, ThreadSummary } from '../domain/session'

const props = defineProps<{
  data: SessionDetails
  thread: ThreadSummary
  sort: StageSort
  expansion: Map<string, boolean>
}>()
const emit = defineEmits<{ discuss: [] }>()
// Restore the native details before the parent restores the reading position.
// TaskProposal forwards the toggle listener to its root details element.
function disclosure(role: string, id: string | null | undefined, initial = false) {
  const key = role + ':' + id
  if (!id) return { key, open: initial }
  return {
    key,
    open: props.expansion.get(key) ?? initial,
    onToggle(event: Event) {
      const open = (event.currentTarget as HTMLDetailsElement).open
      if (open !== initial || props.expansion.has(key)) props.expansion.set(key, open)
    },
  }
}
// A turn change can arrive before its detail read. Do not credit the old
// list's completion count to the new turn, even briefly.
const steps = computed(() => {
  const { plan } = props.data
  const id = props.thread.activeTurnId
  return props.thread.attached && plan && (!id || id === plan.turnId) ? plan.steps : []
})
const active = computed(() =>
  props.thread.status === 'active' && props.thread.activeTurnId
    ? steps.value.findIndex((step) => step.status === 'inProgress')
    : -1,
)
// Keep native indices for numbering and the current step in either list.
function rank({ status }: { status: string }) {
  return status === 'inProgress' ? 0 : status === 'completed' ? 2 : 1
}
function ordered(items: NonNullable<SessionDetails['plan']>['steps']) {
  const rows = items.map((step, index) => ({ ...step, index }))
  if (props.sort.value === 'unfinished') return rows.sort((a, b) => rank(a) - rank(b))
  return props.sort.value === 'forward' ? rows : rows.reverse()
}
const lists = computed(() =>
  [
    {
      label: '全部阶段',
      current: active.value,
      items: ordered(steps.value),
      turnId: props.data.plan?.turnId,
    },
    {
      label: '上次阶段',
      items: ordered(props.data.lastPlan?.steps ?? []),
      turnId: props.data.lastPlan?.turnId,
    },
  ].filter((list) => list.items.length),
)
// A restored list is readable immediately but never grants live turn capabilities.
const restored = computed(() => !props.data.plan?.steps.length && !!props.data.lastPlan?.steps.length)
const overview = computed(() => (restored.value ? props.data.lastPlan!.steps : steps.value))
const previous = computed(() =>
  restored.value ? overview.value.findIndex((row) => row.status === 'inProgress') : -1,
)
const detail = computed(() => (restored.value ? previous.value : active.value))
const done = computed(() => overview.value.filter((step) => step.status === 'completed').length)
function confirmedAt(ms?: number | null) {
  if (!ms || !Number.isSafeInteger(ms) || ms <= 0 || ms > 8640000000000000) return ''
  return new Date(ms).toLocaleString('zh-CN', { hour12: false })
}
const currentTime = computed(() => confirmedAt(props.data.planConfirmedAt))
const historyTime = computed(() => confirmedAt(props.data.lastPlanConfirmedAt))
const statuses: Record<string, string> = { completed: '已完成', inProgress: '上次进行中', pending: '待开始' }
const pending = computed(() => props.data.proposalPending || props.thread.proposalPending)
const proposal = computed(() => {
  const { proposal, adoptedProposal } = props.data
  return proposal?.revision && proposal.revision === adoptedProposal?.revision ? null : proposal
})
const canPreview = computed(
  () =>
    !pending.value &&
    !!proposal.value?.text.trim() &&
    !proposal.value.truncated &&
    !!proposal.value.revision &&
    proposal.value.revision === props.thread.proposalRevision,
)
const example = '请按阶段列出计划和验收条件，等我确认后再实施。'
const notice = ref('')
async function copyExample() {
  notice.value = (await copyText(example)) ? '已复制，请回到对话粘贴。' : '请长按示例复制。'
}
</script>

<template>
  <slot
    v-if="thread.attached"
    :preview="canPreview && proposal ? proposal : undefined"
    :hasPlan="!!(lists.length || proposal || data.adoptedProposal)"
    :receivedSteps="!!steps.length"
  />
  <div v-if="overview.length" class="task-card plan-overview" role="status">
    <div class="task-line">
      <strong>{{
        restored
          ? previous >= 0
            ? '上次进行到阶段 ' + (previous + 1)
            : '上次进度'
          : active >= 0
            ? '当前阶段 ' + (active + 1)
            : done === overview.length
              ? '全部阶段已完成'
              : '阶段进度'
      }}</strong>
      <span class="task-status">已完成 {{ done }} / {{ overview.length }}</span>
    </div>
    <details
      v-if="detail >= 0"
      :key="(restored ? data.lastPlan : data.plan)?.turnId + ':' + detail"
      class="plan-excerpt"
    >
      <summary title="展开或收起阶段详情">
        <span class="task-text" dir="auto">{{ overview[detail].step }}</span>
      </summary>
    </details>
    <div class="plan-meter">
      <progress
        :aria-label="restored ? '上次已完成阶段' : '已完成阶段'"
        :value="done"
        :max="overview.length"
      />
      <span>{{ Math.floor((done * 100) / overview.length) }}%</span>
    </div>
    <p v-if="!restored && currentTime" class="muted">最后更新 {{ currentTime }}</p>
  </div>
  <p v-else-if="!thread.attached && !data.lastPlan?.steps.length" class="muted">暂无已保存的阶段记录。</p>
  <p v-else-if="thread.attached && (data.adoptedProposal || data.lastPlan?.steps.length)" class="muted">
    尚未收到本轮阶段进度。
  </p>
  <div v-for="(list, i) in lists" :key="list.label" class="plan-steps">
    <details v-bind="disclosure(list.current == null ? 'past' : 'current', list.turnId, i === 0)">
      <summary tabindex="0">
        <span>{{ list.label }}</span>
        <span v-if="list.current == null && historyTime" class="history-time muted"
          >历史 · 上次确认 {{ historyTime }}</span
        >
      </summary>
      <ol :aria-label="list.current == null ? list.label : '本轮阶段'">
        <li
          v-for="step in list.items"
          :key="step.index"
          :value="step.index + 1"
          :class="{ done: step.status === 'completed' }"
          :aria-current="step.index === list.current ? 'step' : undefined"
        >
          <span aria-hidden="true">{{ step.status === 'completed' ? '✓' : '' }}</span>
          <details
            v-bind="disclosure((list.current == null ? 'past-' : 'step-') + step.index, list.turnId, true)"
          >
            <summary>
              <strong>阶段 {{ step.index + 1 }}</strong>
              <small>{{ step.index === list.current ? '进行中' : (statuses[step.status] ?? '未知') }}</small>
            </summary>
            <p class="task-text" dir="auto">{{ step.step }}</p>
          </details>
        </li>
      </ol>
    </details>
    <select
      v-if="i === 0"
      class="outline"
      aria-label="计划阶段顺序"
      title="阶段排序方式"
      :value="sort.value"
      :disabled="!sort.change"
      @change="sort.change?.(($event.target as HTMLSelectElement).value as PlanStageOrder)"
    >
      <option value="reverse">倒序</option>
      <option value="forward">正序</option>
      <option value="unfinished">未完成优先</option>
    </select>
  </div>
  <template v-if="thread.attached">
    <p v-if="pending" role="status">Codex 正在整理新方案…</p>
    <TaskProposal
      v-if="proposal"
      :proposal="proposal"
      :title="pending ? '上次方案' : '最新方案'"
      v-bind="disclosure('proposal', proposal.revision, !steps.length)"
    >
      <p v-if="!pending && !canPreview" class="muted">方案版本待核对，请刷新后再设置目标。</p>
    </TaskProposal>
    <TaskProposal
      v-if="data.adoptedProposal"
      :proposal="data.adoptedProposal"
      title="开工时的方案"
      v-bind="disclosure('adopted', data.adoptedProposal.revision)"
    />
    <template v-if="!lists.length && !proposal && !data.adoptedProposal && !pending">
      <strong>还没有方案</strong>
      <p class="task-sample">{{ example }}</p>
      <button type="button" class="outline" @click="copyExample">复制计划示例</button>
      <p class="muted" role="status">{{ notice || '复制会保留草稿。' }}</p>
    </template>
    <button type="button" class="outline" @click="emit('discuss')">继续讨论</button>
  </template>
</template>
<style>
.plan-window .progress-body .plan-overview {
  padding: 8px 10px;
  gap: 3px;
  font-size: 13px;
  line-height: 1.4;
  grid-template-columns: minmax(0, 1fr);
}
.plan-overview .plan-excerpt summary {
  display: flex;
  gap: 5px;
  align-items: baseline;
  font-weight: 400;
  line-height: 1.5;
}
.plan-excerpt summary::before {
  content: '▸';
}
.plan-excerpt[open] summary::before {
  content: '▾';
}
.plan-excerpt:not([open]) .task-text {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.plan-overview .muted {
  font-size: 12px;
}
.plan-steps li summary {
  line-height: 32px;
  list-style: none;
  display: flex;
  align-items: center;
  gap: 6px;
}
.plan-steps li summary::before {
  content: '▸';
}
.plan-steps li details[open] summary::before {
  content: '▾';
}
.plan-steps li summary small {
  margin-left: auto;
  line-height: 18px;
}
.plan-meter {
  display: flex;
  align-items: center;
  gap: 12px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.plan-steps .history-time {
  display: block;
  font-size: 13px;
  font-weight: 400;
}
.plan-steps {
  position: relative;
}
.plan-steps select {
  position: absolute;
  top: 0;
  right: 0;
  height: 44px;
  max-width: calc(100% - 6em);
  font-size: 14px;
  cursor: pointer;
}
.plan-meter progress {
  min-width: 0;
  flex: 1;
  height: 10px;
  accent-color: var(--success);
}
.plan-steps ol {
  margin: 6px 0 0;
  padding: 0;
}
.plan-steps li {
  --stage: var(--muted);
  --tint: var(--surface-soft);
  position: relative;
  display: grid;
  grid-template-columns: 20px minmax(0, 1fr);
  align-items: start;
  gap: 10px;
  padding: 0 2px 16px;
  color: var(--stage);
}
.plan-steps li:not(:last-child)::before {
  content: '';
  position: absolute;
  inset: 31px auto 2px 11px;
  border-left: 2px solid var(--border);
}
.plan-steps li span {
  margin-top: 6px;
  height: 20px;
  border: 2px solid;
  border-radius: 50%;
  text-align: center;
  line-height: 16px;
  font-weight: bold;
}
.plan-steps li p {
  color: var(--text);
}
.plan-steps small {
  background: var(--tint);
  padding: 2px 9px;
  border-radius: 12px;
  font-size: 13px;
}
.plan-steps .done {
  --stage: var(--success);
  --tint: var(--success-bg);
}
.plan-steps [aria-current] {
  --stage: var(--chat-link);
  font-weight: 650;
}
.plan-steps [aria-current] span {
  box-shadow: inset 0 0 0 3px var(--dialog-bg);
}
.plan-steps .done span,
.plan-steps [aria-current] span {
  background: var(--stage);
  border-color: var(--stage);
  color: var(--dialog-bg);
}
</style>
