<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, type CSSProperties } from 'vue'
import type { DeviceConnectionState } from '../../domain/environment'
import { createFrameScheduler, observeViewport, viewportBounds } from '../../shared/browser/viewport'

const props = defineProps<{
  name: string
  roleLabel: string
  navigation?: { id: string; expanded: boolean; drawer: boolean }
  footer?: 'compact' | 'expanded'
  disabled?: boolean
  connectionState?: DeviceConnectionState
}>()
const emit = defineEmits<{ profile: []; logout: []; openNavigation: []; menuChange: [open: boolean] }>()
const trigger = ref<HTMLButtonElement | null>(null)
const popup = ref<HTMLElement | null>(null)
const open = ref(false)
const placement = ref<CSSProperties>()
const id = useId()
const statusLabel = computed(() =>
  props.connectionState === 'online'
    ? '有可用设备已连接'
    : props.connectionState === 'failed'
      ? '存在设备连接异常'
      : props.connectionState === 'offline'
        ? '暂无可用设备已连接'
        : '',
)
const statusId = id + '-connection'
const identityId = id + '-identity'
const label = computed(() => {
  if (props.navigation) return '展开导航侧栏'
  if (props.footer === 'compact') return '用户账户菜单'
  return `${props.name} ${props.roleLabel} · 用户账户菜单`
})
const description = computed(
  () =>
    [props.footer === 'compact' && identityId, statusLabel.value && statusId].filter(Boolean).join(' ') ||
    undefined,
)
const avatar = computed(() => Array.from(props.name.trim())[0]?.toLocaleUpperCase() || '·')
const menuItems = () =>
  Array.from(popup.value?.querySelectorAll<HTMLElement>('[role="menuitem"]:not(:disabled)') ?? [])
function placeFooterMenu() {
  if (!trigger.value || !popup.value) return
  const rect = trigger.value.getBoundingClientRect()
  const view = viewportBounds()
  const width = popup.value.offsetWidth
  const height = popup.value.offsetHeight
  placement.value = {
    left: Math.max(view.left + 8, Math.min(rect.left, view.left + view.width - width - 8)) + 'px',
    top: Math.max(view.top + 8, rect.top - height - 8) + 'px',
  }
}
const frame = createFrameScheduler(placeFooterMenu)
let stopObserving: (() => void) | undefined
function stopPlacing() {
  stopObserving?.()
  stopObserving = undefined
  frame.cancel()
}
async function toggle() {
  if (props.disabled) return
  if (props.navigation) return emit('openNavigation')
  if (open.value) return close(true)
  open.value = true
  emit('menuChange', true)
  await nextTick()
  if (!open.value) return
  if (props.footer) {
    placeFooterMenu()
    stopObserving = observeViewport(frame.schedule, 'capture')
  }
  menuItems()[0]?.focus({ preventScroll: true })
}
function close(restore = false) {
  open.value = false
  emit('menuChange', false)
  stopPlacing()
  if (restore && trigger.value?.isConnected) trigger.value.focus({ preventScroll: true })
}
function manage() {
  close(true)
  emit('profile')
}
function logout() {
  close()
  emit('logout')
}
function outside(event: Event) {
  const target = event.target
  if (
    open.value &&
    target instanceof Node &&
    !trigger.value?.contains(target) &&
    !popup.value?.contains(target)
  )
    close()
}
function menuKey(event: KeyboardEvent) {
  if (event.key === 'Escape' || event.key === 'Tab') {
    event.preventDefault()
    close(true)
    return
  }
  const items = menuItems()
  if (!items.length) return
  const index = items.findIndex((item) => item === document.activeElement)
  if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
    event.preventDefault()
    const next =
      event.key === 'Home'
        ? 0
        : event.key === 'End'
          ? items.length - 1
          : (index + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
    items[next]?.focus({ preventScroll: true })
  }
}
onMounted(() => {
  if (props.navigation) return
  document.addEventListener('pointerdown', outside, true)
  document.addEventListener('focusin', outside)
})
onBeforeUnmount(() => {
  stopPlacing()
  document.removeEventListener('pointerdown', outside, true)
  document.removeEventListener('focusin', outside)
})
</script>
<template>
  <button
    ref="trigger"
    type="button"
    class="account-trigger"
    :class="{ 'account-in-rail': !navigation, 'account-compact': footer === 'compact' }"
    :aria-label="label"
    :title="(navigation ? label : name + ' · 用户账户') + (statusLabel ? ' · ' + statusLabel : '')"
    :aria-describedby="description"
    :aria-haspopup="navigation ? (navigation.drawer ? 'dialog' : undefined) : 'menu'"
    :aria-expanded="navigation?.expanded ?? open"
    :aria-controls="navigation ? (navigation.expanded ? navigation.id : undefined) : open ? id : undefined"
    :disabled="disabled"
    @click="toggle"
  >
    <span
      :class="navigation ? 'navigation-icon' : 'account-avatar'"
      :data-initial="navigation ? undefined : avatar"
      aria-hidden="true"
    >
      <svg
        v-if="navigation"
        viewBox="0 0 24 24"
        width="24"
        height="24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
      >
        <path d="M3 5h18M3 12h18M3 19h18" />
      </svg>
      <span
        v-if="connectionState"
        class="avatar-status account-connection-dot"
        :data-state="connectionState"
      ></span>
    </span>
    <span v-if="!navigation" :id="identityId" class="account-identity">
      <strong>{{ name }}</strong>
      <small>{{ roleLabel }}</small>
    </span>
  </button>
  <span v-if="statusLabel" :id="statusId" class="account-connection-text" role="status">{{
    statusLabel
  }}</span>
  <div
    v-if="open"
    :id="id"
    ref="popup"
    class="account-popup"
    :class="{ 'account-popup-footer': footer }"
    :style="placement"
    role="menu"
    aria-label="用户账户菜单"
    @keydown.stop="menuKey"
  >
    <button type="button" role="menuitem" class="account-menu-item" @click="manage">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
        <circle cx="12" cy="7" r="3.5" />
        <path d="M4 21v-2a8 8 0 0 1 16 0v2" />
      </svg>
      用户资料
    </button>

    <button type="button" role="menuitem" class="account-menu-item danger-text" @click="logout">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
        <path d="M10 4H5v16h5m5-4 4-4-4-4M9 12h10" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
      退出登录
    </button>
  </div>
