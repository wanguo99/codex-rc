<script setup lang="ts">
import { computed, ref } from 'vue'
import { version } from '../package.json'
import GitHubIcon from './GitHubIcon.vue'
import { useDialogFocus } from './dialogFocus'
import { isThemePreference, type ResolvedTheme, type ThemePreference } from './documentTheme'
export type RailAction =
  'sessions' | 'connections' | 'users' | 'support' | 'tutorial' | 'settings' | 'version'
const props = defineProps<{
  drawer: boolean
  expanded: boolean
  pinned: boolean
  mobile: boolean
  attentionCount: number
  canManageConnections?: boolean
  updateAvailable?: boolean
  canManageUsers?: boolean
  canSupport?: boolean
  restricted: boolean
  preferenceNotice: string
  activePanel?: Exclude<RailAction, 'sessions'>
  theme: ResolvedTheme
  themePreference: ThemePreference
}>()
const emit = defineEmits<{
  toggle: []
  dismiss: []
  selectTheme: [value: ThemePreference]
  action: [RailAction]
}>()
const { trap } = useDialogFocus()
const accountArea = ref<HTMLElement | null>(null)
const toggleLabel = computed(() => (props.drawer ? '收起侧栏' : props.pinned ? '取消固定' : '固定侧栏'))
defineExpose({
  focusAccount: () =>
    accountArea.value?.querySelector<HTMLButtonElement>('.account-trigger')?.focus({ preventScroll: true }),
})
const themeLabels = { dark: '深色模式', light: '浅色模式', system: '跟随系统' }
function changeTheme(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  if (isThemePreference(value)) emit('selectTheme', value)
}
const primary = [
  { id: 'sessions', label: '会话列表' },
  { id: 'connections', label: '连接管理' },
  { id: 'users', label: '用户管理' },
  { id: 'support', label: '工单系统' },
  { id: 'tutorial', label: '使用教程' },
  { id: 'settings', label: '系统设置' },
] as const
function selected(id: (typeof primary)[number]['id']) {
  return id === (props.activePanel ?? 'sessions')
}
</script>
<template>
  <aside
    :ref="drawer ? 'dialog' : undefined"
    class="rail tool-rail"
    :class="{ 'rail-drawer': drawer, 'rail-wide': expanded }"
    :role="drawer ? 'dialog' : undefined"
    :aria-modal="drawer ? true : undefined"
    :aria-label="drawer ? '导航侧栏' : '工作台工具'"
    @keydown.tab="drawer && trap($event)"
    @keydown.esc.stop="emit('dismiss')"
  >
    <div class="rail-brand" role="group" aria-label="Codex RC">
      <span class="brandmark" aria-hidden="true">&gt;_</span>
      <button
        v-if="expanded"
        class="rail-version"
        type="button"
        aria-haspopup="dialog"
        :aria-expanded="activePanel === 'version'"
        :aria-label="'版本信息 v' + version + (updateAvailable ? '，有版本更新' : '')"
        @click="emit('action', 'version')"
      >
        <span class="rail-wordmark">Codex RC</span>
        <span class="rail-version-number"
          >v{{ version }}<i v-if="updateAvailable" title="有版本更新"></i
        ></span>
      </button>
    </div>
    <div v-if="drawer" ref="accountArea" class="rail-account">
      <slot name="account" />
    </div>
    <nav class="rail-primary" aria-label="会话导航">
      <button
        v-for="item in primary.filter(
          ({ id }) =>
            (id !== 'connections' || canManageConnections) &&
            (id !== 'users' || canManageUsers) &&
            (id !== 'support' || canSupport),
        )"
        :key="item.id"
        type="button"
        class="rail-tool"
        :class="{ active: selected(item.id) }"
        :title="item.label"
        :aria-label="
          item.id === 'sessions' && attentionCount
            ? item.label + ' ' + (attentionCount > 99 ? '99+' : attentionCount)
            : item.label
        "
        :aria-description="
          item.id === 'sessions' && attentionCount ? attentionCount + ' 个待处理会话' : undefined
        "
        :aria-current="selected(item.id) ? 'page' : undefined"
        :aria-haspopup="item.id === 'sessions' ? undefined : 'dialog'"
        :aria-expanded="item.id === 'sessions' ? undefined : selected(item.id)"
        @click="emit('action', item.id)"
      >
        <svg
          v-if="item.id === 'sessions'"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          aria-hidden="true"
        >
          <path d="M4 5h16v12H9l-5 4V5Z" />
          <path d="M8 9h8M8 13h5" />
        </svg>
        <svg
          v-else-if="item.id === 'connections'"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          aria-hidden="true"
        >
          <path
            d="m10 13 4-4m-6 1-2.5 2.5a3.5 3.5 0 0 0 5 5L13 15m-2-6 2.5-2.5a3.5 3.5 0 0 1 5 5L16 14"
            stroke-linecap="round"
          />
        </svg>
        <svg
          v-else-if="item.id === 'users'"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          aria-hidden="true"
        >
          <circle cx="9" cy="8" r="3" />
          <path d="M3 19v-2a6 6 0 0 1 12 0v2M16 5a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 4v1" stroke-linecap="round" />
        </svg>
        <svg
          v-else-if="item.id === 'support'"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          aria-hidden="true"
        >
          <rect x="4" y="5" width="16" height="14" rx="2" />
          <path d="M8 5V3h8v2M8 10h8M8 14h5" stroke-linecap="round" />
        </svg>
        <svg
          v-else-if="item.id === 'tutorial'"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M12 6c-2-2-5-2.5-9-2v14c4-.5 7 0 9 2 2-2 5-2.5 9-2V4c-4-.5-7 0-9 2v14" />
          <path d="M6 8.5c1.5 0 2.5.3 3.5.8M14.5 9.3c1-.5 2-.8 3.5-.8" />
        </svg>
        <svg
          v-else
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="3" />
          <path
            d="M10 3h4l.6 3.1 2.4 1.4 3-.9 2 3.5-2.3 2.1v2.6l2.3 2.1-2 3.5-3-.9-2.4 1.4L14 21h-4l-.6-3.1L7 16.5l-3 .9-2-3.5 2.3-2.1V9.2L2 7.1l2-3.5 3 .9 2.4-1.4L10 3Z"
            stroke-linejoin="round"
            transform="translate(2 2) scale(.83)"
          />
        </svg>
        <span v-if="expanded" class="rail-label">{{ item.label }}</span>
        <i
          v-if="item.id === 'sessions' && attentionCount"
          class="rail-badge"
          :title="attentionCount + ' 个待处理会话'"
          >{{ attentionCount > 99 ? '99+' : attentionCount }}</i
        >
      </button>
    </nav>
    <div class="rail-spacer"></div>
    <p v-if="expanded && restricted" class="rail-notice">测试范围</p>
    <p v-if="expanded && preferenceNotice" class="rail-notice">{{ preferenceNotice }}</p>
    <div class="rail-footer">
      <label
        class="rail-tool rail-theme-picker"
        :class="{ 'theme-picker-disabled': activePanel === 'settings' }"
        :title="themeLabels[themePreference]"
      >
        <svg
          v-if="theme === 'light'"
          class="rail-theme-sun"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          stroke-linecap="round"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="4" />
          <path
            d="M12 2v2m0 16v2M2 12h2m16 0h2M4.9 4.9l1.4 1.4m11.4 11.4 1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"
          />
        </svg>
        <svg
          v-else
          class="rail-theme-moon"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M20.8 14.2A9 9 0 0 1 9.8 3.2a9 9 0 1 0 11 11Z" />
        </svg>
        <span v-if="expanded" class="rail-label">{{ themeLabels[themePreference] }}</span>
        <svg
          v-if="expanded"
          class="rail-theme-chevron"
          viewBox="0 0 20 20"
          fill="none"
          stroke="currentColor"
          stroke-width="1.6"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="m5 8 5 5 5-5" />
        </svg>
        <select
          class="rail-theme-select"
          aria-label="界面模式"
          :value="themePreference"
          :disabled="activePanel === 'settings'"
          @change="changeTheme"
        >
          <option v-for="(label, value) in themeLabels" :key="value" :value="value">{{ label }}</option>
        </select>
      </label>
      <a
        class="rail-tool rail-repository"
        href="https://github.com/wanguo99/codex-rc"
        target="_blank"
        rel="noopener noreferrer"
        aria-label="GitHub 仓库（新标签页）"
        title="GitHub 仓库"
      >
        <GitHubIcon />
        <span v-if="expanded" class="rail-label">GitHub 仓库</span>
      </a>
      <button
        type="button"
        class="rail-tool rail-toggle"
        :aria-expanded="expanded"
        :aria-label="toggleLabel"
        :title="toggleLabel"
        @click="emit('toggle')"
      >
        <svg
          v-if="drawer"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          aria-hidden="true"
        >
          <rect x="3" y="4" width="18" height="16" rx="3" />
          <path d="M9 4v16" />
          <path d="m16 9-3 3 3 3" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        <svg
          v-else
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          stroke-linecap="round"
          stroke-linejoin="round"
          aria-hidden="true"
        >
          <path d="M9 3h6m-5 0v6l-3 3v2h10v-2l-3-3V3m-2 11v7" />
          <path v-if="pinned" d="m4 4 16 16" />
        </svg>
        <span v-if="expanded" class="rail-label">{{ toggleLabel }}</span>
      </button>
      <div v-if="!drawer" ref="accountArea" class="rail-account-footer">
        <slot name="account" />
      </div>
    </div>
  </aside>
