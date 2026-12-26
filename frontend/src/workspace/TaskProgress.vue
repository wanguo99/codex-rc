<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { WorkspaceAdapter } from '../adapters/ports'
import type { SessionRef } from '../domain/scope'
import type { GoalChange, HistoryPage, SessionDetails, ThreadSummary } from '../domain/session'
import { operationBlocked } from '../domain/operation'
import { mergePages } from '../liveTranscript'
import WorkspaceModal from './WorkspaceModal.vue'

const props = defineProps<{
  adapter: WorkspaceAdapter
  thread: ThreadSummary
  scope: SessionRef
  current: (signal?: AbortSignal) => boolean
  writable: (signal?: AbortSignal) => boolean
  returnTo?: HTMLElement | null
}>()
const emit = defineEmits<{ close: [] }>()
const data = ref<SessionDetails>()
const child = ref<SessionDetails['children'][number]>()
const history = ref<HistoryPage>()
const busy = ref(false)
const error = ref('')
const change = ref<GoalChange['change']>()
const objective = ref('')
const review = ref('')
const goal = computed(() => data.value?.goal)
const steps = computed(() => data.value?.plan?.steps ?? [])
const statuses: Record<string, string> = {
  active: '进行中',
  idle: '空闲',
  notLoaded: '未加载',
  paused: '已暂停',
  blocked: '受阻',
  complete: '已完成',
  completed: '已完成',
  pending: '待开始',
  inProgress: '进行中',
  systemError: '异常',
  usageLimited: '用量受限',
  budgetLimited: '预算受限',
}
const labels = {
  create: '创建目标',
  edit: '编辑目标',
  pause: '暂停目标',
  resume: '恢复目标',
  clear: '清除目标',
}
const editing = computed(() => change.value === 'create' || change.value === 'edit')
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
      const result = await props.adapter.readSessionDetails(props.scope, signal)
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
      history.value = undefined
      data.value = undefined
      error.value = (e as Error).message
    }
  } finally {
    if (!signal.aborted) busy.value = false
  }
}
onMounted(() => {
  if (props.thread.attached) void read()
})
function show(agent?: SessionDetails['children'][number]) {
  request?.abort()
  child.value = agent
  history.value = undefined
  busy.value = false
  error.value = ''
  if (agent || !data.value) void read()
}
function stage(action: GoalChange['change']) {
  objective.value = goal.value?.objective ?? ''
  change.value = action
  error.value = ''
}
async function submit() {
  const { signal } = lifetime
  const action = change.value
  if (!action || busy.value || review.value || !props.writable(signal)) return
  busy.value = true
  error.value = ''
  try {
    const control = await props.adapter.readCommandControl(props.scope, signal)
    if (!valid(signal) || !props.writable(signal)) return
    if (!control.settingsPermitted || !control.thread.attached || operationBlocked(control.operations, null))
      throw new Error('目标暂不可修改，请核对操作记录。')
    const result = await props.adapter.changeGoal(
      props.scope,
      {
        change: action,
        ...(goal.value?.updatedAt != null ? { expectedUpdatedAt: goal.value.updatedAt } : {}),
        ...(editing.value ? { objective: objective.value.trim() } : {}),
      },
      (id) => {
        review.value = id
      },
    )
    if (!valid(signal)) return
    if (result.state === 'confirmed' || result.state === 'rejected') {
      review.value = ''
      change.value = undefined
      await read()
      if (result.state === 'rejected') error.value = '目标操作未执行，请核对当前目标和后台能力。'
    }
  } catch (e) {
    if (valid(signal) && !review.value) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <WorkspaceModal label="任务进度" :return-to="returnTo" @close="emit('close')">
    <header class="dialog-header">
      <h2>任务进度</h2>
      <button class="dialog-close icon-btn" type="button" aria-label="关闭任务进度" @click="emit('close')">
        ×
      </button>
    </header>
    <div class="dialog-body progress-body">
      <div class="progress-actions">
        <button v-if="child" class="outline" @click="show()">返回任务进度</button>
        <strong>{{ child?.title ?? thread.title }}</strong>
        <button v-if="thread.attached && !change" class="outline" :disabled="busy" @click="read()">
          刷新
        </button>
      </div>
      <p v-if="!thread.attached" class="muted">接入会话后可查看任务进度。</p>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <p v-if="busy" role="status">正在处理…</p>
      <template v-if="thread.attached && child">
        <p class="muted">子智能体对话 · 只读</p>
        <button v-if="history?.nextCursor" class="outline" :disabled="busy" @click="read(history.nextCursor)">
          加载更早消息
        </button>
        <p v-if="history && !history.turns.length && !busy">暂无可显示的消息</p>
        <section v-for="turn in history?.turns" :key="turn.id">
          <article v-for="item in turn.items" :key="item.id">
            <strong>{{ item.type === 'userMessage' ? '用户' : child.title }}</strong>
            <p class="progress-text">{{ item.text }}</p>
            <small v-if="item.truncatedText">内容已截断</small>
          </article>
          <p v-if="turn.failureMessage" class="error">{{ turn.failureMessage }}</p>
        </section>
      </template>
      <template v-else-if="thread.attached && data">
        <details open>
          <summary>子智能体 · {{ data.children.length }}{{ data.moreChildren ? '+' : '' }}</summary>
          <p v-if="!data.hasChildren">当前后台无法提供子智能体信息。</p>
          <p v-else-if="!data.children.length">暂无可见子智能体</p>
          <button
            v-for="agent in data.children"
            :key="agent.id"
            class="outline agent-row"
            :disabled="busy || !!change"
            @click="show(agent)"
          >
            <span>{{ agent.title }} · {{ agent.role || 'Agent' }}</span>
            <span>{{ statuses[agent.status ?? ''] ?? agent.status ?? '未知' }} ›</span>
          </button>
          <small v-if="data.moreChildren">仅展示首批可核验的子智能体。</small>
        </details>
        <details open>
          <summary>任务目标 {{ goal?.status ? '· ' + (statuses[goal.status] ?? goal.status) : '' }}</summary>
          <template v-if="goal">
            <p class="progress-text">{{ goal.objective }}</p>
            <p v-if="goal.tokensUsed != null">
              已用 {{ goal.tokensUsed.toLocaleString() }} Token<span v-if="goal.tokenBudget != null"
                >，预算 {{ goal.tokenBudget.toLocaleString() }}</span
              >
            </p>
            <p v-if="goal.timeUsedSeconds != null">耗时 {{ goal.timeUsedSeconds.toLocaleString() }} 秒</p>
          </template>
          <p v-else>{{ data.hasGoals ? '未设置任务目标' : '当前后台无法提供目标信息。' }}</p>
          <p v-if="review && !busy" role="status">结果待核对，请查看操作记录，勿重复提交。{{ review }}</p>
          <form v-else-if="change" @submit.prevent="submit">
            <textarea
              v-if="editing"
              v-model="objective"
              aria-label="目标内容"
              required
              maxlength="4000"
              rows="4"
            />
            <p v-else>确认{{ labels[change] }}？</p>
            <div class="progress-actions">
              <button type="button" class="outline" :disabled="busy" @click="change = undefined">取消</button>
              <button type="submit" :disabled="busy || (editing && !objective.trim())">
                确认{{ labels[change] }}
              </button>
            </div>
          </form>
          <div v-else-if="writable() && data.hasGoals && !busy" class="progress-actions">
            <button v-if="!goal" class="outline" @click="stage('create')">创建目标</button>
            <template v-else-if="goal.updatedAt != null">
              <button class="outline" @click="stage('edit')">编辑目标</button>
              <button v-if="goal.status === 'active'" class="outline" @click="stage('pause')">
                暂停目标
              </button>
              <button v-if="goal.status === 'paused'" class="outline" @click="stage('resume')">
                恢复目标
              </button>
              <button class="outline" @click="stage('clear')">清除目标</button>
            </template>
          </div>
        </details>
        <details open>
          <summary>
            执行计划
            <span v-if="steps.length"
              >· 已完成 {{ steps.filter((s) => s.status === 'completed').length }} / {{ steps.length }}</span
            >
          </summary>
          <p v-if="!steps.length">暂未收到结构化计划。</p>
          <ol v-else>
            <li
              v-for="(step, index) in steps"
              :key="index"
              :aria-current="step.status === 'inProgress' ? 'step' : undefined"
            >
              {{ statuses[step.status] ?? step.status }} · {{ step.step }}
            </li>
          </ol>
        </details>
      </template>
    </div>
  </WorkspaceModal>
</template>
<style scoped>
.progress-body {
  display: grid;
  gap: 12px;
  overflow-wrap: anywhere;
  align-content: start;
}
.progress-actions,
.agent-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.agent-row,
textarea {
  width: 100%;
  margin-block: 4px;
}
summary {
  cursor: pointer;
  font-weight: 600;
  min-height: 36px;
}
.progress-text {
  white-space: pre-wrap;
}
[aria-current='step'] {
  font-weight: 700;
  color: var(--accent);
}
</style>
