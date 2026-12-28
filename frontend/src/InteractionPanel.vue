<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { focusPendingAction } from './interactionFocus'
import { interactionTone } from './interactionTone'
import { approvalSummary, isApprovalRequest } from './approvalPresentation'
import { interactionIssue, questionSummary } from './domain/interactionWindows'
import InteractionCloseButton from './InteractionCloseButton.vue'
import type { Pending, Answer } from './types'

const props = withDefaults(
  defineProps<{
    title: string
    subtitle: string
    disabled?: boolean
    dock?: boolean
    accessibleLabel?: string
    notificationTitle?: string
    quickRequest?: Pending
    quickAnswerDisabled?: boolean
    statusText?: string
  }>(),
  { dock: true },
)
const emit = defineEmits<{
  close: []
  quickAnswer: [key: string, answer: Answer]
  panelMode: [mode: 'answer' | 'approval' | null]
}>()
const element = ref<HTMLElement | null>(null)
const banner = ref<HTMLButtonElement | null>(null)
const expanded = ref(false)
const detailsRequested = ref(false)
const contentId = useId()
const approval = computed(() => (isApprovalRequest(props.quickRequest) ? props.quickRequest : null))
const rejection = computed(() =>
  approval.value?.options.includes('decline')
    ? 'decline'
    : approval.value?.options.includes('cancel')
      ? 'cancel'
      : '',
)
const hasAccept = computed(() => !!approval.value?.options.includes('accept'))
const canQuickAccept = computed(() => hasAccept.value && !approval.value?.contextIncomplete)
const tone = computed(() => interactionTone(props.quickRequest))
const toneLabel = computed(() =>
  tone.value === 'danger' ? '高风险' : tone.value === 'permission' ? '权限' : '',
)
const approvalPreview = computed(() => approvalSummary(approval.value ?? undefined))
const questionPreview = computed(() => questionSummary(props.quickRequest))
const questionAction = computed(() => {
  const questions = props.quickRequest?.questions
  if (!questions?.length) return ''
  return questions.some((item) => item.isOther || !item.options?.length) ? '输入' : '查看'
})
const panelMode = computed(() => {
  if (!props.dock || !expanded.value) return null
  if (approval.value) return 'approval'
  return questionAction.value === '输入' ? 'answer' : null
})
watch(panelMode, (mode) => emit('panelMode', mode))
const quickDisabled = computed(
  () =>
    !!props.quickAnswerDisabled ||
    !props.quickRequest ||
    !!interactionIssue(props.quickRequest) ||
    !!props.quickRequest.submitted ||
    !!props.quickRequest.responseDisabled,
)
function quickAnswer(choice: string) {
  const r = approval.value
  if (!r || quickDisabled.value || !r.options.includes(choice)) return
  if (choice === 'accept' ? !canQuickAccept.value : choice !== rejection.value) return
  emit('quickAnswer', r.key, { choice })
}
function dismiss() {
  if (props.quickRequest && !props.quickAnswerDisabled)
    emit('quickAnswer', props.quickRequest.key, { dismiss: true })
}

let previousOutside: HTMLElement | null = null

