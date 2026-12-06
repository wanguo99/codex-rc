<script setup lang="ts">
import { nextTick, ref, useId } from 'vue'
import type { ThreadSummary } from './types'
import SessionClock from './SessionClock.vue'
import MoreDots from './MoreDots.vue'
import TagDots from './TagDots.vue'
import type { SessionQuickAction, SessionTag } from './sessionTags'
const props = defineProps<{
  thread: ThreadSummary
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

const actionsId = useId()
const actionsButton = ref<HTMLButtonElement | null>(null)
function clickRow() {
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
function startDrag(event: PointerEvent) {
  closeActions()
  emit('dragStart', event)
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
      :class="{ selected }"
      :aria-current="selected ? 'true' : undefined"
      :aria-pressed="batch?.checked"
      :aria-disabled="batch?.disabled || undefined"
      @click="clickRow"
    >
      <span class="avatar" :class="{ 'avatar-attention': thread.needsAttention }"
        >{{ initials
        }}<span
          class="avatar-status"
          :class="
            thread.needsAttention
              ? 'waiting'
              : thread.status === 'active'
                ? 'running'
                : thread.status === 'notLoaded'
                  ? 'cold'
                  : 'idle'
          "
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
        v-if="reorderable && !batch"
        type="button"
        class="session-drag-handle"
        :aria-label="'拖动排序 ' + thread.title"
        title="拖动排序（也可用上下方向键）"
        @pointerdown="startDrag"
        @pointermove="emit('dragMove', $event)"
        @pointerup="emit('dragEnd', $event)"
        @pointercancel="emit('dragCancel', $event)"
        @lostpointercapture="emit('dragCancel', $event)"
        @keydown.up.prevent="emit('reorder', -1)"
        @keydown.down.prevent="emit('reorder', 1)"
      >
        <svg viewBox="0 0 16 20" fill="currentColor" aria-hidden="true">
          <circle v-for="n in 3" :key="'a' + n" cx="5" :cy="n * 5" r="1.4" />
          <circle v-for="n in 3" :key="'b' + n" cx="11" :cy="n * 5" r="1.4" />
        </svg>
      </button>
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
