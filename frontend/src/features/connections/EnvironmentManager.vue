<script setup lang="ts">
import { computed, ref, useTemplateRef, watch } from 'vue'
import EnvironmentEnrollment from './EnvironmentEnrollment.vue'
import EnvironmentConnection from './EnvironmentConnection.vue'
import type { EnrollmentPort } from '../../ports/enrollment'
import type { ConnectionPort, ManagedTarget as Target, ConnectionStatus } from '../../ports/connections'

type View = 'all' | 'online' | 'pending' | 'failed'
const props = defineProps<{
  enroll?: boolean
  port: ConnectionPort
  enrollmentPort: EnrollmentPort
  targets: Target[]
  loading: boolean
  locked: boolean
}>()
const enrolling = defineModel<boolean>('enrolling', { required: true })
const detailTarget = defineModel<string | null>('detailTarget', { required: true })
const emit = defineEmits<{
  refresh: []
  changed: []
  status: [value: ConnectionStatus]
  fail: [error: unknown]
  view: [target: string, create?: boolean]
}>()
const view = ref<View>('all')
const query = ref('')
const stateOf = (target: Target) =>
  target.status === 'disabled' ? 'disabled' : (target.connectionState ?? 'offline')
const stateOrder = { online: 0, connecting: 1, offline: 2, failed: 3, disabled: 4 }
const sortedTargets = computed(() =>
  [...props.targets].sort((left, right) => stateOrder[stateOf(left)] - stateOrder[stateOf(right)]),
)
const statusLabels = {
  online: '已连接',
  offline: '未连接',
  connecting: '连接中',
  failed: '连接失败',
  disabled: '已停用',
}
const groupOf = (target: Target): Exclude<View, 'all'> => {
  const state = stateOf(target)
  return state === 'online' || state === 'failed' ? state : 'pending'
}
const tiles = computed(() => [
  { id: 'all' as const, label: '全部连接', count: props.targets.length },
  ...(['online', 'pending', 'failed'] as const).map((id) => ({
    id,
    label: { online: '已连接', pending: '未连通', failed: '连接异常' }[id],
    count: props.targets.filter((target) => groupOf(target) === id).length,
  })),
])
const filtered = computed(() => {
  const keyword = query.value.trim().toLocaleLowerCase()
  return props.targets.filter(
    (target) =>
      (view.value === 'all' || groupOf(target) === view.value) &&
      (!keyword || target.label.toLocaleLowerCase().includes(keyword)),
  )
})
const listTitle = useTemplateRef<HTMLElement>('listTitle')
// A successful connection or rename can remove the trigger from the filtered list.
watch(
  detailTarget,
  (current, previous) => {
    if (current === null && !filtered.value.some((target) => target.id === previous))
      listTitle.value?.focus({ preventScroll: true })
  },
  { flush: 'post' },
)
const timestamp = (value: number) => new Date(value * 1000).toLocaleString()
</script>

