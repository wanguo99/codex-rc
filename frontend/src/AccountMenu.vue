<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId } from 'vue'
import type { RailConnectionState } from './ToolRail.vue'

const props = defineProps<{
  name: string
  roleLabel: string
  variant: 'rail' | 'header'
  expanded?: boolean
  disabled?: boolean
  connectionState?: RailConnectionState
  newAccountTab?: boolean
  switchMode?: 'local' | 'central'
}>()
const emit = defineEmits<{ profile: []; logout: []; newAccount: [] }>()
const trigger = ref<HTMLButtonElement | null>(null)
const popup = ref<HTMLElement | null>(null)
const open = ref(false)
const position = ref({ left: 0, top: 0, width: 260, maxHeight: 300 })
const id = useId()
const statusLabel = computed(() =>
  props.connectionState === 'online'
    ? '后台已连接'
    : props.connectionState === 'reconnecting'
      ? '后台自动重连中'
      : props.connectionState === 'offline'
        ? '后台断开'
        : '',
)
const statusId = id + '-connection'
const avatar = computed(() => Array.from(props.name.trim())[0]?.toLocaleUpperCase() || '·')
const menuItems = () =>
  Array.from(popup.value?.querySelectorAll<HTMLElement>('[role="menuitem"]:not(:disabled)') ?? [])

