<script setup lang="ts">
import { computed, ref } from 'vue'
import ApprovalSection from './approvals/ApprovalSection.vue'
import QuestionEditor from './questions/QuestionEditor.vue'
import { isApprovalRequest } from './approvals/approvalPresentation'
import type { Answer, Pending, Question } from '../../domain/session'
import { interactionIssue, type PendingDraft } from '../../domain/interactionWindows'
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
  sourceEnvironment: string
  sourceThreadId?: string
}>()
const emit = defineEmits<{ answer: [Answer] }>()
const collapsed = ref(false)
const ready = computed(
  () =>
    !interactionIssue(props.request) &&
    !props.disabled &&
    !props.request.submitted &&
    (!props.request.responseDisabled || props.deferAnswer),
)
const approval = computed(() => isApprovalRequest(props.request))
function toggleCollapsed() {
  collapsed.value = !collapsed.value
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
        ' · ' +
        sourceEnvironment +
        (sourceThreadId ? ' · ID: ' + sourceThreadId : '')
      "
    >
      <span class="request-origin-label">来源会话：</span><span>{{ sourceSession }}</span>
      <span class="request-origin-environment"> · {{ sourceEnvironment }}</span>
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
      <ApprovalSection
        :request="request"
        :draft="draft"
        :collapsed="collapsed"
        :open-details="openDetails"
        :disabled="!ready"
        @answer="emit('answer', $event)"
      />
      <QuestionEditor
        v-if="request.questions?.length"
        :questions="request.questions"
        :batch="batch"
        :draft="draft"
        :disabled="!ready"
        :defer-answer="deferAnswer"
        @answer="emit('answer', $event)"
      />
    </div>
  </section>
</template>

<style scoped>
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
