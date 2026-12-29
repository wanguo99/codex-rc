<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Answer, Pending } from '../../../domain/session'
import type { PendingDraft } from '../../../domain/interactionWindows'
import ApprovalBody from './ApprovalBody.vue'
import InteractionOptions from '../InteractionOptions.vue'
import { approvalSummary, isApprovalRequest, negative, offered } from './approvalPresentation'

const props = defineProps<{
  request: Pending
  draft?: PendingDraft
  collapsed: boolean
  openDetails?: boolean
  disabled: boolean
}>()
const emit = defineEmits<{ answer: [Answer] }>()
const approval = computed(() => isApprovalRequest(props.request))
const preview = computed(() => approvalSummary(props.request))
const detailsOpen = ref(!!props.openDetails || props.request.approvalKind === 'mcpTool')
watch(
  () => props.collapsed,
  (collapsed) => {
    if (collapsed) detailsOpen.value = false
  },
)
watch(
  () => props.openDetails,
  (value) => {
    if (value) detailsOpen.value = true
  },
)
const labels: Record<string, string> = {
  accept: '允许本次',
  acceptForSession: '本会话内允许',
  acceptAlways: '始终允许',
  decline: '拒绝',
  cancel: '拒绝并中断',
}
const approvalOptions = computed(() =>
  props.request.options
    .filter((value) => offered(props.request, value))
    .sort((a, b) => Number(negative(b)) - Number(negative(a)))
    .map((value) => ({
      value,
      label:
        value === 'cancel' && props.request.approvalKind === 'mcpTool'
          ? '取消调用'
          : (labels[value] ?? value),
    })),
)
function defaultChoice() {
  if (props.request.approvalKind === 'mcpTool') return ''
  return !props.draft?.changed && !props.request.contextIncomplete && props.request.options.includes('accept')
    ? 'accept'
    : ''
}
function initialChoice() {
  const saved = props.draft?.choice
  return saved && offered(props.request, saved) ? saved : defaultChoice()
}
const selectedOption = ref(initialChoice())
watch(
  () => props.draft,
  () => {
    selectedOption.value = initialChoice()
  },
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
    if (!offered(props.request, selectedOption.value)) {
      selectedOption.value = defaultChoice()
    }
  },
)
function choose(choice: string) {
  if (!props.disabled && offered(props.request, choice)) emit('answer', { choice })
}
</script>
<template>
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
    :disabled="disabled"
    label="审批选项"
    @confirm="choose"
  />
</template>
