<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, ref, shallowRef, watch } from 'vue'
import type { SessionAction, SessionMenuKey } from '../appearance'
import { sessionKey } from '../domain/scope'
import SessionMenuFrame from './SessionMenuFrame.vue'
import type { MenuLifecycleAction } from '../domain/lifecycle'
import type { TaskSection, ThreadSummary } from '../domain/session'
import type { TaskContext } from './TaskProgress.vue'

const SessionMenuEditor = defineAsyncComponent(() => import('./SessionMenuEditor.vue'))
const TaskProgress = defineAsyncComponent(() => import('./TaskProgress.vue'))
const props = defineProps<{
  progress?: TaskContext
  mobile: boolean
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
  favorites: SessionAction[]
  order: SessionAction[]
  saveMenu: (key: SessionMenuKey, actions: SessionAction[], original: SessionAction[]) => Promise<boolean>
  settingsReady: boolean
  settingsBusy: boolean
  settingsError: string
  muted: boolean
  terminalState?: { text: string; refreshable: boolean; busy: boolean }
  preferences?: { pinned: boolean; busy: boolean; notice?: string }
}>()
const viewingProgress = defineModel<TaskSection>('section')
const taskOpen = computed(() => !!viewingProgress.value && !!props.progress)
// Keep the menu only for a return to the menu. A plan opened from chat has no menu below it.
const menuTrigger = shallowRef<HTMLButtonElement>()
watch(taskOpen, (open) => {
  if (!open) menuTrigger.value = undefined
})
const allOpen = ref(false)
const editButton = ref<HTMLButtonElement[]>([])
const editing = ref<{ key: SessionMenuKey; initial: SessionAction[] }>()
const saving = ref(false)
const failed = ref(false)
const tools: Record<SessionAction, [string, string]> = {
  pin: ['置顶会话', 'M8 3h8l-1 7 4 4H5l4-4zM12 14v7'],
  rename: ['重命名', 'M4 16 16 4l4 4L8 20H4zM13 7l4 4'],
  unarchive: ['恢复归档', 'M3 4h18v5H3zM5 9v11h14V9M12 17v-5m-3 3 3-3 3 3'],
  delete: ['永久删除', 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7'],
  copyId: ['复制会话 ID', 'M5 9h15M4 15h15M10 4 7 20M17 4l-3 16'],
  copyResume: [
    '复制终端恢复命令',
    'M10 8h10a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H10a2 2 0 0 1-2-2V10a2 2 0 0 1 2-2ZM16 8V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h3',
  ],
  mute: ['会话勿扰', 'M3 3l18 18M6 6a6 6 0 0 0 0 4c0 3-1 5-3 7h14M9 4a6 6 0 0 1 9 5v3m-8 9h4'],
  search: ['查找消息', 'M15 15l5 5M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0'],
  details: ['会话详情', 'M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M12 11v5m0-8h.01'],
  children: [
    '子智能体',
    'M3 20a6 6 0 0 1 12 0M12 7a3 3 0 1 1-6 0 3 3 0 0 1 6 0M16 5a3 3 0 0 1 0 6M17 14q4 1 4 6',
  ],
  goal: ['任务目标', 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0M12 12l8-8'],
  plan: ['工作计划', 'm3 6 2 2 4-4m3 2h9M3 13l2 2 4-4m3 2h9M3 20h18'],
}
const catalog = computed(() => props.order.map((id) => ({ id, label: tools[id][0], icon: tools[id][1] })))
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
  mute: []
}>()
function available(id: SessionAction) {
  switch (id) {
    case 'pin':
      return !!props.preferences
    case 'copyResume':
    case 'mute':
      return !props.archived
    case 'copyId':
      return true
    case 'details':
    case 'search':
      return props.canInspect
    case 'plan':
      return !!props.progress
    case 'goal':
    case 'children':
      return !!props.progress && props.thread.attached
    default:
      return props.actions.some((item) => item.kind === id)
  }
}
function disabled(id: SessionAction) {
  if (props.busy || saving.value) return true
  switch (id) {
    case 'pin':
      return props.preferences?.busy
    case 'copyId':
    case 'copyResume':
      return !props.canCopy
    case 'mute':
      return !props.settingsReady || props.settingsBusy
    case 'rename':
    case 'unarchive':
    case 'delete':
      return !!props.pending.length || !props.actions.find((item) => item.kind === id)?.enabled
    default:
      return false
  }
}
function run(id: SessionAction, event: MouseEvent) {
  if (editing.value || !available(id) || disabled(id)) return
  switch (id) {
    case 'plan':
    case 'goal':
    case 'children':
      if (id !== 'children') menuTrigger.value = event.currentTarget as HTMLButtonElement
      viewingProgress.value = id
      break
    case 'details':
    case 'search':
      emit('inspect', id)
      break
    case 'pin':
      emit('pin')
      break
    case 'mute':
      emit('mute')
      break
    case 'copyResume':
      emit('copyResume')
      break
    case 'copyId':
      emit('copyId')
      break
    default:
      emit('action', id)
  }
}
const groups = computed(() => {
  const all = props.order.filter(available)
  const more = !props.mobile && all.length > 4
  return [
    { common: false, title: '全部操作', ids: more && !allOpen.value ? all.slice(0, 4) : all, more },
    { common: true, title: '常用操作', ids: props.favorites.filter(available), more: false },
  ]
})
function edit(common: boolean) {
  failed.value = false
  editing.value = common
    ? { key: 'sessionMenuActions', initial: [...props.favorites] }
    : { key: 'sessionMenuOrder', initial: [...props.order] }
}
async function cancel() {
  const key = editing.value?.key
  editing.value = undefined
  await nextTick()
  editButton.value.find((el) => el.dataset.key === key)?.focus({ preventScroll: true })
}
async function save(actions: SessionAction[]) {
  if (!editing.value || saving.value || props.settingsBusy) return
  saving.value = true
  try {
    const { key, initial } = editing.value
    failed.value = !(await props.saveMenu(key, actions, initial))
    if (!failed.value) await cancel()
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="session-layers">
    <TaskProgress
      v-if="viewingProgress && progress"
      :key="sessionKey(progress.scope.target, progress.scope.epoch, progress.scope.threadId)"
      v-bind="progress"
      v-model:section="viewingProgress"
      :thread="thread"
      :return-to="menuTrigger ?? anchor"
      @close="emit('close')"
      @discuss="emit('discuss')"
    />
    <SessionMenuFrame
      v-if="!taskOpen || menuTrigger"
      :covered-by="menuTrigger"
      :title="thread.title"
      :environment="environment"
      :cwd="thread.cwd"
      :anchor="mobile ? null : anchor"
      :busy="busy || saving"
      @close="editing ? cancel() : emit('close')"
    >
      <SessionMenuEditor
        v-if="editing"
        :catalog="catalog"
        :initial="editing.initial"
        :actions="editing.key === 'sessionMenuActions' ? favorites : order"
        :order-only="editing.key === 'sessionMenuOrder'"
        :saving="saving || settingsBusy"
        :error="failed ? settingsError || '菜单未确认保存，请取消后重新核对。' : settingsError"
        @cancel="cancel"
        @save="save"
      />
      <template v-else>
        <section
          v-for="{ common, title, ids, more } in groups"
          :key="title"
          :class="common ? 'interactions' : 'all-actions'"
          :aria-label="title"
        >
          <div class="menu-heading">
            <h3>{{ title }}</h3>
            <button
              ref="editButton"
              :data-key="common ? 'sessionMenuActions' : 'sessionMenuOrder'"
              type="button"
              class="menu-edit"
              :aria-label="common ? '编辑常用操作' : '排序全部操作'"
              :disabled="busy || !settingsReady || settingsBusy"
              @click="edit(common)"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path :d="common ? tools.rename[1] : 'M7 20V4L3 8M7 4l4 4M17 4v16l-4-4m4 4 4-4'" /></svg
              >{{ common ? '编辑' : '排序' }}
            </button>
          </div>
          <div v-if="ids.length" class="menu-grid">
            <button
              v-for="id in ids"
              :key="id"
              :data-action="id"
              type="button"
              class="menu-action"
              :class="{ 'menu-danger': id === 'delete' }"
              :aria-pressed="id === 'mute' ? muted : undefined"
              :disabled="disabled(id)"
              @click="run(id, $event)"
            >
              <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="tools[id][1]" /></svg>
              {{ id === 'pin' && preferences?.pinned ? '取消置顶' : tools[id][0] }}
            </button>
          </div>
          <p v-else class="muted small">
            {{ favorites.length ? '本会话暂无可用的常用操作。' : '点「编辑」添加常用操作。' }}
          </p>
          <button
            v-if="more"
            type="button"
            class="menu-edit menu-expand"
            :aria-expanded="allOpen"
            :aria-label="allOpen ? '收起全部操作' : '展开全部操作'"
            @click="allOpen = !allOpen"
          >
            {{ allOpen ? '收起' : '展开' }}
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path :d="allOpen ? 'm6 15 6-6 6 6' : 'm6 9 6 6 6-6'" />
            </svg>
          </button>
          <button
            v-if="common && terminalState"
            type="button"
            class="menu-action terminal-summary"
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
        <p v-if="settingsError" role="alert" class="menu-feedback error">{{ settingsError }}</p>
        <p v-if="preferences?.notice" class="menu-feedback muted small">{{ preferences.notice }}</p>
        <p v-if="notice" class="menu-feedback muted small" role="status">{{ notice }}</p>
        <p v-if="error" class="menu-feedback error" role="alert">{{ error }}</p>
        <div v-if="pending.length" class="menu-feedback muted small" role="status">
          <p>{{ busy ? '正在等待操作回执…' : '操作结果待核对' }}</p>
          <code v-for="id in pending" :key="id">{{ id }}</code>
          <button type="button" class="menu-action" :disabled="busy" @click="emit('check')">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 11a8 8 0 1 1 2 6M4 5v6h6" /></svg
            >核对管理操作
          </button>
        </div>
      </template>
    </SessionMenuFrame>
  </div>
</template>

<style>
.session-layers {
  display: contents;
}
.menu-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(45%, 144px), 1fr));
  gap: 6px;
}

