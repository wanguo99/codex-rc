<script setup lang="ts">
import { ref } from 'vue'
import MoreDots from '../MoreDots.vue'
import SessionStatusDot from '../SessionStatusDot.vue'
import type { ThreadSummary } from '../domain/session'
import type { SessionStatusTone } from '../domain/sessionStatus'

defineProps<{
  thread?: Pick<ThreadSummary, 'title'>
  initials: string
  status: string
  statusTone: SessionStatusTone
  quick: boolean
  cold: boolean
  live: boolean
  menuOpen: boolean
  fullscreen: boolean
}>()
const emit = defineEmits<{
  back: []
  fullscreen: []
  quick: [MouseEvent]
  menu: [MouseEvent]
}>()
const back = ref<HTMLButtonElement | null>(null)
const menu = ref<HTMLButtonElement | null>(null)
defineExpose({
  focusBack: () => back.value?.focus({ preventScroll: true }),
  menuButton: () => menu.value,
})
</script>

<template>
  <header class="chat-header">
    <button
      ref="back"
      class="back icon-btn"
      title="返回会话列表"
      aria-label="返回会话列表"
      @click="emit('back')"
    >
      ‹
    </button>
    <div v-if="thread" class="chat-avatar avatar">{{ initials }}</div>
    <div class="chat-heading">
      <h2>{{ thread?.title ?? 'Codex RC' }}</h2>
      <div v-if="thread" class="chat-sub">
        <SessionStatusDot class="status-light session-header-status" :tone="statusTone" />
        <button
          v-if="quick"
          type="button"
          class="header-interaction-link"
          title="查看待处理交互"
          aria-label="查看待处理交互"
          @click="emit('quick', $event)"
        >
          {{ status }}
        </button>
        <span v-else>{{ status }}</span>
        <slot name="source" />
      </div>
      <div v-else class="muted small">选择一个会话开始辅助管理</div>
    </div>
    <div class="header-actions">
      <slot name="mode" />
      <span class="live-label">
        <span class="status-light" :class="{ online: live && !cold }"></span>
        {{ cold ? '历史' : live ? '实时' : '重连中' }}
      </span>
      <button
        v-if="thread"
        type="button"
        class="header-more fullscreen-toggle"
        :title="fullscreen ? '退出全屏' : '窗口内全屏'"
        :aria-label="fullscreen ? '退出全屏' : '窗口内全屏'"
        @click="emit('fullscreen')"
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path v-if="fullscreen" d="M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6" />
          <path v-else d="M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6" />
        </svg>
      </button>
      <button
        v-if="thread"
        ref="menu"
        class="header-more"
        title="当前会话更多操作"
        aria-label="当前会话更多操作"
        aria-haspopup="dialog"
        :aria-expanded="menuOpen"
        @click="emit('menu', $event)"
      >
        <MoreDots />
      </button>
    </div>
  </header>
</template>

<style scoped>
/* Leave room for the session title on a narrow two-pane desktop. */
@media (min-width: 761px) and (max-width: 1100px) {
  :global(.workspace:not(.mobile-layout) .chat-header) {
    padding-inline: 10px;
    gap: 6px;
  }
  :global(.workspace:not(.mobile-layout) .header-actions) {
    gap: 4px;
  }
  :global(.workspace:not(.mobile-layout) .chat-header .chat-avatar),
  :global(.workspace:not(.mobile-layout) .live-label) {
    display: none;
  }
}
</style>
