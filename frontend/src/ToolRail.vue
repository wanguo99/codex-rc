<script setup lang="ts">
export type RailAction = 'sessions' | 'connections' | 'devices' | 'users' | 'support' | 'settings'
export type RailConnectionState = 'online' | 'reconnecting' | 'offline'
const props = defineProps<{
  expanded: boolean
  drawer: boolean
  mobile: boolean
  attentionCount: number
  canDevices: boolean
  canManageConnections?: boolean
  canManageUsers?: boolean
  canSupport?: boolean
  restricted: boolean
  preferenceNotice: string
  activePanel?: 'settings' | 'connections' | 'users' | 'support'
}>()
const emit = defineEmits<{ toggle: []; action: [RailAction] }>()
const primary = [
  { id: 'sessions', label: '会话列表' },
  { id: 'connections', label: '连接管理' },
  { id: 'users', label: '用户管理' },
  { id: 'support', label: '工单系统' },
  { id: 'settings', label: '系统设置' },
] as const
function selected(id: (typeof primary)[number]['id']) {
  return id === (props.activePanel ?? 'sessions')
}
</script>
<template>
  <aside
    class="rail tool-rail"
    :class="{ 'is-expanded': expanded, 'rail-drawer': drawer }"
    :role="drawer ? 'dialog' : undefined"
    :aria-modal="drawer ? true : undefined"
    :aria-label="drawer ? '导航侧栏' : '工作台工具'"
  >
    <div class="rail-head" aria-label="Codex RC">
      <span class="brandmark" aria-hidden="true">&gt;_</span>
      <strong v-if="expanded" class="rail-brand-name">Codex RC</strong>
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
        :aria-label="item.label"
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
    <nav v-if="canDevices && (drawer || !mobile)" class="rail-secondary" aria-label="工作台操作">
      <button
        type="button"
        class="rail-tool"
        aria-label="设备"
        title="设备"
        @click="emit('action', 'devices')"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <rect x="3" y="4" width="13" height="11" rx="2" />
          <path d="M9 15v4M5 19h8" stroke-linecap="round" />
          <rect x="18" y="10" width="4" height="10" rx="1" />
        </svg>
        <span v-if="expanded" class="rail-label">设备</span>
      </button>
    </nav>
    <p v-if="drawer && restricted" class="rail-notice">测试范围</p>
    <p v-if="drawer && preferenceNotice" class="rail-notice">{{ preferenceNotice }}</p>
    <div class="rail-footer">
      <a
        class="rail-tool rail-repository"
        href="https://github.com/wanguo99/codex-rc"
        target="_blank"
        rel="noopener noreferrer"
        aria-label="GitHub 仓库（新标签页）"
        title="GitHub 仓库"
      >
        <svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path
            d="M12 2a10 10 0 0 0-3.16 19.49c.5.09.68-.22.68-.48v-1.86c-2.78.6-3.37-1.18-3.37-1.18-.45-1.15-1.11-1.46-1.11-1.46-.91-.62.07-.61.07-.61 1.01.07 1.54 1.04 1.54 1.04.89 1.53 2.34 1.09 2.91.83.09-.65.35-1.09.63-1.34-2.22-.25-4.55-1.11-4.55-4.94 0-1.09.39-1.98 1.03-2.68-.1-.25-.45-1.27.1-2.64 0 0 .84-.27 2.75 1.03A9.6 9.6 0 0 1 12 6.86c.85 0 1.7.11 2.5.34 1.91-1.3 2.75-1.03 2.75-1.03.55 1.37.2 2.39.1 2.64.64.7 1.03 1.59 1.03 2.68 0 3.84-2.34 4.69-4.57 4.94.36.31.68.92.68 1.85v2.73c0 .27.18.58.69.48A10 10 0 0 0 12 2Z"
          />
        </svg>
        <span v-if="expanded" class="rail-label">GitHub 仓库</span>
      </a>
      <button
        type="button"
        class="rail-tool rail-toggle"
        :aria-expanded="expanded"
        :aria-label="expanded ? '收起侧栏' : '展开侧栏'"
        :title="expanded ? '收起侧栏' : '展开侧栏'"
        @click="emit('toggle')"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <rect x="3" y="4" width="18" height="16" rx="3" />
          <path d="M9 4v16" />
          <path
            :d="expanded ? 'm16 9-3 3 3 3' : 'm13 9 3 3-3 3'"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        <span v-if="expanded" class="rail-label">收起侧栏</span>
      </button>
    </div>
  </aside>
</template>
<style scoped>
.tool-rail {
  gap: 12px;
  padding: 15px 8px 16px;
  min-height: 0;
  overflow-y: auto;
}
.rail-head {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: none;
  gap: 7px;
  width: 100%;
  min-height: 38px;
  padding: 0;
  margin-bottom: 5px;
  border-radius: 10px;
  text-align: left;
}
.rail-brand-name {
  color: var(--rail-heading);
  font-size: 14px;
  font-weight: 650;
  white-space: nowrap;
}
.rail-drawer .rail-head {
  min-height: 44px;
}
.rail-primary,
.rail-secondary {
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
.tool-rail.is-expanded {
  align-items: stretch;
  padding-left: 10px;
  padding-right: 10px;
}
.is-expanded .rail-head {
  justify-content: flex-start;
  padding-inline: 3px;
}
.is-expanded .rail-head .brandmark {
  width: 32px;
  height: 32px;
  font-size: 18px;
}
.is-expanded .rail-tool {
  width: 100%;
  display: flex;
  align-items: center;
  text-align: left;
  gap: 10px;
  padding: 10px;
  color: var(--rail-text);
}
.is-expanded .rail-tool.active,
.is-expanded .rail-tool:hover {
  color: var(--rail-active-text);
}
.rail-label {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 550;
  white-space: nowrap;
}
.is-expanded .rail-badge {
  position: static;
  margin-left: auto;
  font-size: 10px;
}
</style>
