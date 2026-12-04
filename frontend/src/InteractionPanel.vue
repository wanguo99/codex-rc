<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, onUpdated, ref, useId, watch } from 'vue'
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
    notificationTitle?: string
    notificationSource?: string
    notificationCount?: number
    quickRequest?: Pending
    requests?: Pending[]
    quickAnswerDisabled?: boolean
  }>(),
  { dock: true, automatic: false },
)
const emit = defineEmits<{ close: []; quickAnswer: [key: string, answer: Answer] }>()
const element = ref<HTMLElement | null>(null)
const host = ref<HTMLElement | null>(null)
const banner = ref<HTMLButtonElement | null>(null)
const expanded = ref(!props.automatic)
const contentId = useId()
const maxHeight = ref<number | null>(null)
const dockBottom = ref(8)
const dockLeft = ref<number | null>(null)
const dockWidth = ref<number | null>(null)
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
const tone = computed(() => {
  const tones = (props.requests ?? (props.quickRequest ? [props.quickRequest] : [])).map(interactionTone)
  return tones.includes('danger') ? 'danger' : tones.includes('permission') ? 'permission' : 'ordinary'
})
const toneLabel = computed(() =>
  tone.value === 'danger' ? '高风险' : tone.value === 'permission' ? '权限' : '常规',
)
const approvalPreview = computed(() => {
  const r = approval.value
  if (!r) return ''
  if (r.contextIncomplete) return '审批上下文不完整，不能同意。'
  const text = [
    r.command && '命令：' + r.command,
    r.fileChanges && '文件：' + r.fileChanges,
    r.grantRoot && '写入范围：' + r.grantRoot,
    r.networkContext && '网络：' + JSON.stringify(r.networkContext),
    r.permissions && '权限：' + JSON.stringify(r.permissions),
    r.cwd && '目录：' + r.cwd,
    r.reason && '原因：' + r.reason,
  ]
    .filter(Boolean)
    .join(' · ')
    .replace(/\s+/g, ' ')
  const chars = Array.from(text)
  return chars.length > 110 || r.diff ? chars.slice(0, 110).join('') + '… · 展开查看详情' : text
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
  const chars = Array.from(text)
  return chars.length > 140 ? chars.slice(0, 140).join('') + '… · 展开查看详情' : text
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

const overlayStyle = computed(() =>
  props.dock && maxHeight.value !== null
    ? {
        '--interaction-max-height': maxHeight.value + 'px',
        '--interaction-bottom': dockBottom.value + 'px',
        '--interaction-left': dockLeft.value + 'px',
        '--interaction-width': dockWidth.value + 'px',
      }
    : undefined,
)
let previousOutside: HTMLElement | null = null
let observedEditor: HTMLElement | null = null
let observer: ResizeObserver | undefined
let frame = 0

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
function editor() {
  return (
    [
      ...document.querySelectorAll<HTMLElement>('.composer .composer-input, .catalog-chat .composer-input'),
    ].find((el) => {
      const r = el.getBoundingClientRect()
      return r.width > 0 && r.height > 0
    }) ?? null
  )
}
function updateBounds() {
  if (!props.dock || !host.value) return
  const current = editor()
  if (observedEditor !== current) {
    if (observedEditor) observer?.unobserve(observedEditor)
    observedEditor = current
    if (current) observer?.observe(current)
  }
  const vp = window.visualViewport
  const visual = vp && Math.abs(vp.scale - 1) < 0.01 ? vp : null
  const visualTop = visual?.offsetTop ?? 0
  const visualLeft = visual?.offsetLeft ?? 0
  const visualBottom = visualTop + (visual?.height ?? innerHeight)
  const visualRight = visualLeft + (visual?.width ?? innerWidth)
  const rect = current?.getBoundingClientRect()
  const bottomEdge = Math.min(visualBottom, rect?.top ?? visualBottom) - 8
  const leftEdge = Math.max(visualLeft + 8, rect?.left ?? visualLeft + 8)
  const rightEdge = Math.min(visualRight - 8, rect?.right ?? visualRight - 8)
  const width = Math.max(0, Math.min(560, rightEdge - leftEdge))
  // Anchor above the visible composer. Growing or expanding the panel uses
  // space above this edge without moving the transcript or the input.
  dockBottom.value = Math.ceil(innerHeight - bottomEdge)
  dockLeft.value = Math.round(leftEdge + (rightEdge - leftEdge - width) / 2)
  dockWidth.value = Math.floor(width)
  maxHeight.value = Math.max(0, Math.min(500, Math.floor(bottomEdge - visualTop - 8)))
}
function scheduleBounds() {
  if (!props.dock || frame) return
  frame = requestAnimationFrame(() => {
    frame = 0
    updateBounds()
  })
}
async function expand(focus = true) {
  expanded.value = true
  await nextTick()
  updateBounds()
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
  scheduleBounds()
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
onMounted(() => {
  if (!props.dock) return
  observer = new ResizeObserver(scheduleBounds)
  observer.observe(document.documentElement)
  document.addEventListener('focusin', focusOutside)
  window.addEventListener('resize', scheduleBounds)
  window.addEventListener('scroll', scheduleBounds, true)
  window.visualViewport?.addEventListener('resize', scheduleBounds)
  window.visualViewport?.addEventListener('scroll', scheduleBounds)
  scheduleBounds()
})
onUpdated(scheduleBounds)
onBeforeUnmount(() => {
  observer?.disconnect()
  cancelAnimationFrame(frame)
  document.removeEventListener('focusin', focusOutside)
  window.removeEventListener('resize', scheduleBounds)
  window.removeEventListener('scroll', scheduleBounds, true)
  window.visualViewport?.removeEventListener('resize', scheduleBounds)
  window.visualViewport?.removeEventListener('scroll', scheduleBounds)
})
defineExpose({ element, expand })
</script>
<template>
  <component
    :is="dock ? 'aside' : 'div'"
    ref="host"
    :class="[
      dock ? 'interaction-dock-host' : 'central-inline-interaction',
      hostClass,
      { 'interaction-expanded': dock && expanded },
    ]"
    :style="overlayStyle"
    :data-tone="dock ? tone : undefined"
  >
    <section
      ref="element"
      :class="[dock ? 'dialog interaction-dock' : 'central-interaction-inline', panelClass]"
      :role="dock ? 'region' : 'group'"
      :aria-label="title"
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
            <small :title="notificationSource || subtitle"
              >{{ notificationSource || subtitle
              }}<template v-if="(notificationCount ?? 0) > 1"> · {{ notificationCount }} 项</template></small
            >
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
        <slot />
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
