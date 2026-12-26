<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { WorkspaceAdapter } from '../adapters/ports'
import type { SessionRef } from '../domain/scope'
import type { GoalChange, HistoryPage, SessionDetails, TaskSection, ThreadSummary } from '../domain/session'
import { definitelyNotSent, temporaryTranscriptFailure } from '../api'
import { operationBlocked, operationSettled, type CommandRecord } from '../domain/operation'
import { mergePages } from '../liveTranscript'
import TaskGoal from './TaskGoal.vue'
import TaskPlan from './TaskPlan.vue'
import WorkspaceModal from './WorkspaceModal.vue'

const props = defineProps<{
  adapter: WorkspaceAdapter
  section: TaskSection
  label: string
  thread: ThreadSummary
  scope: SessionRef
  current: (signal?: AbortSignal) => boolean
  writable: (signal?: AbortSignal) => boolean
  returnTo?: HTMLElement | null
}>()
const emit = defineEmits<{ close: [] }>()
type Agent = SessionDetails['children'][number]
const data = ref<SessionDetails>()
const child = ref<Agent>()
const historyOpen = ref(false)
const history = ref<HistoryPage>()
const busy = ref(false)
const error = ref('')
const change = ref<GoalChange['change']>()
const review = ref('')
const agents = computed(() => {
  const active: Agent[] = []
  const other: Agent[] = []
  const past: Agent[] = []
  // Only a native notLoaded status is enough to hide a row by default.
  for (const agent of data.value?.children ?? []) {
    if (agent.status === 'active') active.push(agent)
    else if (agent.status === 'notLoaded') past.push(agent)
    else other.push(agent)
  }
  return { active: active.length, groups: { section: active.concat(other), details: past } }
})
const statuses: Record<string, string> = {
  active: '活跃',
  idle: '空闲',
  notLoaded: '未加载',
  systemError: '异常',
}
const lifetime = new AbortController()
let request: AbortController | undefined
onBeforeUnmount(() => {
  request?.abort()
  lifetime.abort()
})
function valid(signal: AbortSignal) {
  return !signal.aborted && !lifetime.signal.aborted && props.current(signal)
}
async function read(cursor: string | null = null) {
  request?.abort()
  request = new AbortController()
  const { signal } = request
  const agent = child.value
  busy.value = true
  error.value = ''
  try {
    if (!valid(signal)) return
    if (!agent) {
      const result = await props.adapter.readSessionDetails(props.scope, signal, props.section)
      if (valid(signal)) data.value = result
    } else {
      const result = await props.adapter.readChildTranscript(props.scope, agent.id, cursor, signal)
      if (!valid(signal)) return
      if (cursor && cursor === result.nextCursor) throw new Error('历史分页未推进。')
      history.value =
        cursor && history.value ? { ...result, turns: mergePages(result.turns, history.value.turns) } : result
    }
  } catch (e) {
    if (valid(signal)) {
      // Only retain pages for the same scoped child on a temporary read failure.
      // A changed scope, access denial or malformed reply must clear the view.
      if (!agent || !temporaryTranscriptFailure(e)) {
        history.value = undefined
        data.value = undefined
      }
      error.value = (e as Error).message
    }
  } finally {
    if (!signal.aborted) busy.value = false
  }
}
onMounted(() => {
  if (props.thread.attached) void read()
})
function show(agent?: Agent) {
  request?.abort()
  child.value = agent
  history.value = undefined
  busy.value = false
  error.value = ''
  if (agent || !data.value) void read()
}
async function receive(result: CommandRecord) {
  if (!valid(lifetime.signal)) return
  if (result.action !== 'goal') throw new Error('操作记录范围不匹配。')
  if (!operationSettled(result)) return
  review.value = ''
  change.value = undefined
  await read()
  if (result.state === 'rejected') error.value = '目标操作未执行，请核对当前目标和后台能力。'
}
async function checkResult() {
  const { signal } = lifetime
  if (busy.value || !review.value || !valid(signal)) return
  busy.value = true
  error.value = ''
  try {
    await receive(await props.adapter.readCommand(props.scope, review.value, signal))
  } catch (e) {
    if (valid(signal)) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function submit(objective?: string) {
  const { signal } = lifetime
  const action = change.value
  if (!action || busy.value || review.value || !props.writable(signal) || !props.thread.attached) return
  busy.value = true
  error.value = ''
  let submittedId = ''
  try {
    const control = await props.adapter.readCommandControl(props.scope, signal)
    if (!valid(signal) || !props.writable(signal) || !props.thread.attached) return
    const pending = control.operations.find((op) => op.action === 'goal' && !operationSettled(op))
    if (pending) {
      review.value = pending.id
      return
    }
    if (!control.settingsPermitted || !control.thread.attached || operationBlocked(control.operations, null))
      throw new Error('目标暂不可修改，请核对操作记录。')
    const goal = data.value?.goal
    const result = await props.adapter.changeGoal(
      props.scope,
      {
        change: action,
        ...(goal?.updatedAt != null ? { expectedUpdatedAt: goal.updatedAt } : {}),
        ...(goal?.revision ? { expectedRevision: goal.revision } : {}),
        ...(objective ? { objective } : {}),
      },
      (id) => {
        submittedId = id
      },
    )
    if (!operationSettled(result)) review.value = submittedId
    await receive(result)
  } catch (e) {
    if (!definitelyNotSent(e)) review.value = submittedId
    if (valid(signal) && !review.value) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <WorkspaceModal :label="label" :return-to="returnTo" @close="emit('close')">
    <header class="dialog-header">
      <div class="task-title">
        <h2>{{ label }}</h2>
        <p class="muted" dir="auto">{{ child?.title ?? thread.title }}</p>
      </div>
      <button
        v-if="thread.attached && !change && !review"
        class="outline"
        type="button"
        :disabled="busy"
        @click="read()"
      >
        刷新
      </button>
      <button class="dialog-close icon-btn" type="button" :aria-label="'关闭' + label" @click="emit('close')">
        ×
      </button>
    </header>
    <div class="dialog-body progress-body">
      <p v-if="!thread.attached" class="muted">接入会话后可查看{{ label }}。</p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <p v-if="busy" role="status">正在处理…</p>
      <template v-if="thread.attached && review">
        <p v-if="!busy" role="status">结果待核对。请查询原操作或前往操作记录，勿重复提交。</p>
        <code>{{ review }}</code>
        <button type="button" class="outline" :disabled="busy" @click="checkResult">核对结果</button>
      </template>
      <template v-else-if="thread.attached && child">
        <div class="task-line">
          <button class="outline" type="button" @click="show()">返回子智能体</button>
          <span class="muted">只读对话</span>
        </div>
        <button v-if="history?.nextCursor" class="outline" :disabled="busy" @click="read(history.nextCursor)">
          加载更早消息
        </button>
        <p v-if="history && !history.turns.length && !busy">暂无可显示的消息</p>
        <section v-for="turn in history?.turns" :key="turn.id">
          <article v-for="item in turn.items" :key="item.id">
            <strong>{{ item.type === 'userMessage' ? '用户' : child.title }}</strong>
            <p class="task-text">{{ item.text }}</p>
            <small v-if="item.truncatedText">内容已截断</small>
          </article>
          <p v-if="turn.failureMessage" class="error">{{ turn.failureMessage }}</p>
        </section>
      </template>
      <template v-else-if="thread.attached && data">
        <template v-if="section === 'children'">
          <p v-if="!data.hasChildren">当前后台无法提供子智能体信息。</p>
          <p v-else-if="!data.children.length">暂无子智能体。分派任务后可查看状态和只读对话。</p>
          <template v-else>
            <div class="task-line">
              <strong>当前智能体 · {{ agents.groups.section.length }}</strong>
              <span class="task-status">{{ agents.active }} 个活跃</span>
            </div>
            <small class="muted">点击查看只读对话</small>
            <template v-for="(items, tag) in agents.groups" :key="tag">
              <component
                :is="tag"
                v-if="items.length"
                :open="tag === 'details' && historyOpen"
                @toggle="historyOpen = ($event.target as HTMLDetailsElement).open"
              >
                <summary v-if="tag === 'details'" tabindex="0">历史记录 · {{ items.length }}</summary>
                <button
                  v-for="agent in items"
                  :key="agent.id"
                  type="button"
                  class="outline agent-row"
                  :disabled="busy"
                  @click="show(agent)"
                >
                  <span class="agent-name" :title="agent.title"
                    >{{ agent.title }}<small v-if="agent.role" class="muted"> · {{ agent.role }}</small></span
                  >
                  <span>{{ statuses[agent.status ?? ''] ?? agent.status ?? '未知' }} ›</span>
                </button>
              </component>
            </template>
            <small v-if="data.moreChildren">仅显示首批可核验记录。</small>
          </template>
        </template>
        <TaskPlan v-else-if="section === 'plan'" :plan="data.plan" />
        <TaskGoal
          v-else
          v-model:change="change"
          :goal="data.goal"
          :supported="data.hasGoals"
          :writable="writable()"
          :busy="busy"
          @confirm="submit"
        />
      </template>
    </div>
  </WorkspaceModal>
</template>

<style scoped>
.task-title {
  min-width: 0;
  flex: 1;
}
.task-title p {
  font-size: 13px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.dialog-header button,
.progress-body :deep(button) {
  min-height: 44px;
  min-width: 44px;
  font-size: 14px;
}
.dialog-header .dialog-close {
  font-size: 22px;
}
.progress-body {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  overflow-wrap: anywhere;
  align-content: start;
  font-size: 14px;
}
.progress-body :deep(.task-line),
.agent-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.progress-body :deep(.task-card) {
  display: grid;
  gap: 8px;
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
}
.progress-body :deep(.task-status) {
  font-weight: 600;
  color: var(--chat-link);
}
.progress-body :deep(.task-sample) {
  border-left: 3px solid var(--chat-link);
  padding: 4px 12px;
  user-select: text;
}
.agent-row {
  margin-top: 8px;
  width: 100%;
  text-align: left;
  flex-wrap: nowrap;
}
.agent-name {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}
.agent-row > :last-child {
  flex: none;
}
.progress-body :deep(.task-text) {
  white-space: pre-wrap;
}
.progress-body :deep(summary) {
  font-weight: 600;
  cursor: pointer;
  line-height: 44px;
}
</style>
