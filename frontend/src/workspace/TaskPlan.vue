<script setup lang="ts">
import { computed, ref } from 'vue'
import { copyText } from '../clipboard'
import TaskProposal from './TaskProposal.vue'
import type { PlanProposal, SessionDetails, ThreadSummary } from '../domain/session'

const props = defineProps<{ data: SessionDetails; thread: ThreadSummary; busy: boolean }>()
const emit = defineEmits<{ goal: [proposal?: PlanProposal]; discuss: [] }>()
const steps = computed(() => props.data.plan?.steps ?? [])
const lists = computed(() =>
  [
    { label: '全部步骤', previous: false, items: steps.value },
    { label: '上次步骤', previous: true, items: props.data.lastPlan?.steps ?? [] },
  ].filter((list) => list.items.length),
)
const done = computed(() => steps.value.filter((step) => step.status === 'completed').length)
const current = computed(() => steps.value.find((step) => step.status === 'inProgress'))
const statuses: Record<string, string> = { completed: '已完成', inProgress: '进行中', pending: '待开始' }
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
const example = '请根据我们刚讨论的方案，列出实施计划、验收条件和需要我决定的事项，等我确认后再实施。'
const notice = ref('')
async function copyExample() {
  notice.value = (await copyText(example))
    ? '已复制。回到对话后可粘贴、修改并发送。'
    : '复制失败，可长按上方示例手动复制。'
}
</script>

<template>
  <section v-if="steps.length" class="task-card">
    <div class="task-line">
      <strong>{{ current ? '当前步骤' : done === steps.length ? '全部步骤已完成' : '等待下一步' }}</strong>
      <span class="task-status">已完成 {{ done }} / {{ steps.length }}</span>
    </div>
    <p v-if="current" class="task-text">{{ current.step }}</p>
    <progress aria-label="已完成步骤" :value="done" :max="steps.length" />
  </section>
  <p v-else-if="data.adoptedProposal || data.lastPlan?.steps.length" class="muted">尚未收到本轮执行步骤。</p>
  <details v-for="list in lists" :key="list.label" :open="!list.previous">
    <summary tabindex="0">{{ list.label }}</summary>
    <ol>
      <li
        v-for="(step, index) in list.items"
        :key="index"
        :aria-current="!list.previous && step.status === 'inProgress' ? 'step' : undefined"
      >
        <span class="step-index">{{ step.status === 'completed' ? '✓' : index + 1 }}</span>
        <span class="task-text">{{ step.step }}</span>
        <small>{{ statuses[step.status] ?? step.status }}</small>
      </li>
    </ol>
  </details>
  <p v-if="pending" role="status">Codex 正在整理新方案…</p>
  <TaskProposal
    v-if="proposal"
    :proposal="proposal"
    :title="pending ? '上次方案' : '最新方案'"
    :open="!steps.length"
  >
    <p v-if="!pending && !canPreview" class="muted">方案版本待核对，请刷新后再设置目标。</p>
  </TaskProposal>
  <TaskProposal v-if="data.adoptedProposal" :proposal="data.adoptedProposal" title="开工时的方案" />
  <template v-if="!lists.length && !proposal && !data.adoptedProposal && !pending">
    <section class="task-card">
      <strong>先讨论方案，再开始开发</strong>
      <p>
        当前历史范围内没有完整方案。{{
          thread.collaborationMode === 'plan' ? '回到对话继续讨论，' : '可在输入框右上角开启 Plan 模式，'
        }}让 Codex 整理方案后，在这里核对并设置任务目标。
      </p>
    </section>
    <p class="task-sample" dir="auto">{{ example }}</p>
    <button type="button" class="primary" @click="copyExample">复制计划示例</button>
    <p class="muted" role="status">{{ notice || '只复制文字，保留原有草稿。' }}</p>
  </template>
  <p v-if="canPreview" class="muted">请确认方案已包含最新讨论。下一步可编辑目标，确认前不会开工。</p>
  <div class="task-line plan-actions">
    <button type="button" class="outline" @click="emit('discuss')">继续讨论</button>
    <button
      v-if="canPreview && proposal"
      type="button"
      class="primary"
      :disabled="busy"
      @click="emit('goal', proposal)"
    >
      设置任务目标
    </button>
    <button v-else type="button" class="outline" :disabled="busy" @click="emit('goal')">查看任务目标</button>
  </div>
</template>
<style scoped>
.task-card .task-text {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
  overflow: hidden;
}
progress {
  width: 100%;
  height: 10px;
  accent-color: var(--chat-link);
}
ol {
  margin: 0;
  padding: 0;
}
li {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) auto;
  align-items: baseline;
  gap: 10px;
  padding: 10px 0;
  border-top: 1px solid var(--border);
}
.step-index {
  line-height: 24px;
  border-radius: 50%;
  text-align: center;
  background: var(--surface-soft);
}
small {
  color: var(--muted);
}
[aria-current='step'],
[aria-current='step'] small {
  color: var(--chat-link);
  font-weight: 650;
}
[aria-current='step'] .step-index {
  background: var(--chat-link);
  color: var(--dialog-bg);
}
</style>
