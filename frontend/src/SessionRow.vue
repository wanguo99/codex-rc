<script setup lang="ts">
import type { ThreadSummary } from './types'
import SessionClock from './SessionClock.vue'
import MoreDots from './MoreDots.vue'
import TagDots from './TagDots.vue'
import type { SessionTag } from './sessionTags'
defineProps<{
  thread: ThreadSummary
  selected: boolean
  batch?: { checked: boolean; disabled: boolean }
  pinned: boolean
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
}>()
</script>
<template>
  <div
    class="thread-entry"
    :data-thread-id="thread.id"
    :data-session-key="scopedKey"
    :class="{
      selected,
      'batch-selecting': !!batch,
      'batch-selected': batch?.checked,
      'session-dragging': dragging,
      'drop-before': dropPosition === 'before',
      'drop-after': dropPosition === 'after',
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
      @click="batch ? !batch.disabled && emit('batchToggle', !batch.checked) : emit('select')"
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
          ><span class="session-title-text" :title="thread.title">{{ thread.title }}</span>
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
  </div>
</template>
