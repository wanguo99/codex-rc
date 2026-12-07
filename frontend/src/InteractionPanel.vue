<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from 'vue'
import { focusPendingAction } from './interactionFocus'
import { interactionTone } from './interactionTone'
import type { Pending, Answer } from './types'

const props = withDefaults(
  defineProps<{
    title: string
    subtitle: string
    closeLabel: string
    hostClass?: string
    panelClass?: string
    disabled?: boolean
    dock?: boolean
    automatic?: boolean
    stacked?: boolean
    accessibleLabel?: string
    notificationTitle?: string
    notificationSource?: string
    quickRequest?: Pending
    quickAnswerDisabled?: boolean
  }>(),
  { dock: true, automatic: false },
)
const emit = defineEmits<{ close: []; quickAnswer: [key: string, answer: Answer] }>()
const element = ref<HTMLElement | null>(null)
const banner = ref<HTMLButtonElement | null>(null)
const expanded = ref(!props.automatic || !!props.stacked)
const contentId = useId()
const approval = computed(() => {
  const r = props.quickRequest
  if (
    !r ||
    ![
      'item/commandExecution/requestApproval',
      'item/fileChange/requestApproval',
      'item/permissions/requestApproval',
    ].includes(r.method)
  )
    return null
  return r
})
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
  tone.value === 'danger' ? '高风险' : tone.value === 'permission' ? '权限' : '常规',
)
const approvalPreview = computed(() => {
  const r = approval.value
  if (!r) return ''
  if (r.contextIncomplete) return '审批上下文不完整，不能同意。'
  let truncated = false
  const parts: string[] = []
  let remaining = 440
  function append(prefix: string, value?: string) {
    if (!value) return
    if (remaining <= 0) {
      truncated = true
      return
    }
    const fragment = (prefix + value.slice(0, remaining)).slice(0, remaining)
    if (prefix.length + value.length > remaining) truncated = true
    parts.push(fragment)
    remaining -= fragment.length
  }
  append('命令：', r.command)
  append('文件：', r.fileChanges)
  append('写入范围：', r.grantRoot)
  if (r.networkContext && remaining > 0) append('网络：', JSON.stringify(r.networkContext))
  else if (r.networkContext) truncated = true
  if (r.permissions && remaining > 0) append('权限：', JSON.stringify(r.permissions))
  else if (r.permissions) truncated = true
  append('目录：', r.cwd)
  append('原因：', r.reason)
  // Bound the work before whitespace normalization and Unicode iteration.
  const chars = Array.from(parts.join(' · ').replace(/\s+/g, ' '))
  return truncated || chars.length > 110 || r.diff
    ? chars.slice(0, 110).join('') + '… · 展开查看详情'
    : chars.join('')
})
// A single question may be answered directly with an actual upstream option.
const quickQuestion = computed(() => {
  const r = props.quickRequest
  if (
    !r ||
    !['item/tool/requestUserInput', 'agentMessage/asyncQuestion'].includes(r.method) ||
    r.questions?.length !== 1 ||
    r.contextIncomplete
  )
    return null
  const q = r.questions[0]
  const options = q.options ?? []
  // Keep the notification compact. Long or multiple questions still use
  // the complete expanded form rather than inventing or dropping options.
  return options.length > 0 && options.length <= 4 && options.every((o) => Array.from(o.label).length <= 24)
    ? q
    : null
})
const questionPreview = computed(() => {
  const text = quickQuestion.value?.question ?? ''
  const chars = Array.from(text.slice(0, 560))
  return text.length > 560 || chars.length > 140 ? chars.slice(0, 140).join('') + '… · 展开查看详情' : text
})
function optionIcon(label: string) {
  const normalized = label.trim().toLowerCase()
  if (['同意', '允许', '是', '确认', 'accept', 'allow', 'yes', 'agree', 'ok'].includes(normalized))
    return '✅'
  if (
    ['拒绝', '否', '不同意', '不允许', '取消', 'decline', 'reject', 'no', 'deny', 'cancel'].includes(
      normalized,
    )
  )
    return '❌'
  return ''
}
const quickDisabled = computed(
  () =>
    !!props.quickAnswerDisabled || !!props.quickRequest?.submitted || !!props.quickRequest?.responseDisabled,
)
function quickAnswer(choice: string) {
  const r = approval.value
  if (!r || quickDisabled.value || !r.options.includes(choice)) return
  if (choice === 'accept' ? !canQuickAccept.value : choice !== rejection.value) return
  emit('quickAnswer', r.key, { choice })
}
function quickQuestionAnswer(value: string) {
  const r = props.quickRequest,
    question = quickQuestion.value
  if (!r || !question || quickDisabled.value || !question.options?.some((o) => o.label === value)) return
  emit('quickAnswer', r.key, { answers: { [question.id]: [value] } })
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
async function collapse(restore = true) {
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
watch(
  () => props.automatic,
  (value, before) => {
    if (before && !value) void expand(false)
  },
)
watch(
  () => props.stacked,
  (value) => {
    if (value) void expand(false)
  },
)
onMounted(() => {
  if (props.dock) document.addEventListener('focusin', focusOutside)
})
onBeforeUnmount(() => document.removeEventListener('focusin', focusOutside))
defineExpose({ element, expand })
</script>
<template>
  <component
    :is="dock ? 'aside' : 'div'"
    :class="[
      dock ? 'interaction-dock-host' : 'central-inline-interaction',
      hostClass,
      { 'interaction-expanded': dock && expanded },
    ]"
    :data-tone="dock ? tone : undefined"
  >
    <section
      ref="element"
      :class="[dock ? 'dialog interaction-dock' : 'central-interaction-inline', panelClass]"
      :role="dock ? 'region' : 'group'"
      :aria-label="accessibleLabel ?? title"
      :tabindex="dock ? -1 : undefined"
      @focusin="rememberFocus"
    >
      <div v-if="dock && !expanded" class="interaction-banner">
        <button
          ref="banner"
          type="button"
          class="interaction-banner-main"
          aria-label="展开待处理交互"
          :aria-describedby="contentId + '-summary'"
          :aria-controls="contentId"
          aria-expanded="false"
          @click="expand()"
        >
          <span class="red-dot" aria-hidden="true"></span>
          <span :id="contentId + '-summary'" class="interaction-banner-copy">
            <strong class="interaction-banner-title" aria-live="polite">{{
              notificationTitle || title
            }}</strong>
            <small :title="notificationSource || subtitle">{{ notificationSource || subtitle }}</small>
          </span>
          <span class="interaction-tone-label">{{ toneLabel }}</span>
          <svg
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
        <button
          type="button"
          class="dialog-close icon-btn"
          :aria-label="closeLabel"
          :title="closeLabel"
          :disabled="disabled"
          @click="emit('close')"
        >
          ×
        </button>
      </div>
      <div
        v-if="dock && !expanded && approval && (hasAccept || rejection)"
        class="interaction-banner-actions"
      >
        <p v-if="approvalPreview" class="interaction-banner-context">{{ approvalPreview }}</p>
        <div class="interaction-banner-buttons">
          <button
            v-if="rejection"
            type="button"
            class="outline"
            :disabled="quickDisabled"
            @click="quickAnswer(rejection)"
          >
            <span class="banner-choice-icon" aria-hidden="true">❌</span
            >{{ rejection === 'cancel' ? '拒绝并中断' : '拒绝' }}
          </button>
          <button
            v-if="hasAccept"
            type="button"
            class="primary"
            :disabled="quickDisabled || !canQuickAccept"
            @click="quickAnswer('accept')"
          >
            <span class="banner-choice-icon" aria-hidden="true">✅</span>同意本次
          </button>
        </div>
      </div>
      <div v-if="dock && !expanded && quickQuestion" class="interaction-banner-actions">
        <p class="interaction-banner-context">{{ questionPreview }}</p>
        <div class="interaction-banner-buttons">
          <button
            v-for="option in quickQuestion.options"
            :key="option.label"
            type="button"
            :class="optionIcon(option.label) === '✅' ? 'primary' : 'outline'"
            :aria-label="option.label"
            :title="option.description || option.label"
            :disabled="quickDisabled"
            @click="quickQuestionAnswer(option.label)"
          >
            <span v-if="optionIcon(option.label)" class="banner-choice-icon" aria-hidden="true">{{
              optionIcon(option.label)
            }}</span>{{ option.label }}
          </button>
        </div>
      </div>
      <header v-if="dock && expanded" class="dialog-header">
        <div>
          <h2>
            {{ title }} <span class="interaction-tone-label">{{ toneLabel }}</span>
          </h2>
          <p class="muted small">{{ subtitle }}</p>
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
          <button
            type="button"
            class="dialog-close icon-btn"
            :aria-label="closeLabel"
            :title="closeLabel"
            :disabled="disabled"
            @click="emit('close')"
          >
            ×
          </button>
        </div>
      </header>
      <div
        v-show="!dock || expanded"
        :id="contentId"
        :class="dock ? 'dialog-body' : 'central-interaction-content'"
      >
        <slot v-if="!dock || expanded" />
      </div>
      <footer v-if="dock && expanded" class="dialog-footer">
        <small class="muted">仅手动操作才会提交响应 · 面板内 Esc 关闭</small>
      </footer>
    </section>
  </component>
</template>

<style scoped>
.central-interaction-dialog .dialog-header,
.central-interaction-dialog .dialog-footer {
  flex: none;
}
.central-interaction-dialog .dialog-body,
.central-interaction-content {
  min-height: 0;
  overflow-y: auto;
  overscroll-behavior: contain;
}
.central-inline-interaction {
  min-width: 0;
  max-height: min(42vh, 320px);
  overflow: auto;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: 8px;
}
.central-interaction-dialog .dialog-body {
  overflow-wrap: anywhere;
}
@media (max-width: 760px) {
  .central-interaction-dialog .dialog-header,
  .central-interaction-dialog .dialog-body,
  .central-interaction-dialog .dialog-footer {
    padding: 8px 10px;
  }
}
</style>