.session-menu-body .interactions {
  border-top: 1px solid var(--border);
  margin-top: 6px;
}
.menu-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-block: 2px;
}
.menu-heading h3 {
  font-size: 14px;
  font-weight: 650;
  margin: 0;
}
.menu-action,
.menu-edit {
  display: flex;
  min-height: 44px;
  align-items: center;
  font-size: 13px;
}
.menu-edit {
  gap: 4px;
  padding: 0 6px;
  background: none;
  border: 0;
  color: var(--chat-link);
}
.menu-expand {
  width: 100%;
  justify-content: center;
}
.mobile-layout .all-actions {
  display: flex;
  flex-direction: column;
  min-height: clamp(96px, 28dvh, 150px);
}
.mobile-layout .all-actions .menu-grid {
  overflow-y: auto;
}
.mobile-layout .menu-grid {
  /* The scrollable grid must grow a row when a label wraps at larger text sizes. */
  grid-auto-rows: max-content;
  gap: clamp(4px, 1dvh, 9px);
}
.mobile-layout .menu-grid .menu-action {
  min-height: clamp(44px, 6.6dvh, 60px);
}
.mobile-layout .interactions {
  margin-block: 1.6dvh clamp(0px, 100dvh - 500px, 8dvh);
}
.terminal-summary {
  width: 100%;
  margin-top: 6px;
}
.menu-action {
  gap: 6px;
  justify-content: center;
  border: 1px solid var(--border);
  background: var(--surface-soft);
  padding: 6px 3px;
  border-radius: 8px;
  color: var(--text);
  text-align: left;
  text-wrap: balance;
  overflow-wrap: anywhere;
}
.menu-edit svg,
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
.menu-action:is([aria-pressed='true'], :hover:not(:disabled), :active, :focus-visible) {
  color: var(--active-color, var(--accent));
  background: var(--active-bg, var(--accent-bg));
}
.menu-action:disabled {
  opacity: 0.55;
}
.menu-danger {
  --active-color: var(--danger);
  --active-bg: var(--danger-bg);
  color: var(--danger);
}
.menu-feedback {
  margin: 7px 9px 0;
  overflow-wrap: anywhere;
}
@media (max-width: 345px) {
  .menu-action[data-action='copyResume'] {
    font-size: 12px;
    gap: 3px;
  }
}
</style>
