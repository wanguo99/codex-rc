<script setup lang="ts">
import { computed, ref, watch } from 'vue'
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
  swipe?: { open: boolean; disabled?: boolean }
  tags: SessionTag[]
  unread: boolean
  initials: string
  project: string
  statusText: string
  clockReady: boolean
  clockScope: string
  lookupTime: (thread: ThreadSummary, archived?: boolean) => Promise<number | null>
  menuOpen: boolean
  menuLabel?: string
  menuDisabled?: boolean
  scopedKey?: string
  reorderable: boolean
  dragging: boolean
  dropPosition?: 'before' | 'after'
}>()
const emit = defineEmits<{
  select: []
  batchToggle: [checked: boolean]
  quick: [MouseEvent]
  menu: [MouseEvent]
  dragStart: [PointerEvent]
  dragMove: [PointerEvent]
  dragEnd: [PointerEvent]
  dragCancel: [PointerEvent]
  reorder: [number]
  swipe: [boolean]
  mark: [SessionQuickAction]
}>()

const actionWidth = 174
const offset = ref<number | null>(null)
const swiping = ref(false)
const shift = computed(() => offset.value ?? (props.swipe?.open ? actionWidth : 0))
let gesture: { id: number; x: number; y: number; start: number; horizontal: boolean } | null = null
let suppressClickUntil = 0
function startSwipe(event: PointerEvent) {
  if (!props.swipe || props.batch || props.dragging || event.pointerType !== 'touch' || !event.isPrimary)
    return
  gesture = {
    id: event.pointerId,
    x: event.clientX,
    y: event.clientY,
    start: props.swipe.open ? actionWidth : 0,
    horizontal: false,
  }
}
function moveSwipe(event: PointerEvent) {
  const current = gesture
  if (!current || current.id !== event.pointerId) return
  const dx = event.clientX - current.x,
    dy = event.clientY - current.y
  if (!current.horizontal) {
    if (Math.abs(dy) > 12 && Math.abs(dy) >= Math.abs(dx)) {
      gesture = null
      return
    }
    if (Math.abs(dx) < 12 || Math.abs(dx) < Math.abs(dy) * 1.25 || (dx > 0 && current.start === 0)) return
    current.horizontal = true
    swiping.value = true
    try {
      ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
    } catch {
      /* Synthetic or already cancelled pointer. */
    }
  }
  if (event.cancelable) event.preventDefault()
  offset.value = Math.max(0, Math.min(actionWidth, current.start - dx))
}
function finishSwipe(event: PointerEvent, cancel = false) {
  const current = gesture
  if (!current || current.id !== event.pointerId) return
  gesture = null
  if (current.horizontal) {
    suppressClickUntil = performance.now() + 350
    if (!cancel) {
      const dx = event.clientX - current.x
      emit('swipe', current.start ? dx < 35 : dx < -35)
    }
  }
  offset.value = null
  swiping.value = false
}
function clickRow() {
  if (performance.now() < suppressClickUntil) return
  if (props.swipe?.open) {
    emit('swipe', false)
    return
  }
  if (props.batch) {
    if (!props.batch.disabled) emit('batchToggle', !props.batch.checked)
  } else emit('select')
}
function mark(action: SessionQuickAction) {
  if (
    !props.swipe?.open ||
    props.swipe.disabled ||
    (action === 'hidden' && props.thread.needsAttention && !props.hidden)
  )
    return
  emit('swipe', false)
  emit('mark', action)
}
function closeSwipe(event: KeyboardEvent) {
  if (!props.swipe?.open) return
  event.preventDefault()
  event.stopPropagation()
  emit('swipe', false)
}
watch(
  () => !!props.swipe,
  (enabled) => {
    if (!enabled) {
      gesture = null
      offset.value = null
      swiping.value = false
    }
  },
)
</script>
<template>
  <div
    class="thread-entry"
    :data-thread-id="thread.id"
    :data-session-key="scopedKey"
    :style="swipe ? { '--swipe-shift': shift + 'px', '--swipe-width': actionWidth + 'px' } : undefined"
    @keydown.esc="closeSwipe"
    :class="{
      selected,
      'batch-selecting': !!batch,
      'batch-selected': batch?.checked,
      'session-dragging': dragging,
      'drop-before': dropPosition === 'before',
      'drop-after': dropPosition === 'after',
      'swipe-enabled': !!swipe,
      'swipe-revealed': shift > 0,
      'swipe-moving': swiping,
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
      @pointerdown="startSwipe"
      @pointermove="moveSwipe"
      @pointerup="finishSwipe($event)"
      @pointercancel="finishSwipe($event, true)"
      @lostpointercapture="finishSwipe($event, true)"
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
    <div class="row-tools" :inert="swipe?.open">
      <button
        v-if="reorderable && !batch"
        type="button"
        class="session-drag-handle"
        :aria-label="'拖动排序 ' + thread.title"
        title="拖动排序（也可用上下方向键）"
        @pointerdown="emit('dragStart', $event)"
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
        @click="emit('quick', $event)"
      >
        ↵</button
      ><button
        v-if="!batch"
        class="row-more"
        title="会话管理"
        aria-haspopup="dialog"
        :aria-expanded="menuOpen"
        :disabled="menuDisabled"
        :aria-label="menuLabel ?? '管理 ' + thread.title"
        @click="emit('menu', $event)"
      >
        <MoreDots />
      </button>
    </div>
    <div v-if="swipe" class="swipe-actions" :inert="!swipe.open" :aria-hidden="!swipe.open">
      <div class="swipe-action-track">
        <button type="button" class="swipe-todo" :disabled="swipe.disabled" @click="mark('todo')">
          {{ todo ? '取消待办' : '待办' }}
        </button>
        <button type="button" class="swipe-pin" :disabled="swipe.disabled" @click="mark('pin')">
          {{ pinned ? '取消置顶' : '置顶' }}
        </button>
        <button
          type="button"
          class="swipe-hide"
          :disabled="swipe.disabled || (thread.needsAttention && !hidden)"
          :title="thread.needsAttention && !hidden ? '等待交互的会话不能隐藏' : undefined"
          @click="mark('hidden')"
        >
          {{ hidden ? '取消隐藏' : '隐藏' }}
        </button>
      </div>
    </div>
  </div>
</template>
<style scoped>
.swipe-enabled .thread-row {
  touch-action: pan-y pinch-zoom;
}
.swipe-enabled .thread-row,
.swipe-enabled .row-tools {
  transform: translateX(calc(-1 * var(--swipe-shift)));
  transition: transform 150ms ease;
}
.swipe-revealed {
  overflow: hidden;
}
.swipe-actions {
  position: absolute;
  right: 0;
  top: 0;
  bottom: 0;
  width: var(--swipe-shift);
  overflow: hidden;
  transition: width 150ms ease;
}
.swipe-action-track {
  position: absolute;
  right: 0;
  top: 0;
  bottom: 0;
  width: var(--swipe-width);
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.swipe-action-track button {
  padding: 3px;
  border: 0;
  border-radius: 0;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  min-width: 0;
}
.swipe-todo {
  background: #a96017;
}
.swipe-pin {
  background: #3365a2;
}
.swipe-hide {
  background: #566579;
}
.swipe-action-track button:disabled {
  opacity: 0.55;
}
.swipe-moving .thread-row,
.swipe-moving .row-tools,
.swipe-moving .swipe-actions {
  transition: none;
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
@media (prefers-reduced-motion: reduce) {
  .swipe-enabled .thread-row,
  .swipe-enabled .row-tools,
  .swipe-actions {
    transition: none;
  }
}
</style>
