<script setup lang="ts">
import { computed, nextTick, ref, useId } from 'vue'
import type { ThreadSummary } from './types'
import { sessionStatusTone } from './domain/sessionStatus'
import SessionClock from './SessionClock.vue'
import MoreDots from './MoreDots.vue'
import TagDots from './TagDots.vue'
import type { SessionQuickAction, SessionTag } from './sessionTags'
const props = defineProps<{
  thread: ThreadSummary
  loaded: boolean | null
  selected: boolean
  batch?: { checked: boolean; disabled: boolean }
  pinned: boolean
  todo?: boolean
  hidden?: boolean
  quickActions?: { open: boolean; disabled: boolean; delete?: { disabled: boolean } }
  actionsLabel?: string
  tags: SessionTag[]
  unread: boolean
  initials: string
  project: string
  statusText: string
  clockReady: boolean
  clockScope: string
  lookupTime: (thread: ThreadSummary, archived?: boolean) => Promise<number | null>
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
  mark: [SessionQuickAction]
  delete: [HTMLElement | null]
}>()

const statusTone = computed(() => sessionStatusTone(props.thread, props.loaded))
const statusLabel = { waiting: '待交互', running: '工作中', idle: '活跃且空闲', cold: '非活跃或状态未知' }
const actionsId = useId()
const actionsButton = ref<HTMLButtonElement | null>(null)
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
function mark(action: SessionQuickAction) {
  if (
    !props.quickActions?.open ||
    props.quickActions.disabled ||
    (action === 'hidden' && props.thread.needsAttention && !props.hidden)
  )
    return
  closeActions(true)
  emit('mark', action)
}
function requestDelete() {
  if (!props.quickActions?.open || !props.quickActions.delete || props.quickActions.delete.disabled) return
  actionsButton.value?.focus({ preventScroll: true })
  closeActions()
  emit('delete', actionsButton.value)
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
      'quick-actions-delete': !!quickActions?.delete,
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
        :class="{ 'avatar-attention': thread.needsAttention, 'reorder-avatar': reorderable && !batch }"
        :title="reorderable && !batch ? '拖动头像排序' : undefined"
        >{{ initials
        }}<span
          class="avatar-status session-avatar-status"
          :class="statusTone"
          :title="statusLabel[statusTone]"
          aria-hidden="true"
        ></span
      ></span>
      <span class="thread-text"
        ><span class="thread-title session-title-line"
          ><span v-if="pinned" class="pin-mark" title="已置顶">◆</span
          ><span v-if="todo" class="session-mark todo" title="已标记为待办">待办</span>
          <span v-if="hidden" class="session-mark hidden" title="已隐藏">隐藏</span>
          <span class="session-title-text" :title="thread.title">{{ thread.title }}</span>
          <TagDots :tags="tags" /></span
        ><span class="thread-project" :title="thread.cwd || project">{{ project }} · {{ statusText }}</span
        ><span v-if="thread.lastMessage?.preview" class="thread-preview"
          >{{ thread.lastMessage.role === 'user' ? '你：' : '' }}{{ thread.lastMessage.preview }}</span
        ></span
      >
      <span class="row-end"
        ><SessionClock :thread="thread" :ready="clockReady" :scope="clockScope" :lookup="lookupTime" />
        <span class="row-badges"
          ><span v-if="unread" class="unread-dot" aria-label="未读消息"></span
          ><span v-if="thread.needsAttention" class="red-dot big" aria-label="等待交互"></span></span
      ></span>
    </button>
    <div class="row-tools">
      <button
        v-if="thread.needsAttention"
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
        <button type="button" class="quick-todo" :disabled="quickActions.disabled" @click="mark('todo')">
          {{ todo ? '取消待办' : '待办' }}
        </button>
        <button type="button" class="quick-pin" :disabled="quickActions.disabled" @click="mark('pin')">
          {{ pinned ? '取消置顶' : '置顶' }}
        </button>
        <button
          type="button"
          class="quick-hide"
          :disabled="quickActions.disabled || (thread.needsAttention && !hidden)"
          :title="thread.needsAttention && !hidden ? '等待交互的会话不能隐藏' : undefined"
          @click="mark('hidden')"
        >
          {{ hidden ? '取消隐藏' : '隐藏' }}
        </button>
        <button
          v-if="quickActions.delete"
          type="button"
          class="quick-delete"
          :disabled="quickActions.delete.disabled"
          :title="quickActions.delete.disabled ? '当前状态或连接不允许删除' : '永久删除会话（需确认）'"
          @click="requestDelete"
        >
          {{ '删除' }}
        </button>
      </div>
    </div>
  </div>
</template>
<style scoped>
.quick-actions-open {
  overflow: hidden;
  container-type: inline-size;
  --quick-panel-width: min(174px, calc(100cqw - 40px));
  --quick-action-count: 3;
}
.quick-actions-open.quick-actions-delete {
  --quick-panel-width: min(232px, calc(100cqw - 40px));
  --quick-action-count: 4;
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
.quick-todo {
  background: #a96017;
}
.quick-pin {
  background: #3365a2;
}
.quick-hide {
  background: #566579;
}
.quick-delete {
  background: #b82435;
}
.row-quick-actions button:disabled {
  opacity: 0.55;
}
.session-mark {
  flex: none;
  font-size: 10px;
  line-height: 1.4;
  padding: 1px 3px;
  border: 1px solid currentColor;
  border-radius: 4px;
  white-space: nowrap;
}
.session-mark.todo {
  color: var(--chat-link);
}
.session-mark.hidden {
  color: var(--muted);
}
</style>