function place() {
  if (!open.value || !trigger.value) return
  const rect = trigger.value.getBoundingClientRect()
  const vp = window.visualViewport
  const leftEdge = vp?.offsetLeft ?? 0,
    topEdge = vp?.offsetTop ?? 0
  const rightEdge = leftEdge + (vp?.width ?? innerWidth),
    bottomEdge = topEdge + (vp?.height ?? innerHeight)
  const width = Math.min(260, rightEdge - leftEdge - 16)
  const maxHeight = Math.max(80, bottomEdge - topEdge - 16)
  const height = Math.min(popup.value?.offsetHeight ?? 172, maxHeight)
  const wantedLeft = props.variant === 'rail' ? rect.right + 8 : rect.right - width
  const wantedTop =
    props.variant === 'rail'
      ? rect.bottom - height
      : rect.bottom + 8 + height <= bottomEdge
        ? rect.bottom + 8
        : rect.top - height - 8
  position.value = {
    width,
    maxHeight,
    left: Math.max(leftEdge + 8, Math.min(wantedLeft, rightEdge - width - 8)),
    top: Math.max(topEdge + 8, Math.min(wantedTop, bottomEdge - height - 8)),
  }
}
async function toggle() {
  if (props.disabled) return
  if (open.value) return close(true)
  open.value = true
  place()
  await nextTick()
  if (!open.value) return
  place()
  menuItems()[0]?.focus({ preventScroll: true })
}
function close(restore = false) {
  open.value = false
  if (restore && trigger.value?.isConnected) trigger.value.focus({ preventScroll: true })
}
function manage() {
  close(true)
  emit('profile')
}
function openOtherAccount() {
  close()
  emit('newAccount')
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
  document.addEventListener('pointerdown', outside, true)
  document.addEventListener('focusin', outside)
  window.addEventListener('resize', place)
  window.addEventListener('scroll', place, true)
  window.visualViewport?.addEventListener('resize', place)
  window.visualViewport?.addEventListener('scroll', place)
})
onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', outside, true)
  document.removeEventListener('focusin', outside)
  window.removeEventListener('resize', place)
  window.removeEventListener('scroll', place, true)
  window.visualViewport?.removeEventListener('resize', place)
  window.visualViewport?.removeEventListener('scroll', place)
})
</script>
<template>
  <button
    ref="trigger"
    type="button"
    class="account-trigger"
    :class="['account-trigger-' + variant, { 'account-expanded': expanded }]"
    aria-label="用户账户菜单"
    :title="name + ' · 用户账户' + (statusLabel ? ' · ' + statusLabel : '')"
    :aria-describedby="statusLabel ? statusId : undefined"
    aria-haspopup="menu"
    :aria-expanded="open"
    :aria-controls="open ? id : undefined"
    :disabled="disabled"
    @click="toggle"
    @keydown.esc.stop="close(true)"
  >
    <span class="account-avatar" aria-hidden="true">
      {{ avatar }}
      <span
        v-if="connectionState"
        class="avatar-status account-connection-dot"
        :class="{ running: connectionState === 'online', reconnecting: connectionState === 'reconnecting' }"
        :data-state="connectionState"
      ></span>
    </span>
    <span v-if="expanded" class="account-trigger-name">{{ name }}</span>
  </button>
  <span v-if="statusLabel" :id="statusId" class="account-connection-text" role="status">{{
    statusLabel
  }}</span>
  <Teleport to="body">
    <div
      v-if="open"
      :id="id"
      ref="popup"
      class="account-popup"
      role="menu"
      aria-label="用户账户菜单"
      :style="{
        left: position.left + 'px',
        top: position.top + 'px',
        width: position.width + 'px',
        maxHeight: position.maxHeight + 'px',
      }"
      @keydown.stop="menuKey"
    >
      <div class="account-popup-heading" role="presentation">
        <span class="account-avatar large" aria-hidden="true">{{ avatar }}</span>
        <div>
          <strong>{{ name }}</strong>
          <small class="muted">{{ roleLabel }}</small>
        </div>
      </div>
      <button type="button" role="menuitem" class="account-menu-item" @click="manage">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <circle cx="12" cy="7" r="3.5" />
          <path d="M4 21v-2a8 8 0 0 1 16 0v2" />
        </svg>
        用户资料
      </button>
      <a
        v-if="switchMode"
        :href="switchMode === 'local' ? '/?mode=local' : '/central/?shared-login=1'"
        role="menuitem"
        class="account-menu-item"
      >
        切换到 {{ switchMode === 'local' ? 'Local' : 'Central' }}
      </a>
      <button
        v-if="newAccountTab"
        type="button"
        role="menuitem"
        class="account-menu-item"
        @click="openOtherAccount"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <rect x="3" y="5" width="13" height="15" rx="2" />
          <path d="M9 2h12v12M15 8l6-6" />
        </svg>
        新标签页登录其他账号
      </button>
      <button type="button" role="menuitem" class="account-menu-item danger-text" @click="logout">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <path d="M10 4H5v16h5m5-4 4-4-4-4M9 12h10" stroke-linecap="round" stroke-linejoin="round" />
        </svg>
        退出登录
      </button>
    </div>
  </Teleport>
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
  min-width: 36px;
  min-height: 36px;
  color: var(--text);
}
.account-trigger-header {
  background: var(--panel);
  border-color: var(--border);
}
.account-trigger-rail {
  color: #ecf2fa;
  width: 40px;
  min-height: 40px;
}
.account-trigger:hover:not(:disabled),
.account-trigger[aria-expanded='true'] {
  background: var(--surface-soft);
}
.account-trigger-rail:hover:not(:disabled),
.account-trigger-rail[aria-expanded='true'] {
  background: #ffffff18;
}
.account-expanded {
  width: 100%;
  justify-content: flex-start;
  padding: 5px 7px;
}
.account-trigger-name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  white-space: nowrap;
}
.account-avatar {
  display: grid;
  place-items: center;
  flex: none;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--chat-inset-bg);
  color: var(--chat-link);
  font-weight: 700;
  font-size: 15px;
  position: relative;
}
.account-connection-dot {
  border-color: var(--rail);
}
.account-connection-dot.reconnecting {
  background: #e6b353;
}
.account-connection-text {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}

.account-trigger-rail .account-avatar {
  background: #426184;
  color: #fff;
}
.account-avatar.large {
  width: 38px;
  height: 38px;
  font-size: 18px;
}
.account-popup {
  position: fixed;
  z-index: 65;
  padding: 6px;
  overflow: auto;
  background: var(--panel);
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 12px;
  box-shadow: 0 12px 36px #16212e26;
}
.account-popup-heading {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 8px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 4px;
}
.account-popup-heading > div {
  min-width: 0;
  display: grid;
  gap: 2px;
  overflow-wrap: anywhere;
}
.account-popup-heading strong {
  font-size: 14px;
}
.account-popup-heading small {
  font-size: 12px;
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
@media (max-width: 760px) {
  .account-trigger-header {
    min-width: 34px;
    min-height: 34px;
  }
}
</style>
