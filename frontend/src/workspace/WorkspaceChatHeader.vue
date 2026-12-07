<script setup lang="ts">
import { ref } from 'vue'
import MoreDots from '../MoreDots.vue'
import SessionStatusDot from '../SessionStatusDot.vue'
import type { ThreadSummary } from '../domain/session'
import type { SessionStatusTone } from '../domain/sessionStatus'

defineProps<{
  thread?: Pick<ThreadSummary, 'title' | 'cwd'>
  initials: string
  status: string
  statusTone: SessionStatusTone
  quick: boolean
  cold: boolean
  live: boolean
  searchOpen: boolean
  infoOpen: boolean
  menuOpen: boolean
}>()
const emit = defineEmits<{
  back: []
  quick: [MouseEvent]
  copy: [MouseEvent]
  search: []
  info: [MouseEvent]
  menu: [MouseEvent]
}>()
const back = ref<HTMLButtonElement | null>(null)
const search = ref<HTMLButtonElement | null>(null)
const menu = ref<HTMLButtonElement | null>(null)
defineExpose({
  focusSearch: () => search.value?.focus({ preventScroll: true }),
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
        <span v-else>{{ status }}</span><span class="divider">·</span>
        <span class="path" :title="thread.cwd">{{ thread.cwd }}</span>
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
        class="outline header-copy-id"
        title="复制当前会话 ID"
        aria-label="复制 ID（当前会话）"
        @click="emit('copy', $event)"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <rect x="8" y="8" width="12" height="12" rx="2" />
          <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
        </svg>
        <span>复制 ID</span>
      </button>
      <button
        v-if="thread"
        ref="search"
        class="outline header-search"
        title="查找消息"
        aria-label="查找消息"
        :aria-expanded="searchOpen"
        @click="emit('search')"
      >
        查找
      </button>
      <button
        v-if="thread"
        class="outline header-info"
        :aria-expanded="infoOpen"
        @click="emit('info', $event)"
      >
        详情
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
  .chat-header {
    padding-inline: 10px;
    gap: 6px;
  }
  .header-actions {
    gap: 4px;
  }
  .chat-header .chat-avatar,
  .live-label,
  .header-copy-id span {
    display: none;
  }
  .header-copy-id,
  .header-info,
  .header-search {
    padding: 6px;
  }
}
</style>
