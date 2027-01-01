<script setup lang="ts">
import FullscreenIcon from '../../shared/ui/FullscreenIcon.vue'
import { ref } from 'vue'
import MoreDots from '../../MoreDots.vue'
import SessionStatusDot from '../../SessionStatusDot.vue'
import type { ThreadSummary } from '../../domain/session'
import type { SessionStatusTone } from '../../domain/sessionStatus'

defineProps<{
  thread?: Pick<ThreadSummary, 'title'>
  initials: string
  status: string
  statusTone: SessionStatusTone
  quick: boolean
  cold: boolean
  live: boolean
  menuOpen: boolean
  mobile: boolean
  fullscreen: boolean
  terminal: boolean
  plan: boolean
  planOpen: boolean
}>()
const emit = defineEmits<{
  fullscreen: []
  back: []
  terminal: []
  plan: [MouseEvent]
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
        v-if="thread && plan"
        type="button"
        class="header-more plan-toggle"
        title="工作计划"
        aria-label="工作计划"
        aria-haspopup="dialog"
        :aria-expanded="planOpen"
        @click="emit('plan', $event)"
      >
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="m3 6 2 2 4-4m3 2h9M3 13l2 2 4-4m3 2h9M3 20h18" />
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
        v-if="thread && !mobile"
        class="header-more"
        type="button"
        :aria-label="fullscreen ? '退出全屏' : '窗口内全屏'"
        :title="fullscreen ? '退出全屏' : '窗口内全屏'"
        :aria-pressed="fullscreen"
        @click="emit('fullscreen')"
      >
        <FullscreenIcon :fullscreen="fullscreen" />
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
.terminal-toggle svg,
.plan-toggle svg {
  width: 26px;
  height: 26px;
}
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
