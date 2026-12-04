<script setup lang="ts">
export type RailAction =
  'sessions' | 'attention' | 'create' | 'devices' | 'operations' | 'notifications' | 'appearance'
const props = withDefaults(
  defineProps<{
    expanded: boolean
    drawer: boolean
    mobile: boolean
    attentionCount: number
    connected: boolean
    recovering: boolean
    canCreate: boolean
    canDevices: boolean
    restricted: boolean
    preferenceNotice: string
    attentionActive: boolean
    showOperations?: boolean
    showNotifications?: boolean
    showAppearance?: boolean
  }>(),
  { showOperations: true, showNotifications: true, showAppearance: true },
)
const emit = defineEmits<{ toggle: []; action: [RailAction] }>()
const top = [
  { id: 'sessions', label: '会话' },
  { id: 'attention', label: '待处理会话' },
] as const
const bottom = [
  { id: 'operations', label: '操作记录' },
  { id: 'notifications', label: '通知设置' },
  { id: 'appearance', label: '界面设置' },
] as const
const visible = (id: (typeof bottom)[number]['id']) =>
  ({
    operations: props.showOperations,
    notifications: props.showNotifications,
    appearance: props.showAppearance,
  })[id]
</script>
<template>
  <aside
    class="rail tool-rail"
    :class="{ 'is-expanded': expanded, 'rail-drawer': drawer }"
    :role="drawer ? 'dialog' : undefined"
    :aria-modal="drawer ? true : undefined"
    :aria-label="drawer ? '导航侧栏' : '工作台工具'"
  >
    <div class="rail-head">
      <div class="brandmark" aria-hidden="true">&gt;_</div>
      <strong v-if="expanded" class="rail-brand-name">Codex RC</strong>
    </div>
    <nav class="rail-primary" aria-label="会话导航">
      <button
        v-if="canCreate && (drawer || !mobile)"
        type="button"
        class="rail-tool rail-create"
        aria-label="新建会话"
        title="新建会话"
        :disabled="!connected"
        @click="emit('action', 'create')"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <path d="M12 5v14M5 12h14" stroke-linecap="round" />
        </svg>
        <span v-if="expanded" class="rail-label">新建会话</span>
      </button>
      <button
        v-for="item in top"
        :key="item.id"
        type="button"
        class="rail-tool"
        :class="{ active: item.id === 'attention' ? attentionActive : !attentionActive }"
        :title="item.label"
        :aria-label="item.label"
        :aria-current="(item.id === 'attention' ? attentionActive : !attentionActive) ? 'page' : undefined"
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
          v-else
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.8"
          aria-hidden="true"
        >
          <path d="M12 3a7 7 0 0 0-7 7v5l-2 3h18l-2-3v-5a7 7 0 0 0-7-7ZM9 21h6" />
        </svg>
        <span v-if="expanded" class="rail-label">{{ item.label }}</span>
        <i
          v-if="item.id === 'attention' && attentionCount"
          class="rail-badge"
          :title="attentionCount + ' 个待处理会话'"
          >{{ attentionCount > 99 ? '99+' : attentionCount }}</i
        >
      </button>
    </nav>
    <div class="rail-spacer"></div>
    <nav class="rail-secondary" aria-label="工作台操作">
      <button
        v-if="canDevices && (drawer || !mobile)"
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
      <button
        v-for="item in bottom.filter(({ id }) => visible(id))"
        :key="item.id"
        type="button"
        class="rail-tool"
        :title="item.label"
        :aria-label="item.label"
        @click="emit('action', item.id)"
      >
        <svg
          v-if="item.id === 'operations'"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          aria-hidden="true"
        >
          <path d="M5 6h14M5 12h14M5 18h14" stroke-linecap="round" />
          <circle cx="3" cy="6" r=".6" />
          <circle cx="3" cy="12" r=".6" />
          <circle cx="3" cy="18" r=".6" />
        </svg>
        <svg
          v-else-if="item.id === 'notifications'"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.7"
          aria-hidden="true"
        >
          <circle cx="12" cy="12" r="8" />
          <circle cx="12" cy="12" r="3" />
          <path d="M12 2v2m0 16v2M2 12h2m16 0h2" stroke-linecap="round" />
        </svg>
        <svg
          v-else-if="item.id === 'appearance'"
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
      </button>
    </nav>
    <div
      class="rail-connection"
      role="status"
      :aria-label="recovering ? '后台自动重连中' : connected ? '后台已连接' : '后台断开'"
      :title="recovering ? '后台自动重连中' : connected ? '后台已连接' : '后台断开'"
    >
      <span class="rail-dot" :class="{ connected, recovering }"></span
      ><span v-if="expanded">{{
        recovering ? '后台自动重连中' : connected ? '后台已连接' : '后台断开'
      }}</span>
    </div>
    <p v-if="drawer && restricted" class="rail-notice">测试范围</p>
    <p v-if="drawer && preferenceNotice" class="rail-notice">{{ preferenceNotice }}</p>
    <div class="rail-footer">
      <slot name="account" />
      <button
        class="rail-toggle"
        type="button"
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
        <span v-if="expanded" class="rail-label">{{ expanded ? '收起侧栏' : '展开侧栏' }}</span>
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
  flex-direction: column;
  align-items: center;
  gap: 10px;
  width: 100%;
  margin-bottom: 5px;
}
.rail-brand-name {
  color: #ecf2fa;
  font-size: 14px;
  font-weight: 650;
  white-space: nowrap;
}
.rail-toggle {
  display: grid;
  place-items: center;
  flex: none;
  width: 36px;
  height: 34px;
  color: #c3d1e2;
  border: 1px solid #ffffff22;
  border-radius: 8px;
}
.rail-toggle:hover {
  background: #ffffff14;
  color: white;
}
.rail-toggle svg {
  width: 21px;
  height: 21px;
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
.rail-tool svg {
  width: 21px;
  height: 21px;
  flex: none;
}
.tool-rail .rail-badge {
  background: #b93344;
  padding: 1px 4px;
  font-variant-numeric: tabular-nums;
}
.tool-rail .rail-spacer {
  min-height: 8px;
}
.rail-connection {
  display: flex;
  align-items: center;
  justify-content: center;
  color: #c3d1e2;
  gap: 9px;
  padding: 8px 0 0;
  font-size: 11px;
  white-space: nowrap;
}
.rail-connection .rail-dot {
  margin: 0;
}
.rail-connection .rail-dot.recovering {
  background: #e6b353;
}
.rail-notice {
  padding: 0 10px;
  color: #c3d1e2;
  font-size: 11px;
  overflow-wrap: anywhere;
}
.tool-rail.is-expanded {
  align-items: stretch;
  padding-left: 10px;
  padding-right: 10px;
}
.is-expanded .rail-head {
  flex-direction: row;
  gap: 7px;
  flex-wrap: wrap;
  align-items: center;
}
.is-expanded .rail-head .brandmark {
  width: 32px;
  height: 32px;
  font-size: 18px;
}
.rail-footer {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  width: 100%;
  margin-top: auto;
  flex: none;
}
.is-expanded .rail-toggle {
  display: flex;
  align-items: center;
  text-align: left;
  gap: 9px;
  width: 100%;
  padding: 6px 8px;
}
.is-expanded .rail-tool {
  width: 100%;
  display: flex;
  align-items: center;
  text-align: left;
  gap: 10px;
  padding: 10px;
  color: #c3d1e2;
}
.tool-rail .rail-create {
  background: #ffffff16;
  border: 1px solid #ffffff22;
  margin-bottom: 4px;
  color: #ecf2fa;
}
.tool-rail .rail-create:hover:not(:disabled) {
  background: #ffffff28;
}
.is-expanded .rail-tool.active,
.is-expanded .rail-tool:hover {
  color: #fff;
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
.is-expanded .rail-connection {
  justify-content: flex-start;
  padding: 10px;
  border-top: 1px solid #ffffff19;
}
</style>