function rememberFocus(event: FocusEvent) {
  const previous = event.relatedTarget
  if (
    previous instanceof HTMLElement &&
    previous.isConnected &&
    previous !== document.body &&
    !element.value?.contains(previous)
  )
    previousOutside = previous
}
async function expand(focus = true) {
  expanded.value = true
  await nextTick()
  if (focus && element.value) {
    element.value.focus({ preventScroll: true })
    focusPendingAction(element.value, false)
  }
}
async function expandDetails() {
  detailsRequested.value = true
  await expand(false)
  element.value
    ?.querySelector<HTMLElement>('.request-approval-details summary')
    ?.focus({ preventScroll: true })
}
async function collapse(restore = true) {
  detailsRequested.value = false
  expanded.value = false
  if (!restore) return
  await nextTick()
  if (
    previousOutside?.isConnected &&
    previousOutside.getClientRects().length &&
    !previousOutside.closest('[inert]')
  )
    previousOutside.focus({ preventScroll: true })
  else banner.value?.focus({ preventScroll: true })
}
function focusOutside(event: FocusEvent) {
  if (!props.dock || !expanded.value || !(event.target instanceof HTMLElement)) return
  if (
    event.target.closest('.composer .composer-input, .catalog-chat .composer-input') &&
    !element.value?.contains(event.target)
  )
    void collapse(false)
}
function focusPreview() {
  const target = banner.value ?? element.value
  target?.focus({ preventScroll: true })
}
// In a list of inline requests, the cards above the open one can wrap on
// rotation. Align only the last opened card, without scrolling the page.
let inlineObserver: ResizeObserver | undefined
function followInlineReview(event: Event) {
  const details = event.target
  if (props.dock || !(details instanceof HTMLDetailsElement) || !details.open) return
  inlineObserver?.disconnect()
  const card = details.closest<HTMLElement>('.request-card')
  if (!card || card.matches(':only-of-type')) return
  const list = event.currentTarget as HTMLElement
  inlineObserver = new ResizeObserver((_, observer) => {
    if (!details.open || !list.contains(details)) {
      observer.disconnect()
      if (inlineObserver === observer) inlineObserver = undefined
      return
    }
    const bounds = list.getBoundingClientRect()
    const active = card.getBoundingClientRect()
    if (active.top < bounds.top || active.bottom > bounds.bottom) list.scrollTop += active.top - bounds.top
  })
  inlineObserver.observe(list)
  inlineObserver.observe(card)
}
onMounted(() => {
  if (!props.dock) return
  document.addEventListener('focusin', focusOutside)
  const active = document.activeElement
  if (
    !document.hidden &&
    (active === document.body ||
      (active instanceof HTMLTextAreaElement &&
        active.matches('.composer-editor textarea:not([data-composing])') &&
        !active.value))
  )
    element.value
      ?.querySelector<HTMLElement>('.interaction-banner-buttons .primary:enabled')
      ?.focus({ preventScroll: true })
})
onBeforeUnmount(() => {
  inlineObserver?.disconnect()
  document.removeEventListener('focusin', focusOutside)
})
defineExpose({ element, focusPreview })
</script>
<template>
  <component
    :is="dock ? 'aside' : 'div'"
    :class="[
      dock ? 'interaction-dock-host' : 'inline-interaction',
      { 'interaction-expanded': dock && expanded },
    ]"
    :data-tone="dock ? tone : undefined"
  >
    <section
      ref="element"
      :class="[
        dock ? 'dialog interaction-dock quick-dialog' : 'inline-interaction-panel',
        { 'interaction-approval': panelMode === 'approval' },
      ]"
      :role="dock ? 'region' : 'group'"
      :aria-label="accessibleLabel ?? title"
      :tabindex="dock ? -1 : undefined"
      @focusin="rememberFocus"
    >
      <div v-if="dock && !expanded" class="interaction-banner">
        <div class="interaction-banner-summary">
          <span class="red-dot" aria-hidden="true"></span>
          <span :id="contentId + '-summary'" class="interaction-banner-copy">
            <strong class="interaction-banner-title" aria-live="polite">{{
              notificationTitle || title
            }}</strong>
            <small v-if="questionPreview">{{ questionPreview }}</small>
          </span>
          <span v-if="toneLabel" class="interaction-tone-label">{{ toneLabel }}</span>
          <button
            ref="banner"
            type="button"
            class="interaction-banner-main"
            :aria-label="
              questionAction
                ? undefined
                : [quickRequest?.title, notificationTitle || title, toneLabel, '展开待处理交互']
                    .filter(Boolean)
                    .join(' ')
            "
            :aria-describedby="questionAction ? contentId + '-summary' : undefined"
            :aria-controls="contentId"
            aria-expanded="false"
            @click="expand()"
          >
            <span v-if="questionAction" class="interaction-question-action">{{ questionAction }}</span>
            <svg
              v-else
              class="interaction-banner-chevron"
              viewBox="0 0 20 20"
              fill="none"
              stroke="currentColor"
              stroke-width="1.7"
              aria-hidden="true"
            >
              <path d="m5 8 5 5 5-5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
        </div>
        <InteractionCloseButton
          :request="quickRequest"
          :disabled="disabled"
          :dismiss-disabled="quickAnswerDisabled"
          @close="emit('close')"
          @dismiss="dismiss"
        />
      </div>
      <p v-if="dock && !expanded && statusText" class="interaction-submit-status muted small" role="status">
        {{ statusText }}
      </p>
      <div v-if="dock && !expanded && approval" class="interaction-banner-actions">
        <p v-if="approvalPreview" class="interaction-banner-context">{{ approvalPreview }}</p>
        <div class="interaction-banner-buttons">
          <button type="button" class="outline" @click="expandDetails">查看详情</button>
          <button
            v-if="rejection"
            type="button"
            class="outline"
            :disabled="quickDisabled"
            @click="quickAnswer(rejection)"
          >
            {{
              approval.approvalKind === 'mcpTool'
                ? '取消调用'
                : rejection === 'cancel'
                  ? '拒绝并中断'
                  : '拒绝'
            }}
          </button>
          <button
            v-if="hasAccept"
            type="button"
            class="primary"
            :disabled="quickDisabled || !canQuickAccept"
            @keydown.enter="($event.repeat || $event.isComposing) && $event.preventDefault()"
            @click="quickAnswer('accept')"
          >
            同意本次
          </button>
        </div>
      </div>
      <header v-if="dock && expanded" class="dialog-header">
        <div>
          <h2>
            {{ approval?.title || title }}
            <span v-if="toneLabel" class="interaction-tone-label">{{ toneLabel }}</span>
          </h2>
          <p class="muted small" :title="subtitle">{{ subtitle }}</p>
        </div>
        <div class="interaction-header-actions">
          <button
            type="button"
            class="icon-btn"
            aria-label="收起交互面板"
            title="收起交互面板"
            :aria-controls="contentId"
            aria-expanded="true"
            @click="collapse()"
          >
            <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
              <path d="m5 12 5-5 5 5" stroke-linecap="round" stroke-linejoin="round" />
            </svg>
          </button>
          <InteractionCloseButton
            :request="quickRequest"
            :disabled="disabled"
            :dismiss-disabled="quickAnswerDisabled"
            @close="emit('close')"
            @dismiss="dismiss"
          />
        </div>
      </header>
      <div
        v-show="!dock || expanded"
        :id="contentId"
        :class="dock ? 'dialog-body' : 'inline-interaction-body'"
        @toggle.capture="followInlineReview"
      >
        <p v-if="dock && expanded && disabled" class="muted small" role="status">正在提交…</p>
        <slot v-if="!dock || expanded" :open-details="detailsRequested" />
      </div>
      <footer v-if="dock && expanded" class="dialog-footer">
        <small class="muted">仅手动操作才会提交响应 · 面板内 Esc 收起</small>
      </footer>
    </section>
  </component>
