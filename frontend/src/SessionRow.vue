<script setup lang="ts">
import { computed, nextTick, ref, useId } from 'vue'
import type { ThreadSummary } from './types'
import type { SessionStatusTone } from './domain/sessionStatus'
import SessionStatusDot from './SessionStatusDot.vue'
import SessionClock from './SessionClock.vue'
import MoreDots from './MoreDots.vue'
import type { QuickLifecycleAction } from './domain/lifecycle'
type QuickAction = { disabled: boolean }
const props = defineProps<{
  searchExcerpt?: string
  thread: ThreadSummary
  attention: boolean
  inputClock?: number
  statusTone: SessionStatusTone
  selected: boolean
  batch?: { checked: boolean; disabled: boolean }
  pinned: boolean
  quickActions?: { open: boolean; pin?: QuickAction; rename?: QuickAction; delete?: QuickAction }
  actionsLabel?: string
  unread: boolean
  initials: string
  device?: string
  statusText: string
  scopedKey?: string
  reorderable: boolean
  dragging: boolean
  dropPosition?: 'before' | 'after'
}>()
const emit = defineEmits<{
  select: []
  batchToggle: [checked: boolean]
  quick: [MouseEvent]
  dragStart: [PointerEvent]
  dragMove: [PointerEvent]
  dragEnd: [PointerEvent]
  dragCancel: [PointerEvent]
  reorder: [number]
  actionsChange: [boolean]
  clockVisible: [boolean]
  pin: []
  manage: [QuickLifecycleAction, HTMLElement | null]
}>()

