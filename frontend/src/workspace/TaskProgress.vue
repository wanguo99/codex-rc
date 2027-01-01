<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowReactive,
  shallowRef,
  useTemplateRef,
  watch,
} from 'vue'
import type { StageSort } from '../appearance'
import type { WorkspaceAdapter } from '../adapters/ports'
import type { useCommands } from './commandStore'
import { savedPlanSize } from './planSize'
import type { ModeSwitch, usePlanMode, PlanRequest } from './planMode'
import { goalFields, goalLaunchBlock, goalThreadIdle } from '../domain/composer'
import type { SessionRef } from '../domain/scope'
import type { SessionRowRef } from './sessionCatalogStore'
import type {
  GoalChange,
  HistoryPage,
  PlanProposal,
  SessionDetails,
  TaskSection,
  ThreadSummary,
} from '../domain/session'
import { definitelyNotSent, READ_CONNECTION_RESTORED, temporaryTranscriptFailure } from '../api'
import { operationBlocked, operationSettled, type CommandRecord } from '../domain/operation'
import { mergePages } from '../liveTranscript'
import TaskGoal from './TaskGoal.vue'
import TaskPlan from './TaskPlan.vue'
import PlanActions from './PlanActions.vue'
import WorkspaceModal from './WorkspaceModal.vue'
import PlanWindow from './PlanWindow.vue'
import { chatSwipe } from './touchNavigation'

export type TaskContext = {
  preview?: boolean
  adapter: WorkspaceAdapter
  scope: SessionRowRef
  current: (signal?: AbortSignal) => boolean
  writable: (signal?: AbortSignal) => boolean
  changeGoal: ReturnType<typeof useCommands>['changeGoal']
  reviewGoal: (scope: SessionRef, result: CommandRecord) => void
  environment: string
  stageSort: StageSort
  requestPlan?: (scope: SessionRef, text: string, signal: AbortSignal, kind: PlanRequest) => Promise<string>
  mode?: ModeSwitch
  checkingExit: boolean
  back?: () => void
  startPlan: ReturnType<typeof usePlanMode>['startPlan']
}
const props = defineProps<
  TaskContext & {
    thread: ThreadSummary
    returnTo?: HTMLElement | null
  }