</template>

<style scoped>
.inline-interaction-body {
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.inline-interaction {
  min-width: 0;
  min-height: 0;
  max-height: min(42dvh, 320px);
  overflow: auto;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.inline-interaction:has(.request-approval-details[open]),
.inline-interaction-panel:has(.request-approval-details[open]),
.inline-interaction-body:has(.request-approval:only-of-type) {
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.inline-interaction:has(.request-approval-details[open]) {
  max-height: min(46dvh, 300px);
}
/* With multiple requests the list scrolls between cards. Each expanded
   approval fits the actual height remaining after the composer and status. */
.inline-interaction:has(.request-card ~ .request-card):has(.request-approval-details[open]) {
  container-type: size;
  height: 46dvh;
}
.inline-interaction-body :deep(.request-approval) {
  padding: 4px 8px;
}
.inline-interaction-body :deep(.request-heading) {
  flex-wrap: nowrap;
}
.inline-interaction-body :deep(.request-heading strong) {
  flex: 1;
  overflow-wrap: anywhere;
}
.inline-interaction-body :deep(.request-heading button) {
  flex: none;
}
@media (max-width: 389px) {
  .inline-interaction-body :deep(.request-card:not(.submitted) .request-caption) {
    display: none;
  }
}
.inline-interaction-body :deep(.request-approval:not(:only-of-type):has(details[open])) {
  max-height: 100cqh;
}
.inline-interaction-body :deep(.request-approval:last-child) {
  margin-bottom: 0;
}
.inline-interaction-body :deep(.request-approval .request-origin) {
  display: none;
}
@media (max-height: 400px) {
  .inline-interaction-body :deep(.request-approval:has(details[open]) .request-heading) {
    display: none;
  }
  .inline-interaction-body :deep(.request-approval-details[open] summary::before) {
    content: attr(data-title) ' · ';
  }
  .inline-interaction-body :deep(.request-approval-details summary) {
    position: static;
    padding-block: 2px;
  }
  .inline-interaction-body :deep(.request-approval),
  .inline-interaction:has(.request-approval-details[open]) {
    padding-block: 1px;
  }
}
</style>