const actionsId = useId()
const actionsButton = ref<HTMLButtonElement | null>(null)
const metadata = computed(() => (props.device ? `${props.statusText} · ${props.device}` : props.statusText))
const actionCount = computed(
  () =>
    Number(!!props.quickActions?.pin) +
    Number(!!props.quickActions?.rename) +
    Number(!!props.quickActions?.delete),
)
let pointer: { id: number; x: number; y: number; started: boolean } | null = null
let suppressClick = false
function clickRow(event: MouseEvent) {
  if (suppressClick && event.detail > 0) {
    suppressClick = false
    event.preventDefault()
    return
  }
  suppressClick = false
  if (props.quickActions?.open) {
    emit('actionsChange', false)
    return
  }
  if (props.batch) {
    if (!props.batch.disabled) emit('batchToggle', !props.batch.checked)
  } else emit('select')
}
function closeActions(restore = false) {
  if (!props.quickActions?.open) return
  emit('actionsChange', false)
  if (restore) void nextTick(() => actionsButton.value?.focus({ preventScroll: true }))
}
function pin() {
  const actions = props.quickActions
  if (!actions?.open || !actions.pin || actions.pin.disabled) return
  closeActions(true)
  emit('pin')
}
function manage(kind: QuickLifecycleAction) {
  const actions = props.quickActions
  if (!actions?.open || !actions[kind] || actions[kind].disabled) return
  actionsButton.value?.focus({ preventScroll: true })
  closeActions()
  emit('manage', kind, actionsButton.value)
}
function armDrag(event: PointerEvent) {
  suppressClick = false
  if (!props.reorderable || props.batch || props.quickActions?.open || !event.isPrimary || event.button !== 0)
    return
  // Mouse can drag the full row. Touch/pen starts only on the avatar so a
  // regular vertical scroll elsewhere never becomes a reorder gesture.
  if (
    event.pointerType !== 'mouse' &&
    !(event.target instanceof Element && event.target.closest('.reorder-avatar'))
  )
    return
  const row = event.currentTarget as HTMLElement
  row.setPointerCapture(event.pointerId)
  pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, started: false }
}
function draggingPointer(event: PointerEvent) {
  const state = pointer
  if (!state || state.id !== event.pointerId) return
  if (!state.started) {
    if (!props.reorderable || props.batch || props.quickActions?.open) return
    const dx = Math.abs(event.clientX - state.x),
      dy = Math.abs(event.clientY - state.y)
    if (dy < 6 || (event.pointerType !== 'mouse' && dy < dx)) return
    state.started = true
    suppressClick = true
    emit('dragStart', event)
  }
  emit('dragMove', event)
}
function finishDrag(event: PointerEvent, cancel = false) {
  const state = pointer
  if (!state || state.id !== event.pointerId) return
  pointer = null
  if (state.started) {
    suppressClick = true
    if (cancel) emit('dragCancel', event)
    else emit('dragEnd', event)
  }
}
function reorderKey(event: KeyboardEvent, direction: number) {
  if (!props.reorderable || props.batch || props.quickActions?.open) return
  event.preventDefault()
  event.stopPropagation()
  emit('reorder', direction)
}
function quickClick(event: MouseEvent) {
  closeActions()
  emit('quick', event)
}
function escapeActions(event: KeyboardEvent) {
  if (!props.quickActions?.open) return
  event.preventDefault()
  event.stopPropagation()
  closeActions(true)
}
</script>
<template>
  <div
    class="thread-entry"
    :data-thread-id="thread.id"
    :data-session-key="scopedKey"
    @keydown.esc="escapeActions"
    :class="{
      selected,
      'batch-selecting': !!batch,
      'batch-selected': batch?.checked,
      'session-dragging': dragging,
      'drop-before': dropPosition === 'before',
      'drop-after': dropPosition === 'after',
      'quick-actions-open': quickActions?.open,
    }"
  >
    <label v-if="batch" class="batch-row-check">
      <input
        type="checkbox"
        :aria-label="'选择会话 ' + thread.title"
        :checked="batch.checked"
        :disabled="batch.disabled"
        @change="emit('batchToggle', ($event.target as HTMLInputElement).checked)"
      />
    </label>
    <button
      class="thread-row"
      :class="{ selected, 'row-reorderable': reorderable && !batch }"
      :aria-description="reorderable && !batch ? '拖动排序，也可使用上下方向键' : undefined"
      @pointerdown="armDrag"
      @pointermove="draggingPointer"
      @pointerup="finishDrag($event)"
      @pointercancel="finishDrag($event, true)"
      @lostpointercapture="finishDrag($event, true)"
      @keydown.up="reorderKey($event, -1)"
      @keydown.down="reorderKey($event, 1)"
      @dragstart.prevent
      :aria-current="selected ? 'true' : undefined"
      :aria-pressed="batch?.checked"
      :aria-disabled="batch?.disabled || undefined"
      @click="clickRow"
    >
      <span
        class="avatar"
        :class="{ 'avatar-attention': attention, 'reorder-avatar': reorderable && !batch }"
        :title="reorderable && !batch ? '拖动头像排序' : undefined"
      >
        {{ initials }}<SessionStatusDot class="avatar-status session-avatar-status" :tone="statusTone" />
      </span>
      <span class="thread-text"
        ><span class="thread-title session-title-line"
          ><span v-if="pinned" class="pin-mark" title="已置顶">◆</span>
          <span class="session-title-text" :title="thread.title">{{ thread.title }}</span> </span
        ><span class="thread-meta" :title="metadata">{{ metadata }}</span
        ><span v-if="searchExcerpt" class="thread-preview">消息：{{ searchExcerpt }}</span
        ><span v-else-if="thread.lastMessage?.preview" class="thread-preview"
          >{{ thread.lastMessage.role === 'user' ? '你：' : '' }}{{ thread.lastMessage.preview }}</span
        ></span
      >
      <span class="row-end"
        ><SessionClock
          :time="inputClock ?? thread.lastMessageAt"
          :kind="
            inputClock === undefined
              ? '最后消息'
              : inputClock && inputClock === thread.lastInputAt
                ? '最后输入'
                : '输入排序参考'
          "
          @visible="emit('clockVisible', $event)" />
        <span class="row-badges"
          ><span v-if="unread" class="unread-dot" aria-label="未读消息"></span
          ><span v-if="attention" class="red-dot big" aria-label="等待交互"></span></span
      ></span>
    </button>
    <div class="row-tools">
      <button
        v-if="attention"
        class="quick-key"
        title="不进入会话，快捷处理交互"
        :aria-label="'快捷处理 ' + thread.title"
        @click="quickClick"
      >
        ↵</button
      ><button
        v-if="quickActions && !batch"
        ref="actionsButton"
        type="button"
        class="row-more"
        :title="quickActions.open ? '收起会话快捷操作' : '展开会话快捷操作'"
        :aria-expanded="quickActions.open"
        :aria-controls="quickActions.open ? actionsId : undefined"
        :aria-label="actionsLabel ?? '快捷操作 ' + thread.title"
        @click="emit('actionsChange', !quickActions.open)"
      >
        <MoreDots />
      </button>
      <div
        v-if="quickActions?.open"
        :id="actionsId"
        class="row-quick-actions"
        role="group"
        aria-label="会话快捷功能"
      >
        <button
          v-if="quickActions.pin"
          type="button"
          class="quick-pin"
          :disabled="quickActions.pin.disabled"
          @click="pin"
        >
          {{ pinned ? '取消置顶' : '置顶' }}
        </button>
        <button
          v-if="quickActions.rename"
          type="button"
          class="quick-rename"
          :disabled="quickActions.rename.disabled"
          @click="manage('rename')"
        >
          重命名
        </button>
        <button
          v-if="quickActions.delete"
          type="button"
          class="quick-delete"
          :disabled="quickActions.delete.disabled"
          :title="quickActions.delete.disabled ? '当前状态或连接不允许删除' : '永久删除会话（需确认）'"
          @click="manage('delete')"
        >
          删除
        </button>
      </div>
    </div>
  </div>
</template>
<style scoped>
.quick-actions-open {
  overflow: hidden;
  container-type: inline-size;
  --quick-action-count: v-bind(actionCount);
  --quick-panel-width: min(calc(58px * var(--quick-action-count)), calc(100cqw - 40px));
}
.quick-actions-open .thread-row {
  transform: translateX(calc(-1 * var(--quick-panel-width)));
}
.row-tools {
  position: relative;
}
.row-quick-actions {
  position: absolute;
  right: 100%;
  inset-block: 0;
  width: var(--quick-panel-width);
  display: grid;
  grid-template-columns: repeat(var(--quick-action-count), minmax(0, 1fr));
  z-index: 1;
}
.row-quick-actions button {
  padding: 3px;
  border: 0;
  border-radius: 0;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.15;
  min-width: 0;
}
.quick-pin {
  background: #3365a2;
}
.quick-rename {
  background: #566579;
}
.quick-delete {
  background: #b82435;
}
.row-quick-actions button:disabled {
  opacity: 0.55;
}
</style>