<template>
  <div id="workspace-connections" class="environment-manager">
    <EnvironmentEnrollment
      :port="enrollmentPort"
      :enroll="enroll"
      v-model:open="enrolling"
      :locked="locked"
      @view="(target, create) => emit('view', target, create)"
      @changed="emit('changed')"
      @fail="emit('fail', $event)"
    >
      <template #actions="{ refreshEnrollment, busy }">
        <button
          type="button"
          class="outline environment-refresh"
          :disabled="loading || locked || busy"
          aria-label="刷新连接列表"
          title="刷新连接列表"
          @click="
            () => {
              emit('refresh')
              void refreshEnrollment()
            }
          "
        >
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path d="M20 11a8 8 0 1 0-2.3 6M20 4v7h-7" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
          刷新
        </button>
      </template>
    </EnvironmentEnrollment>
    <div class="device-summary" role="group" aria-label="按连接状态筛选">
      <button
        v-for="tile in tiles"
        :key="tile.id"
        type="button"
        class="device-summary-tile"
        :data-state="tile.id"
        :aria-pressed="view === tile.id"
        @click="view = tile.id"
      >
        <span class="device-summary-label"
          ><span v-if="tile.id !== 'all'" class="device-state-dot" aria-hidden="true"></span
          >{{ tile.label }}</span
        >
        <strong class="device-summary-count">{{ tile.count }}</strong>
      </button>
    </div>
    <div class="environment-list-head">
      <h3 ref="listTitle" tabindex="-1">
        已登记连接 <small v-if="targets.length">{{ filtered.length }} / {{ targets.length }}</small>
      </h3>
      <div v-if="targets.length" class="device-search">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <circle cx="10.5" cy="10.5" r="6.5" />
          <path d="m16 16 4 4" stroke-linecap="round" />
        </svg>
        <input v-model="query" type="search" aria-label="搜索连接" placeholder="搜索连接名称" />
      </div>
    </div>
    <div v-if="!loading && !targets.length" class="environment-empty">
      <span class="device-icon empty-device-icon" aria-hidden="true"
        ><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" :stroke-width="1.6">
          <rect x="3" y="4" width="18" height="7" rx="2" />
          <rect x="3" y="13" width="18" height="7" rx="2" />
          <path d="M7 7.5h.01M7 16.5h.01M11 7.5h6M11 16.5h6" stroke-linecap="round" /></svg
      ></span>
      <strong>还没有 SSH 连接</strong>
      <p class="muted small">点击上方的加号，通过 SSH 验证后即可管理设备上的 Codex 会话。</p>
    </div>
    <p v-else-if="!loading && !filtered.length" class="environment-empty muted">没有符合条件的连接。</p>
    <div class="environment-list">
      <article
        v-for="target in sortedTargets"
        v-show="filtered.includes(target)"
        :key="target.id"
        :data-environment-id="target.id"
        :aria-label="target.label"
        class="environment-card"
      >
        <div class="environment-card-heading">
          <span class="device-icon" aria-hidden="true"
            ><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
              <rect x="3" y="4" width="18" height="7" rx="2" />
              <rect x="3" y="13" width="18" height="7" rx="2" />
              <path d="M7 7.5h.01M7 16.5h.01M11 7.5h6M11 16.5h6" stroke-linecap="round" /></svg
          ></span>
          <div class="device-description">
            <div class="device-title-line">
              <strong :title="target.label">{{ target.label }}</strong>
              <span class="device-state" :data-state="stateOf(target)"
                ><span class="device-state-dot" aria-hidden="true"></span
                >{{ statusLabels[stateOf(target)] }}</span
              >
            </div>
            <p class="device-meta">
              SSH · {{ target.lastVerifiedAt ? '上次验证 ' + timestamp(target.lastVerifiedAt) : '尚未验证' }}
            </p>
          </div>
        </div>
        <EnvironmentConnection
          v-if="target.manageable && target.status !== 'disabled'"
          :target="target"
          :port="port"
          :locked="locked"
          :open="detailTarget === target.id"
          @open="detailTarget ??= target.id"
          @close="detailTarget = null"
          @changed="emit('changed')"
          @status="emit('status', $event)"
          @fail="emit('fail', $event)"
        >
          <template #tools="input"><slot name="tools" v-bind="input" /></template>
          <template #actions>
            <button
              v-if="stateOf(target) === 'online'"
              class="primary"
              type="button"
              @click="emit('view', target.id)"
            >
              查看会话
            </button>
          </template>
        </EnvironmentConnection>
      </article>
    </div>
  </div>
</template>

