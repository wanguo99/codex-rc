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
  terminal: boolean
}>()
const emit = defineEmits<{
  fullscreen: []
  back: []
  terminal: []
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
    <div v-if="thread" class="chat-avatar avatar">
      {{ initials }}<SessionStatusDot class="status-light session-header-status" :tone="statusTone" />
    </div>
    <div class="chat-heading">
      <h2>{{ thread?.title ?? 'Codex RC' }}</h2>
      <div v-if="thread" class="chat-sub">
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
        <span v-else-if="statusTone !== 'running'">{{ status }}</span>
        <span v-else role="img" :aria-label="status" class="running-label"></span>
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
        class="header-more"
        :aria-label="fullscreen ? '退出全屏' : '窗口内全屏'"
        :title="fullscreen ? '退出全屏' : '窗口内全屏'"
        :aria-pressed="fullscreen"
        @click="emit('fullscreen')"
      >
        <svg
          width="18"
          height="18"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          aria-hidden="true"
        >
          <path v-if="fullscreen" d="M3 9h6V3m6 0v6h6M3 15h6v6m6 0v-6h6" />
          <path v-else d="M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6" />
        </svg>
      </button>
      <button
        v-if="thread && terminal"
        type="button"
        class="header-more terminal-toggle"
        title="SSH 终端"
        aria-label="SSH 终端"
        @click="emit('terminal')"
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
          <rect x="2" y="4" width="20" height="16" rx="3" />
          <path d="m6 9 3 3-3 3m6 0h5" />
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
.chat-avatar {
  position: relative;
  flex: none;
}
.session-header-status {
  position: absolute;
  bottom: 0;
  right: 0;
  box-shadow: 0 0 0 2px var(--panel);
}
.running-label {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
}
:global(.workspace.mobile-layout .chat .chat-header) {
  gap: 5px;
  padding-inline: max(4px, env(safe-area-inset-left)) max(6px, env(safe-area-inset-right));
}
:global(.workspace.mobile-layout .chat-header .header-actions) {
  gap: 2px;
}
:global(.workspace.mobile-layout .chat-heading h2) {
  font-size: 15px;
}
/* Leave room for the session title on a narrow two-pane desktop. */
@media (min-width: 761px) and (max-width: 1100px) {
  :global(.workspace:not(.mobile-layout) .chat-header) {
    padding-inline: 10px;
    gap: 6px;
  }
  :global(.workspace:not(.mobile-layout) .header-actions) {
    gap: 4px;
  }

  :global(.workspace:not(.mobile-layout) .live-label) {
    display: none;
  }
}
</style>