</template>
<style scoped>
.tool-rail {
  gap: 12px;
  padding: var(--workspace-heading-inset) 8px 16px;
  min-height: 0;
  overflow-y: auto;
}
.rail-brand {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  gap: 9px;
  width: 100%;
  min-height: var(--workspace-heading-height);
}
.rail-wide .rail-brand {
  justify-content: flex-start;
  padding-inline: 4px;
}
.rail-brand .brandmark {
  width: var(--workspace-heading-height);
  height: var(--workspace-heading-height);
}
.rail-version {
  display: grid;
  align-content: center;
  justify-items: start;
  gap: 2px;
  min-height: var(--workspace-heading-height);
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--rail-text);
  line-height: 1.15;
}
.rail-version-number {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 400;
}
.rail-version:is(:hover, :focus-visible, [aria-expanded='true']) .rail-version-number {
  color: var(--rail-indicator);
  text-decoration: underline;
  text-underline-offset: 2px;
}
.rail-version-number i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--danger-solid);
}
.rail-wordmark {
  color: var(--rail-active-text);
  font-size: 15px;
  font-weight: 700;
  white-space: nowrap;
}
.rail-account {
  display: grid;
  gap: 4px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--rail-divider);
}
.rail-primary {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  width: 100%;
}
.tool-rail .rail-tool {
  min-height: 40px;
  width: 40px;
  height: auto;
  padding: 9px;
  border-radius: 8px;
}
.tool-rail .rail-tool.active::before {
  position: absolute;
  inset: 7px auto 7px 0;
  width: 3px;
  border-radius: 2px;
  background: var(--rail-indicator);
  content: '';
}
.rail-tool svg {
  width: 21px;
  height: 21px;
  flex: none;
}
.tool-rail .rail-badge {
  background: var(--danger-solid);
  padding: 1px 4px;
  font-variant-numeric: tabular-nums;
}
.tool-rail .rail-spacer {
  min-height: 8px;
}
.rail-footer {
  display: flex;
  flex: none;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  justify-content: center;
  padding-top: 8px;
  border-top: 1px solid var(--rail-divider, #ffffff1a);
}
.rail-account-footer {
  display: flex;
  justify-content: center;
  width: 100%;
  margin-top: 2px;
  padding-top: 8px;
  border-top: 1px solid var(--rail-divider);
}
.rail-theme-picker {
  cursor: pointer;
}
.rail-theme-select {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  opacity: 0;
  cursor: pointer;
  font-size: 16px;
}
.rail-theme-picker:focus-within {
  outline: 2px solid var(--rail-indicator);
  outline-offset: 2px;
}
.rail-theme-picker .rail-theme-chevron {
  width: 14px;
  height: 14px;
}
.theme-picker-disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.theme-picker-disabled .rail-theme-select {
  cursor: not-allowed;
}
.rail-repository {
  color: var(--rail-text);
  text-decoration: none;
}
.rail-repository:hover {
  color: var(--rail-active-text);
}
.rail-notice {
  padding: 0 10px;
  color: var(--rail-text);
  font-size: 11px;
  overflow-wrap: anywhere;
}
.tool-rail.rail-wide {
  align-items: stretch;
  padding-left: 10px;
  padding-right: 10px;
}
.rail-wide .rail-tool {
  width: 100%;
  display: flex;
  align-items: center;
  text-align: left;
  gap: 10px;
  padding: 10px;
  color: var(--rail-text);
}
.rail-wide .rail-tool.active,
.rail-wide .rail-tool:hover {
  color: var(--rail-active-text);
}
.rail-label {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 550;
  white-space: nowrap;
}
.rail-wide .rail-badge {
  position: static;
  margin-left: auto;
  font-size: 10px;
}
</style>