</template>
<style scoped>
.account-trigger {
  display: inline-flex;
  justify-content: center;
  align-items: center;
  flex: none;
  gap: 8px;
  border: 1px solid transparent;
  border-radius: 9px;
  padding: 3px;
  width: 44px;
  min-height: 44px;
  color: var(--text);
}
.account-trigger:hover:not(:disabled),
.account-trigger[aria-expanded='true'] {
  background: var(--surface-soft);
}
.navigation-icon,
.account-avatar {
  display: grid;
  place-items: center;
  flex: none;
  width: 30px;
  height: 30px;
  position: relative;
}
.navigation-icon svg {
  transform: translate(-2px, -2px);
}
.account-avatar {
  border-radius: 50%;
  background: var(--chat-inset-bg);
  color: var(--chat-link);
  font-weight: 700;
  font-size: 15px;
}
.account-avatar::before {
  content: attr(data-initial);
}
.account-connection-dot {
  border-color: var(--panel);
}
.account-connection-dot[data-state='online'] {
  background: var(--status-online);
}
.account-connection-dot[data-state='failed'] {
  background: var(--status-error);
}
.account-connection-dot[data-state='offline'] {
  background: var(--status-idle);
}
.account-connection-text,
.account-compact .account-identity {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}

.account-trigger .account-avatar {
  background: var(--action-bg);
  color: var(--on-action);
}
.account-in-rail {
  justify-content: flex-start;
  width: 100%;
  min-height: 48px;
  padding-inline: 8px;
}
.account-in-rail.account-compact {
  justify-content: center;
  width: 44px;
  min-height: 44px;
  padding-inline: 3px;
}
.account-identity {
  display: grid;
  min-width: 0;
  text-align: left;
}
.account-identity > * {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.account-identity small {
  color: var(--muted);
}
.account-popup {
  padding: 4px;
  background: var(--floating-bg);
  color: var(--text);
  border: 1px solid var(--dialog-border);
  border-radius: 8px;
}
.account-popup-footer {
  position: fixed;
  z-index: 27;
  width: 200px;
  box-shadow: var(--shadow-popup);
}
.account-menu-item {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 8px;
  min-height: 38px;
  text-align: left;
  border-radius: 7px;
  font-size: 13px;
  color: var(--text);
  text-decoration: none;
}
.account-menu-item:hover,
.account-menu-item:focus-visible {
  background: var(--surface-soft);
}
.account-menu-item svg {
  width: 18px;
  height: 18px;
  flex: none;
}
.account-menu-item.danger-text {
  color: var(--chat-diff-del-text);
}
</style>