>()
const emit = defineEmits<{ close: []; discuss: [] }>()
type Agent = SessionDetails['children'][number]
const section = defineModel<TaskSection>('section', { required: true })
const readable = computed(() => props.thread.attached || section.value === 'plan')
const label = computed(() => ({ plan: '工作计划', goal: '任务目标', children: '子智能体' })[section.value])
const compactPlan = ref(false)
const planPosition = ref<Record<string, string> | undefined>(savedPlanSize())
const planActions = useTemplateRef('planActions')
const expansion = new Map<string, boolean>()
const heading = ref<HTMLElement>()
const body = ref<HTMLElement>()
const data = ref<SessionDetails>()
const child = ref<Agent>()
const historyOpen = ref(false)
const history = ref<HistoryPage>()
const busy = ref(false)
const writing = ref('')
const error = ref('')
// A successful background read never acknowledges a failed operation.
const readError = ref('')
const preflightError = ref('')
const releaseInterrupted = ref(false)
const change = ref<GoalChange['change']>()
const review = ref('')
// Keep the exact proposal the user saw and their edits while a receipt is outstanding.
const draft = ref<PlanProposal>()
const objective = ref('')
const savedDraft = ref('')
const goalRevision = ref(0)
const launch = ref<CommandRecord['goalStart']>()
const goalStale = computed(
  () =>
    section.value === 'goal' &&
    props.thread.attached &&
    goalRevision.value !== (props.thread.goalRevision ?? 0),
)
const startBlocked = computed(() => {
  const { thread } = props
  if (goalStale.value) return '目标已变化，已保留草稿。请刷新核对。'
  if (thread.proposalPending || !draft.value?.revision || thread.proposalRevision !== draft.value.revision)
    return '方案正在更新或已变化，请返回工作计划核对。'
  if (!thread.collaborationMode) return '当前模式待核对，暂时无法开始。'
  if (thread.pendingCount || thread.needsAttention) return '请先处理会话中的待交互请求。'
  if (thread.activeTurnId || thread.status === 'active') return '请等当前轮结束再开始。'
  return props.mode?.enabled && props.writable() ? '' : '暂时无法开始，请核对会话状态和操作权限。'
})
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
const { signal } = lifetime
const visible = ref(document.visibilityState === 'visible')
const usagePending = ref(false)
const canRefresh = computed(
  () =>
    visible.value && props.thread.attached && !change.value && !draft.value && !review.value && !busy.value,
)
function recheckUsage() {
  visible.value = document.visibilityState === 'visible'
  // The first read may still be in flight, or a peer may have resumed a
  // paused goal while this page was away. Remember the invalidation now.
  if (visible.value && section.value === 'goal' && props.thread.attached) usagePending.value = true
}
document.addEventListener('visibilitychange', recheckUsage, { signal })
window.addEventListener(READ_CONNECTION_RESTORED, recheckUsage, { signal })
watch(
  () => props.thread.activeTurnId,
  (_, prior) => {
    if (prior && (!data.value || data.value.goal?.status === 'active')) recheckUsage()
  },
)
let request: AbortController | undefined
watch(change, (editing) => {
  // A quiet read does not lock the editor. Its late result (even an error)
  // must not replace a draft started while that read was in flight.
  if (editing && !busy.value && request) {
    request.abort()
    usagePending.value = true
  }
})
onBeforeUnmount(() => {
  request?.abort()
  lifetime.abort()
})
function valid(requestSignal: AbortSignal) {
  return !requestSignal.aborted && !signal.aborted && props.current(requestSignal)
}
async function read(cursor: string | null = null, quiet = false, manual = false) {
  // Keep the header stable during a swipe. A preview never queries the
  // thread, even if a revision arrives while the finger is still down.
  if (props.preview || !readable.value) return
  request?.abort()
  request = new AbortController()
  const { signal: requestSignal } = request
  const agent = child.value
  if (!quiet) busy.value = true
  usagePending.value = false
  try {
    if (!valid(requestSignal)) return
    if (!agent) {
      // A newer event during this read still needs checking, even if the read
      // lost a race with the native goal update and returned a conflict.
      if (section.value === 'goal') goalRevision.value = props.thread.goalRevision ?? 0
      const result = await props.adapter.readSessionDetails(props.scope, requestSignal, section.value)
      if (!valid(requestSignal)) return
      if (quiet && (!canRefresh.value || goalStale.value || !result.hasGoals)) return
      if (manual && section.value === 'goal') preflightError.value = ''
      const prior = data.value?.goal
      const { goal } = result
      if (
        goal?.status !== 'active' ||
        prior?.revision !== goal.revision ||
        prior?.updatedAt !== goal.updatedAt ||
        prior?.objective !== goal.objective
      )
        launch.value = undefined
      data.value = result
      if (draft.value && goal) {
        if (objective.value !== draft.value.text) savedDraft.value = objective.value
        resetEditor()
        error.value = '已有任务目标，请核对当前目标。'
      }
    } else {
      const result = await props.adapter.readChildTranscript(props.scope, agent.id, cursor, requestSignal)
      if (!valid(requestSignal)) return
      if (cursor && cursor === result.nextCursor) throw new Error('历史分页未推进。')
      history.value =
        cursor && history.value ? { ...result, turns: mergePages(result.turns, history.value.turns) } : result
    }
    readError.value = ''
  } catch (e) {
    if (valid(requestSignal)) {
      const temporary = temporaryTranscriptFailure(e)
      if (quiet && temporary) return
      // Retain the same scoped child or checklist on a temporary read failure.
      // A changed scope, access denial or malformed reply must clear the view.
      if ((!agent && section.value !== 'plan') || !temporary) {
        history.value = undefined
        data.value = undefined
        if (!temporary) {
          resetEditor()
          savedDraft.value = ''
        }
      }
      readError.value = (e as Error).message
    }
  } finally {
    if (request?.signal === requestSignal) request = undefined
    if (!requestSignal.aborted && !quiet) busy.value = false
  }
}
onMounted(() => void read())
watch(
  [
    () => props.thread.planReportId,
    () => props.thread.planRevision,
    () => props.thread.proposalRevision,
    () => props.thread.proposalPending,
  ],
  () => {
    if (section.value === 'plan' && props.thread.attached) void read()
  },
)
// Multiple goal notifications while the panel is open need only one read of
// the latest state. Editing, submitting and receipt checks own their snapshot.
const refreshGoal = computed(
  () => canRefresh.value && section.value === 'goal' && (goalStale.value || usagePending.value),
)
watch(refreshGoal, (needed, _, cleanup) => {
  if (!needed) return
  const timer = window.setTimeout(() => {
    if (refreshGoal.value && valid(signal)) void read(null, !goalStale.value)
  }, 500)
  cleanup(() => window.clearTimeout(timer))
})
// A peer can keep the native instance alive past RC's waiting period.
// Keep the outcome in the open panel after the workspace toast disappears.
watch(
  () => props.thread.planReleasePending,
  (waiting, previous) => {
    releaseInterrupted.value = !!previous && !waiting && props.thread.attached
  },
)
// On re-entry the catalog can still contain the old detached row. While
// refreshing control after leaving Plan, that same row is not a new detach.
// The panel is keyed by target, epoch and thread. This only protects its
// local editor. All reads and writes still use the real attachment state.
const priorDetached = shallowRef<ThreadSummary>()
const detached = computed(
  () => !props.thread.attached && !(props.checkingExit && props.thread === priorDetached.value),
)
watch(detached, (lost) => {
  if (lost) {
    request?.abort()
    data.value = undefined
    history.value = undefined
    child.value = undefined
    resetEditor()
    savedDraft.value = ''
    if (!writing.value) busy.value = false
    if (section.value === 'plan' && !writing.value) void read()
  } else if (!writing.value && !review.value) void read()
})
function resetEditor() {
  launch.value = undefined
  draft.value = undefined
  change.value = undefined
  objective.value = ''
}
// This history lives only while this session's panel is open. Keep geometry,
// not a copy of a proposal or a goal that could have changed on another device.
const trail = shallowReactive<('plan' | 'goal')[]>([])
const parentTask = computed(() => {
  // A saved plan remains readable if a peer released the thread, but a goal needs a live subscription.
  const parent = trail.at(-1)
  return parent === 'goal' && !props.thread.attached ? undefined : parent
})
const scroll = new Map<TaskSection, number>()
const swipe = chatSwipe(
  () =>
    props.back &&
    section.value !== 'children' &&
    !planActions.value?.pending &&
    !props.mode?.changing &&
    !busy.value &&
    !review.value &&
    !change.value &&
    (!draft.value || objective.value === draft.value.text)
      ? section.value
      : undefined,
  () => {
    if (parentTask.value) navigate(parentTask.value)
    else props.back?.()
  },
  'task',
)
function navigate(next: 'plan' | 'goal', proposal?: PlanProposal) {
  if (busy.value || review.value || change.value || (next === 'goal' && !props.thread.attached)) return
  if (proposal && (proposal.truncated || !proposal.revision || !proposal.text.trim())) return
  if (section.value === 'children') return
  scroll.set(section.value, body.value?.scrollTop ?? 0)
  if (!proposal && next === trail.at(-1)) trail.pop()
  else trail.push(section.value)
  launch.value = undefined
  draft.value = proposal
  objective.value = proposal?.text ?? ''
  data.value = undefined
  section.value = next
}
watch(section, async (next) => {
  error.value = readError.value = preflightError.value = ''
  const loading = read()
  await nextTick()
  heading.value?.focus({ preventScroll: true })
  await loading
  await nextTick()
  if (section.value === next) body.value?.scrollTo(0, scroll.get(next) ?? 0)
})
function show(agent?: Agent) {
  request?.abort()
  child.value = agent
  history.value = undefined
  busy.value = false
  readError.value = ''
  if (agent || !data.value) void read()
}
let leavingPlan = false
async function receive(result: CommandRecord) {
  if (!valid(signal)) return
  if (result.action !== 'goal') throw new Error('操作记录范围不匹配。')
  props.reviewGoal(props.scope, result)
  if (!operationSettled(result)) return
  review.value = ''
  const rejected = result.state === 'rejected'
  const keepEdit = rejected && (change.value === 'create' || change.value === 'edit')
  const prior = data.value?.goal
  if (!keepEdit && !(rejected && draft.value)) resetEditor()
  await read()
  if (!valid(signal)) return
  const current = data.value?.goal
  if (!rejected) {
    if (result.state === 'confirmed' && current?.status === 'active') launch.value = result.goalStart
    return
  }
  // Preserve the edit across receipt checks, without rebasing it onto a
  // replacement goal or an attachment whose contents cannot be verified.
  if (
    keepEdit &&
    (!data.value?.hasGoals ||
      current?.attachment === 'unavailable' ||
      current?.updatedAt !== prior?.updatedAt ||
      current?.revision !== prior?.revision)
  ) {
    savedDraft.value = objective.value
    resetEditor()
  }
  if (!error.value) {
    error.value = draft.value
      ? (leavingPlan ? '已退出 Plan，' : '') + '目标创建失败，已保留草稿。请核对当前模式和目标。'
      : keepEdit
        ? '目标未保存，已保留草稿。请核对当前目标和连接。'
        : '目标操作未执行，请核对当前目标和后台能力。'
  }
}
async function checkResult() {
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
async function manualGoal(
  action: GoalChange['change'],
  objective: string | undefined,
  onId: (id: string) => void,
  creationMode?: GoalChange['creationMode'],
  replace?: boolean,
) {
  const fields =
    action === 'create' || action === 'edit'
      ? goalFields(objective ?? '', data.value?.attachmentSupported)
      : {}
  const goal = data.value?.goal
  if (goal?.attachment === 'unavailable' && (action === 'edit' || action === 'resume'))
    throw new Error('目标附件暂时无法读取，请刷新重试。')
  const control = await props.adapter.readCommandControl(props.scope, signal).catch((e) => {
    // A manual goal refresh can clear a failed check, never a write receipt.
    if (valid(signal)) preflightError.value = e.message
  })
  if (!control) return
  const { thread, operations, settingsPermitted } = control
  const current = props.thread
  if (!valid(signal) || !props.writable(signal) || !current.attached) return
  const pending = operations.find((op) => op.action === 'goal' && !operationSettled(op))
  if (pending) {
    review.value = pending.id
    return
  }
  if (!settingsPermitted || !thread.attached || operationBlocked(operations, null))
    throw new Error('目标暂不可修改，请核对操作记录。')
  if (
    replace &&
    (action !== 'edit' ||
      !goal?.revision ||
      goalStale.value ||
      !goalThreadIdle(thread) ||
      !goalThreadIdle(current))
  )
    throw new Error('会话或目标状态已变化，未替换目标。请核对后重试。')
  if (creationMode === 'start' && (goalLaunchBlock(thread) || thread.modeRevision !== current.modeRevision))
    throw new Error('会话状态已变化，请核对后再开始。')
  if (
    (action === 'create' || action === 'resume') &&
    (current.collaborationMode === 'plan' || thread.collaborationMode === 'plan')
  )
    throw new Error('请先退出 Plan 模式，再手动创建或恢复目标。')
  return props.changeGoal(
    props.scope,
    {
      change: action,
      ...(replace ? { replaceIfIdle: true } : {}),
      ...(creationMode ? { creationMode } : {}),
      ...(goal?.updatedAt != null ? { expectedUpdatedAt: goal.updatedAt } : {}),
      ...(goal?.revision ? { expectedRevision: goal.revision } : {}),
      ...fields,
    },
    onId,
    signal,
  )
}
async function submit(objective?: string, creationMode?: GoalChange['creationMode'], replace?: boolean) {
  const action = change.value
  if (busy.value || review.value || goalStale.value || !props.writable(signal) || !props.thread.attached)
    return
  const revision = draft.value?.revision
  if ((revision || action === 'create') && !!data.value?.creationModes !== !!creationMode) return
  if (draft.value && (startBlocked.value || data.value?.goal || !data.value?.hasGoals || !objective)) return
  leavingPlan = !!revision && props.thread.collaborationMode === 'plan'
  const row = props.scope.thread
  priorDetached.value = leavingPlan && !row.attached ? row : undefined
  writing.value = leavingPlan ? '正在退出 Plan 并核对模式…' : revision ? '正在核对方案和模式…' : '正在处理…'
  body.value?.scrollTo(0, 0)
  busy.value = true
  error.value = preflightError.value = ''
  let submittedId = ''
  const onId = (id: string) => {
    submittedId = id
    if (creationMode === 'start') writing.value = '正在创建目标并核对启动状态…'
    else if (revision || creationMode) writing.value = '正在创建任务目标…'
  }
  try {
    let result: CommandRecord | undefined
    if (revision && objective)
      result = await props.startPlan(
        revision,
        objective,
        onId,
        signal,
        data.value?.attachmentSupported,
        creationMode,
      )
    else if (action) result = await manualGoal(action, objective, onId, creationMode, replace)
    if (!result || !valid(signal)) return
    if (!operationSettled(result)) review.value = submittedId || result.id
    await receive(result)
  } catch (e) {
    if (!definitelyNotSent(e)) review.value = submittedId
    if (valid(signal) && !review.value)
      error.value = (leavingPlan && submittedId ? '已退出 Plan，未创建目标。' : '') + (e as Error).message
  } finally {
    priorDetached.value = undefined
    writing.value = ''
    busy.value = false
  }
}
</script>
<template>
  <component
    :is="section === 'plan' ? PlanWindow : WorkspaceModal"
    class="task-layer"
    :class="{ 'compact-plan': section === 'plan' && compactPlan, 'task-root': !parentTask }"
    :style="section === 'plan' ? planPosition : undefined"
    @position="planPosition = $event"
    v-on="swipe"
    :label="label"
    :return-to="returnTo"
    @close="emit('close')"
  >
    <header class="dialog-header">
      <div class="task-title">
        <h2 ref="heading" tabindex="-1">{{ label }}</h2>
        <p class="muted" dir="auto">{{ child?.title ?? thread.title }}</p>
      </div>
      <button
        v-if="section === 'plan'"
        class="outline plan-size"
        type="button"
        :aria-label="compactPlan ? '放大工作计划' : '缩小工作计划'"
        @click="compactPlan = !compactPlan"
      >
        {{ compactPlan ? '放大' : '缩小' }}
      </button>
      <button
        v-if="readable && !change && !review"
        class="outline"
        type="button"
        :title="section === 'plan' ? '重新读取 RC 收到的计划，不发送消息' : undefined"
        :disabled="busy"
        @click="read(null, false, true)"
      >
        刷新
      </button>
      <button class="dialog-close icon-btn" type="button" :aria-label="'关闭' + label" @click="emit('close')">
        ×
      </button>
    </header>
    <div ref="body" class="dialog-body progress-body">
      <p v-if="detached" role="status">
        {{
          thread.attachNote ||
          (section === 'plan' ? '当前只读。恢复会话后可更新工作计划。' : '请先接入会话。')
        }}
      </p>
      <p v-else-if="releaseInterrupted && section === 'plan'" role="status">
        会话未能卸载，RC 已恢复监控，计划工具可能仍沿用旧设置。请检查其他终端、桌面客户端和共用此 SSH 的其他
        RC 账号，退出同一会话后再试。
      </p>
      <p v-if="readError || error || preflightError" role="alert" class="error">
        {{ readError || error || preflightError }}
      </p>
      <p v-if="busy" role="status">{{ writing || '正在处理…' }}</p>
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
      <template v-else-if="readable && data">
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
        <TaskPlan
          v-else-if="section === 'plan'"
          :expansion="expansion"
          :sort="stageSort"
          :data="data"
          :thread="thread"
          v-slot="{ preview, hasPlan, receivedSteps }"
          @discuss="emit('discuss')"
        >
          <PlanActions
            ref="planActions"
            :scope="scope"
            :data="data"
            @recheck="read()"
            :received-steps="receivedSteps"
            :has-plan="hasPlan"
            :preview="preview"
            @goal="navigate('goal', $event)"
            :thread="thread"
            :environment="environment"
            :request-plan="requestPlan"
            :mode="mode"
            :busy="busy"
            :writable="writable()"
          />
        </TaskPlan>
        <template v-else>
          <TaskGoal
            v-model:change="change"
            v-model:objective="objective"
            :thread="thread"
            :launch="launch"
            :draft="draft"
            :data="data"
            :stale="goalStale"
            :writable="writable()"
            :busy="busy"
            :start-blocked="startBlocked"
            :plan-mode="thread.collaborationMode === 'plan'"
            @confirm="submit"
          />
          <details v-if="savedDraft && !change && !draft">
            <summary tabindex="0">之前编辑的目标草稿</summary>
            <p class="task-text" dir="auto">{{ savedDraft }}</p>
          </details>
          <div v-if="!change" class="task-line plan-actions">
            <button v-if="draft" type="button" class="outline" :disabled="busy" @click="emit('discuss')">
              继续讨论
            </button>
            <button class="outline" type="button" :disabled="busy" @click="navigate('plan')">
              {{ draft ? '返回工作计划' : '查看工作计划' }}
            </button>
          </div>
        </template>
      </template>
    </div>
  </component>
</template>

<style>
.plan-size {
  display: none;
}
.mobile-layout .task-layer .dialog-header .outline {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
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
.task-layer .dialog-header button,
.progress-body button {
  min-height: 44px;
  min-width: 44px;
  font-size: 14px;
}
.task-layer .dialog-header .dialog-close {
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
.progress-body .task-line,
.agent-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.progress-body .plan-actions button {
  flex: 1 1 110px;
}
.progress-body .task-card {
  display: grid;
  gap: 8px;
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
}
.progress-body .task-status {
  font-weight: 600;
  color: var(--chat-link);
}
.progress-body .task-sample {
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
.agent-name,
.progress-body .clipped {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: var(--lines, 4);
  overflow: hidden;
}
.agent-name {
  --lines: 2;
}
.agent-row > :last-child {
  flex: none;
}
.progress-body .task-text {
  white-space: pre-wrap;
}
.progress-body summary {
  font-weight: 600;
  cursor: pointer;
  line-height: 44px;
}
</style>
