<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import InteractionOptions from './InteractionOptions.vue'
import ApprovalBody from './ApprovalBody.vue'
import { approvalSummary, isApprovalRequest } from './approvalPresentation'
import type { Answer, Pending, Question } from './types'
import { interactionIssue, type PendingDraft } from './interactionWindows'
const props = defineProps<{
  request: Pending
  batch?: Question[]
  disabled: boolean
  deferAnswer?: boolean
  draft?: PendingDraft
  openDetails?: boolean
  index?: number
  total?: number
  sourceSession?: string
  sourceEnvironment?: string
  sourceThreadId?: string
}>()
const emit = defineEmits<{ answer: [Answer] }>()
const collapsed = ref(false)
function defaultChoice() {
  if (props.request.approvalKind === 'mcpTool') return ''
  return !props.draft?.changed && !props.request.contextIncomplete && props.request.options.includes('accept')
    ? 'accept'
    : ''
}
const savedChoice = props.draft?.choice
const selectedOption = ref(
  savedChoice &&
    props.request.options.includes(savedChoice) &&
    !(props.request.contextIncomplete && savedChoice === 'accept')
    ? savedChoice
    : defaultChoice(),
)
watch(
  selectedOption,
  (choice) => {
    if (props.draft) props.draft.choice = choice
  },
  { flush: 'sync' },
)
watch(
  () => [props.request.options.join(','), props.request.contextIncomplete],
  () => {
    if (
      !props.request.options.includes(selectedOption.value) ||
      (props.request.contextIncomplete && selectedOption.value === 'accept')
    ) {
      selectedOption.value = defaultChoice()
    }
  },
)
const values = ref<Record<string, string>>(props.draft?.values ?? Object.create(null))
const customComposing = ref<Record<string, boolean>>({})
const candidates = ref<Record<string, string>>(props.draft?.candidates ?? Object.create(null))
const labels: Record<string, string> = {
  accept: '允许本次',
  acceptForSession: '本会话内允许',
  acceptAlways: '始终允许',
  decline: '拒绝',
  cancel: '拒绝并中断',
}
const ready = computed(
  () =>
    !interactionIssue(props.request) &&
    !props.disabled &&
    !props.request.submitted &&
    (!props.request.responseDisabled || props.deferAnswer),
)
const questions = computed(() => props.request.questions ?? [])
const confirmedCount = computed(() => props.draft?.confirmed?.size ?? 0)
const submitLabel = computed(() => {
  if (props.batch) return confirmedCount.value === props.batch.length - 1 ? '提交全部答案' : '确认本题'
  return props.deferAnswer ? '排队提交' : '提交答案'
})
const approval = computed(() => isApprovalRequest(props.request))
const preview = computed(() => approvalSummary(props.request))
const detailsOpen = ref(!!props.openDetails || props.request.approvalKind === 'mcpTool')
function toggleCollapsed() {
  collapsed.value = !collapsed.value
  if (collapsed.value) detailsOpen.value = false
}
watch(
  () => props.openDetails,
  (value) => {
    if (value) detailsOpen.value = true
  },
)
const negative = (value: string) => ['decline', 'cancel'].includes(value)
const approvalOptions = computed(() =>
  props.request.options
    .filter((value) => !props.request.contextIncomplete || negative(value))
    .sort((a, b) => Number(negative(b)) - Number(negative(a)))
    .map((value) => ({
      value,
      label:
        value === 'cancel' && props.request.approvalKind === 'mcpTool'
          ? '取消调用'
          : (labels[value] ?? value),
    })),
)
function questionOptions(q: Question) {
  return (q.options ?? []).map((o) => ({ value: o.label, label: o.label, description: o.description }))
}
function allowsCustom(q: Question) {
  return Boolean(q.isOther || !q.options?.length)
}
function valid(q: Question, value?: string) {
  return (
    !!value?.trim() &&
    value.length <= 8000 &&
    (allowsCustom(q) || !!q.options?.some((o) => o.label === value))
  )
}
const allAnswered = computed(
  () => questions.value.length > 0 && questions.value.every((q) => valid(q, values.value[q.id])),
)
watch(
  () => JSON.stringify(questions.value.map((q) => [q.id, q.isOther, q.options?.map((o) => o.label)])),
  () => {
    for (const q of questions.value) {
      if (!q.options?.some((o) => o.label === candidates.value[q.id])) candidates.value[q.id] = ''
      if (!valid(q, values.value[q.id])) delete values.value[q.id]
    }
  },
)
function choose(v: string) {
  if (ready.value && props.request.options.includes(v)) emit('answer', { choice: v })
}
function select(q: Question, value: string) {
  if (!ready.value || !q.options?.some((o) => o.label === value)) return
  values.value[q.id] = value
  candidates.value[q.id] = value
  if (!props.batch && !props.deferAnswer) submitQuestions()
}
function customInput(q: Question, event: Event) {
  const value = (event.target as HTMLInputElement).value
  candidates.value[q.id] = q.options?.some((o) => o.label === value) ? value : ''
}
function customKey(q: Question, event: KeyboardEvent) {
  if (
    event.key !== 'Enter' ||
    customComposing.value[q.id] ||
    event.isComposing ||
    event.keyCode === 229 ||
    event.repeat ||
    !ready.value
  )
    return
  event.preventDefault()
  event.stopPropagation()
  if (!valid(q, values.value[q.id])) return
  submitQuestions()
}
function submitQuestions() {
  if (!ready.value || !allAnswered.value) return
  if (props.batch) {
    const { draft, batch } = props
    const current = questions.value[0]
    if (!draft || !current || draft.confirmed?.has(current.id)) return
    const remaining = batch.filter((q) => q.id !== current.id && !draft.confirmed?.has(q.id))
    if (remaining.length) {
      draft.confirmed ??= new Set()
      draft.confirmed.add(current.id)
      if (remaining.every((q) => draft.dismissed?.has(q.id))) draft.dismissed?.clear()
      return
    }
    if (!batch.every((q) => valid(q, values.value[q.id]))) return
  }
  emit('answer', {
    answers: Object.fromEntries((props.batch ?? questions.value).map((q) => [q.id, [values.value[q.id]]])),
  })
}
</script>
<template>
  <section class="request-card" :class="{ 'request-approval': approval, submitted: request.submitted }">
    <div class="request-heading">
      <span class="red-dot"></span><strong>{{ request.title }}</strong
      ><span class="request-caption">{{ request.submitted ? '已提交，等待确认' : '等待你的处理' }}</span>
      <button
        v-if="(total ?? 0) > 1 || collapsed"
        class="outline"
        :aria-expanded="!collapsed"
        @click="toggleCollapsed"
      >
        {{ collapsed ? '展开请求' : '折叠请求' }}
      </button>
      <slot name="heading-action" />
    </div>
    <div
      v-if="sourceSession"
      class="request-origin"
      :title="
        '来源会话：' +
        sourceSession +
        (sourceEnvironment ? ' · ' + sourceEnvironment : '') +
        (sourceThreadId ? ' · ID: ' + sourceThreadId : '')
      "
    >
      <span class="request-origin-label">来源会话：</span><span>{{ sourceSession }}</span>
      <span v-if="sourceEnvironment" class="request-origin-environment"> · {{ sourceEnvironment }}</span>
    </div>
    <div v-show="!collapsed" class="request-content">
      <p v-if="!request.submitted && interactionIssue(request)" class="error" role="status">
        {{ interactionIssue(request) }}
      </p>
      <p
        v-if="request.blocking === false && request.method === 'agentMessage/asyncQuestion'"
        class="muted small"
      >
        异步提问 · Codex 可以继续工作，答案将作为会话消息提交。
      </p>
      <p v-if="deferAnswer" class="muted small">
        会话有待处理审批。可先填写答案，排队后将在会话可接收时发送。
      </p>
      <p v-else-if="request.responseDisabled" class="muted small">
        当前会话暂不接受答案，请先处理阻塞交互或等待恢复。
      </p>
      <p v-if="request.contextIncomplete" class="error">
        {{
          request.contextIssue === 'oversize'
            ? '审批内容超过完整展示上限，请在原终端核对后处理。'
            : request.contextIssue === 'unsupported'
              ? '此类审批暂不支持远程处理，请在原终端核对。'
              : '尚未取得完整审批上下文，请稍后刷新或在原终端核对。'
        }}
      </p>
      <template v-if="approval">
        <p v-if="!detailsOpen && preview && !request.contextIncomplete" class="request-preview muted">
          {{ preview }}
        </p>
        <details
          class="request-approval-details"
          :open="detailsOpen"
          @toggle="detailsOpen = ($event.currentTarget as HTMLDetailsElement).open"
        >
          <summary :data-title="request.title">{{ detailsOpen ? '收起详情' : '查看详情' }}</summary>
          <ApprovalBody v-if="detailsOpen" :request="request" />
        </details>
      </template>
      <ApprovalBody v-else :request="request" />
      <InteractionOptions
        v-if="request.options.length"
        v-model:active="selectedOption"
        :options="approvalOptions"
        :disabled="!ready"
        label="审批选项"
        @confirm="choose"
      />
      <div v-if="questions.length" class="question-list">
        <div v-if="batch" class="question-progress muted small">
          <span>已确认 {{ confirmedCount }}/{{ batch.length }} · 答完一起提交</span>
          <button
            v-if="confirmedCount"
            type="button"
            class="outline"
            aria-label="修改已确认答案"
            title="修改已确认答案"
            :disabled="!ready"
            @click="draft?.confirmed?.clear()"
          >
            修改
          </button>
        </div>
        <div v-for="q in questions" :key="q.id" class="question">
          <div class="muted small">{{ q.header }}</div>
          <p>{{ q.question }}</p>
          <InteractionOptions
            v-if="q.options?.length"
            v-model:active="candidates[q.id]"
            class="question-choice-group"
            :options="questionOptions(q)"
            :disabled="!ready"
            :answered="batch || deferAnswer ? values[q.id] : undefined"
            :label="q.question"
            @confirm="select(q, $event)"
          />
          <input
            v-if="allowsCustom(q)"
            v-model="values[q.id]"
            :type="q.isSecret ? 'password' : 'text'"
            :disabled="!ready"
            :aria-label="q.header + '：其他操作或答案'"
            placeholder="输入其他操作或答案"
            maxlength="8000"
            @input="customInput(q, $event)"
            @compositionstart="customComposing[q.id] = true"
            @compositionend="customComposing[q.id] = false"
            @keydown="customKey(q, $event)"
            autocomplete="off"
          />
          <small v-else class="muted">此问题仅支持所列选项。</small>
          <button
            v-if="draft?.reusable?.[q.id] && !values[q.id]"
            class="outline"
            type="button"
            :disabled="!ready"
            @click="values[q.id] = draft.reusable[q.id]"
          >
            找回之前的答案
          </button>
        </div>
        <button
          v-if="batch || deferAnswer || questions.some(allowsCustom)"
          type="button"
          class="primary"
          :disabled="!ready || !allAnswered"
          @click="submitQuestions"
        >
          {{ submitLabel }}
        </button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.question-progress {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 4px;
}
.request-origin {
  margin-top: 5px;
  padding-left: 17px;
  color: var(--chat-heading);
  font-size: 12px;
  font-weight: 500;
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.request-origin-label,
.request-origin-environment {
  color: var(--muted);
  font-weight: 400;
}
</style>