<style scoped>
.environment-manager {
  display: grid;
  gap: 14px;
  min-width: 0;
}
.environment-refresh {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.environment-refresh svg,
.device-search svg {
  width: 17px;
  height: 17px;
  flex: none;
}
.device-summary {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
}
.device-summary-tile {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  min-height: 38px;
  min-width: 0;
  text-align: left;
  padding: 5px 10px;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: var(--surface-soft);
}
.device-summary-tile[aria-pressed='true'] {
  background: var(--accent-bg);
  border-color: var(--accent);
}
.device-summary-tile:hover:not([aria-pressed='true']) {
  background: var(--button-hover);
}
.device-summary-label {
  display: flex;
  align-items: center;
  gap: 5px;
  color: var(--muted);
  font-size: 12px;
}
.device-summary-count {
  flex: none;
  color: var(--text);
  font-size: 17px;
  line-height: 1.15;
  font-variant-numeric: tabular-nums;
}
.device-state-dot {
  width: 7px;
  height: 7px;
  flex: none;
  border-radius: 50%;
  background: var(--status-idle);
}
[data-state='online'] > .device-state-dot,
[data-state='online'] .device-summary-label .device-state-dot {
  background: var(--status-online);
}
[data-state='failed'] > .device-state-dot,
[data-state='failed'] .device-summary-label .device-state-dot {
  background: var(--status-error);
}
[data-state='connecting'] > .device-state-dot {
  background: var(--warning);
}
.environment-list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-width: 0;
}
.environment-list-head h3 {
  margin: 0;
  font-size: 14px;
}
.environment-list-head small {
  color: var(--muted);
  font-weight: normal;
  margin-left: 4px;
}
.device-search {
  display: flex;
  align-items: center;
  padding: 0 9px;
  gap: 6px;
  border: 1px solid var(--field-border);
  border-radius: 7px;
  background: var(--field-bg);
  color: var(--muted);
  max-width: 230px;
  min-width: 0;
}
.device-search input {
  min-width: 0;
  width: 100%;
  color: var(--text);
  border: 0;
  background: transparent;
  padding: 7px 0;
  font-size: 16px;
}
.device-search:focus-within {
  outline: 2px solid var(--focus);
  outline-offset: 1px;
}
.environment-list {
  display: grid;
  gap: 10px;
  min-width: 0;
}
.environment-card {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 10px 14px;
  align-items: center;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
  min-width: 0;
}
.environment-card-heading {
  display: flex;
  min-width: 0;
  gap: 11px;
  align-items: center;
}
.device-icon {
  display: grid;
  place-items: center;
  width: 42px;
  height: 42px;
  border: 1px solid var(--border);
  border-radius: 10px;
  flex: none;
  color: var(--chat-link);
  background: var(--accent-bg);
}
.device-icon svg {
  width: 23px;
  height: 23px;
}
.device-description {
  min-width: 0;
  flex: 1;
}
.device-title-line {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px 9px;
}
.device-title-line strong {
  font-size: 14px;
  overflow-wrap: anywhere;
  min-width: 0;
}
.device-state {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 7px;
  border-radius: 5px;
  font-size: 11px;
  font-weight: 600;
  color: var(--muted);
  background: var(--surface-soft);
  white-space: nowrap;
}
.device-state[data-state='online'] {
  color: var(--success);
  background: var(--success-bg);
}
.device-state[data-state='failed'] {
  color: var(--danger);
  background: var(--danger-bg);
}
.device-state[data-state='connecting'] {
  color: var(--warning);
  background: var(--warning-bg);
}
.device-meta {
  color: var(--muted);
  font-size: 12px;
  margin: 4px 0 0;
  overflow-wrap: anywhere;
}
.environment-empty {
  display: grid;
  justify-items: center;
  gap: 9px;
  text-align: center;
  border: 1px dashed var(--border);
  border-radius: 10px;
  background: var(--surface-soft);
  padding: 26px 12px;
}
.environment-empty p {
  max-width: 420px;
}
.empty-device-icon {
  width: 48px;
  height: 48px;
}
@media (max-width: 760px) {
  .environment-manager {
    gap: 12px;
  }
  .device-summary {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .device-summary-tile {
    min-height: 44px;
    padding-inline: 8px;
  }
  .environment-list-head {
    flex-wrap: wrap;
  }
  .device-search {
    flex: 1 1 150px;
    max-width: none;
  }
  .environment-card {
    grid-template-columns: minmax(0, 1fr);
    padding: 11px;
    gap: 9px;
  }
  .device-icon {
    width: 36px;
    height: 36px;
  }
  .device-icon svg {
    width: 20px;
    height: 20px;
  }
}
</style>
