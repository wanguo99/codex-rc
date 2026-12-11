<script setup lang="ts">
import { backdropDismiss } from './backdropDismiss'
import { computed, ref } from 'vue'
import { useDialogFocus } from './dialogFocus'
const props = defineProps<{
  name: string
  roleLabel: string
  authLabel: string
  modeLabel: string
  workspace?: string
  canChangePassword: boolean
  canDevices: boolean
  devicesLabel?: string
  canRecover?: boolean
}>()
const emit = defineEmits<{ close: []; password: []; recovery: []; devices: []; clearDevice: [] }>()
const cleared = ref(false)
function clearDevice() {
  if (!window.confirm('清除当前工作区在本浏览器保存的界面缓存和未发送草稿？账号已同步的设置仍可重新读取。'))
    return
  emit('clearDevice')
  cleared.value = true
}
const { trap } = useDialogFocus()
const avatar = computed(() => Array.from(props.name.trim())[0]?.toLocaleUpperCase() || '·')

const backdropEvents = backdropDismiss(() => emit('close'))
</script>
<template>
  <div class="modal-scrim" v-on="backdropEvents">
    <section
      ref="dialog"
      class="dialog account-profile"
      role="dialog"
      aria-modal="true"
      aria-label="用户资料"
      @keydown="trap"
      @keydown.esc.stop="emit('close')"
    >
      <header class="dialog-header">
        <h2>用户资料</h2>
        <button class="icon-btn dialog-close" aria-label="关闭用户资料" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body profile-body">
        <div class="profile-identity">
          <span class="profile-avatar" aria-hidden="true">{{ avatar }}</span>
          <div>
            <strong>{{ name }}</strong>
            <p class="muted small">{{ roleLabel }}</p>
          </div>
        </div>
        <dl class="profile-fields">
          <div>
            <dt>登录账号</dt>
            <dd>{{ name }}</dd>
          </div>
          <div>
            <dt>身份</dt>
            <dd>{{ roleLabel }}</dd>
          </div>
          <div>
            <dt>登录方式</dt>
            <dd>{{ authLabel }}</dd>
          </div>
          <div>
            <dt>运行模式</dt>
            <dd>{{ modeLabel }}</dd>
          </div>
          <div v-if="workspace">
            <dt>工作区</dt>
            <dd>{{ workspace }}</dd>
          </div>
        </dl>
        <div class="profile-actions">
          <button v-if="canChangePassword" class="outline" @click="emit('password')">修改密码</button>
          <button v-if="canRecover" class="outline" @click="emit('recovery')">找回设置</button>
          <button v-if="canDevices" class="outline" @click="emit('devices')">
            {{ devicesLabel || '设备管理' }}
          </button>
          <button class="outline" @click="clearDevice">清除本设备界面数据</button>
        </div>
        <p v-if="cleared" role="status">已清除本设备的工作区缓存和草稿。</p>
        <p class="muted small">登录身份由当前服务验证。退出登录不会中断正在运行的 Codex 会话。</p>
      </div>
    </section>
  </div>
</template>
<style scoped>
.account-profile {
  max-width: 400px;
}
.profile-body {
  display: grid;
  gap: 14px;
}
.profile-identity {
  display: flex;
  align-items: center;
  gap: 12px;
}
.profile-avatar {
  display: grid;
  place-items: center;
  width: 50px;
  height: 50px;
  flex: none;
  border-radius: 50%;
  color: var(--chat-link);
  background: var(--chat-inset-bg);
  font-size: 21px;
  font-weight: 700;
}
.profile-identity > div {
  min-width: 0;
  overflow-wrap: anywhere;
}
.profile-identity strong {
  font-size: 17px;
}
.profile-fields {
  margin: 0;
  display: grid;
  gap: 0;
}
.profile-fields > div {
  display: grid;
  grid-template-columns: 92px minmax(0, 1fr);
  align-items: baseline;
  gap: 8px;
  padding: 9px 0;
  border-bottom: 1px solid var(--border);
  font-size: 13px;
}
.profile-fields dt {
  color: var(--muted);
}
.profile-fields dd {
  margin: 0;
  overflow-wrap: anywhere;
}
.profile-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.profile-actions .outline {
  min-height: 34px;
}
</style>
