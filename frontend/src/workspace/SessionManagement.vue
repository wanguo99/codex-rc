<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from 'vue'
import { sessionKey } from '../domain/scope'
import SessionMenuFrame from './SessionMenuFrame.vue'
import type { MenuLifecycleAction } from '../domain/lifecycle'
import type { TaskSection, ThreadSummary } from '../domain/session'
import type { TaskContext } from './TaskProgress.vue'

const TaskProgress = defineAsyncComponent(() => import('./TaskProgress.vue'))
const props = defineProps<{
  progress?: TaskContext
  anchor?: HTMLElement | null
  thread: ThreadSummary
  environment: string
  archived: boolean
  actions: { kind: MenuLifecycleAction; enabled: boolean }[]
  busy: boolean
  pending: string[]
  notice: string
  error: string
  canCopy: boolean
  canInspect: boolean
  terminalState?: { text: string; refreshable: boolean; busy: boolean }
  preferences?: { pinned: boolean; busy: boolean; notice?: string }
}>()
const viewingProgress = defineModel<TaskSection>('section')
const managementOpen = ref(true)
const tools = {
  search: ['查找消息', 'M15 15l5 5M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0'],
  details: ['会话详情', 'M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M12 11v5m0-8h.01'],
  children: [
    '子智能体',
    'M3 20a6 6 0 0 1 12 0M12 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0M16 5a3 3 0 0 1 0 6M17 14q4 1 4 6',
  ],
  goal: ['任务目标', 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0M12 12l8-8'],
  plan: ['工作计划', 'm3 6 2 2 4-4m3 2h9M3 13l2 2 4-4m3 2h9M3 20h18'],
}
const interactions = computed<TaskSection[]>(() =>
  props.thread.attached ? ['plan', 'goal', 'children'] : ['plan'],
)
const inspection = ['search', 'details'] as const
const emit = defineEmits<{
  close: []
  discuss: []
  copyId: []
  copyResume: []
  inspect: ['search' | 'details']
  refreshTerminal: []
  action: [MenuLifecycleAction]
  check: []
  pin: []
}>()
const labels: Record<MenuLifecycleAction, string> = {
  rename: '重命名',
  unarchive: '恢复归档',
  delete: '永久删除',
}
const icons: Record<MenuLifecycleAction, string> = {
  rename: 'M4 16 16 4l4 4L8 20H4zM13 7l4 4',
  unarchive: 'M3 4h18v5H3zM5 9v11h14V9M12 17v-5m-3 3 3-3 3 3',
  delete: 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
}
const organizationActions = computed(() => props.actions.filter((action) => action.kind !== 'delete'))
const deletion = computed(() => props.actions.find((action) => action.kind === 'delete'))
</script>

<template>
  <TaskProgress
    v-if="viewingProgress && progress"
    :key="sessionKey(progress.scope.target, progress.scope.epoch, progress.scope.threadId)"
    v-bind="progress"
    v-model:section="viewingProgress"
    :thread="thread"
    :return-to="anchor"
    @close="emit('close')"
    @discuss="emit('discuss')"
  />
  <SessionMenuFrame
    v-else
    :title="thread.title"
    :environment="environment"
    :cwd="thread.cwd"
    :anchor="anchor"
    :busy="busy"
    @close="emit('close')"
  >
    <details :open="managementOpen" @toggle="managementOpen = ($event.target as HTMLDetailsElement).open">
      <summary tabindex="0">会话管理</summary>
      <div
        v-if="preferences || organizationActions.length"
        class="menu-grid"
        role="group"
        aria-label="整理会话"
      >
        <button
          v-if="preferences"
          type="button"
          class="menu-action"
          :disabled="busy || preferences.busy"
          @click="emit('pin')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 3h8l-1 7 4 4H5l4-4zM12 14v7" /></svg
          >{{ preferences.pinned ? '取消置顶' : '置顶会话' }}
        </button>
        <button
          v-for="action in organizationActions"
          :key="action.kind"
          type="button"
          class="menu-action"
          :disabled="busy || !action.enabled || !!pending.length"
          @click="emit('action', action.kind)"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="icons[action.kind]" /></svg
          >{{ labels[action.kind] }}
        </button>
      </div>
      <div class="menu-grid" role="group" aria-label="查看与复制">
        <button type="button" class="menu-action" :disabled="busy || !canCopy" @click="emit('copyId')">
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 9h15M4 15h15M10 4 7 20M17 4l-3 16" /></svg
          >复制会话 ID
        </button>
        <template v-if="canInspect">
          <button
            v-for="tool in inspection"
            :key="tool"
            type="button"
            class="menu-action"
            :disabled="busy"
            @click="emit('inspect', tool)"
          >
            <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="tools[tool][1]" /></svg>
            {{ tools[tool][0] }}
          </button>
        </template>
        <slot />
        <button
          v-if="!archived"
          type="button"
          class="menu-action menu-wide"
          :disabled="busy || !canCopy"
          @click="emit('copyResume')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="8" y="8" width="12" height="12" rx="2" />
            <path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" />
          </svg>
          复制终端恢复命令
        </button>
      </div>
      <div v-if="deletion" class="menu-section">
        <button
          type="button"
          class="menu-action menu-danger"
          :disabled="busy || !!pending.length || !deletion.enabled"
          @click="emit('action', 'delete')"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="icons.delete" /></svg>{{ labels.delete }}
        </button>
      </div>
    </details>

    <section v-if="progress" class="menu-grid interactions" aria-label="常用交互">
      <h3 class="menu-wide">常用交互</h3>
      <button
        v-for="tool in interactions"
        :key="tool"
        type="button"
        class="menu-action"
        :class="{ 'menu-wide': tool === 'children' || !thread.attached }"
        :disabled="busy"
        @click="viewingProgress = tool"
      >
        <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="tools[tool][1]" /></svg>
        {{ tools[tool][0] }}
      </button>
      <button
        v-if="terminalState"
        type="button"
        class="menu-action menu-wide terminal-summary"
        :disabled="busy || !terminalState.refreshable || terminalState.busy"
        :aria-label="(terminalState.refreshable ? '刷新终端状态，' : '') + terminalState.text"
        :aria-busy="terminalState.busy"
        @click="emit('refreshTerminal')"
      >
        <svg v-if="terminalState.refreshable" viewBox="0 0 24 24" aria-hidden="true">
          <path d="M20 11a8 8 0 1 0-2 7M20 5v6h-6" />
        </svg>
        {{ terminalState.busy ? '正在核对终端…' : terminalState.text }}
      </button>
    </section>
    <p v-if="preferences?.notice" class="menu-feedback muted small">{{ preferences.notice }}</p>
    <p v-if="notice" class="menu-feedback muted small" role="status">{{ notice }}</p>
    <p v-if="error" class="menu-feedback error" role="alert">{{ error }}</p>
    <div v-if="pending.length" class="menu-feedback muted small" role="status">
      <p>{{ busy ? '正在等待操作回执…' : '操作结果待核对' }}</p>
      <code v-for="id in pending" :key="id">{{ id }}</code>
      <button type="button" class="menu-action" :disabled="busy" @click="emit('check')">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11a8 8 0 1 1 2 6M4 5v6h6" /></svg>核对管理操作
      </button>
    </div>
  </SessionMenuFrame>
</template>

<style scoped>
.menu-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px;
}
.menu-grid + .menu-grid {
  margin-top: 6px;
}
.interactions .menu-action:not(.menu-wide) {
  background: var(--accent-bg);
}
.menu-wide,
.menu-grid > button:only-child,
:slotted(p) {
  grid-column: 1/-1;
}
.interactions {
  border-top: 1px solid var(--border);
  padding-top: 10px;
  margin-top: 8px;
}
h3,
summary {
  font-size: 14px;
  font-weight: 650;
  margin: 0;
}
summary {
  line-height: 44px;
  cursor: pointer;
}
.menu-section {
  border-top: 1px solid var(--border);
  margin-top: 8px;
  padding-top: 8px;
}
.menu-action,
:slotted(.menu-action) {
  display: flex;
  align-items: center;
  gap: 6px;
  justify-content: center;
  min-height: 44px;
  border: 1px solid var(--border);
  background: var(--surface-soft);
  padding: 6px 3px;
  border-radius: 8px;
  color: var(--text);
  font-size: 13px;
  text-align: left;
  overflow-wrap: anywhere;
}
.menu-action svg {
  flex: none;
  width: 17px;
  height: 17px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.menu-action:not(.menu-danger) svg {
  color: var(--chat-link);
}
.menu-action:hover:not(:disabled),
.menu-action:focus-visible {
  color: var(--accent);
  background: var(--accent-bg);
}
.menu-action:disabled {
  opacity: 0.55;
}
.menu-danger {
  width: 100%;
  color: var(--danger);
}
.menu-danger:hover:not(:disabled),
.menu-danger:focus-visible {
  background: var(--danger-bg);
  color: var(--danger);
}
.menu-feedback {
  margin: 7px 9px 0;
  overflow-wrap: anywhere;
}
@media (max-height: 700px) {
  .menu-grid {
    gap: 4px;
  }
  .menu-grid + .menu-grid,
  .menu-section,
  .interactions {
    margin-top: 4px;
  }
  .menu-section {
    border-top: 0;
    padding-top: 0;
  }
  .interactions {
    padding-top: 4px;
  }
  h3 {
    line-height: 1.3;
  }
}
</style>
