<script setup lang="ts">
import type { NotificationPort } from '../../ports/notifications'
import { useDeviceNotifications } from './useDeviceNotifications'

const props = defineProps<{ port: NotificationPort }>()
const { state, busy, message, bark, supported, denied, load, togglePush, toggleBark, test } =
  useDeviceNotifications(props.port)
</script>
<template>
  <div class="channels">
    <strong>本机通知</strong>
    <template v-if="state">
      <div class="channel">
        <span>系统推送</span>
        <button
          class="outline"
          :disabled="busy || (!state.enabled && (!supported || denied))"
          @click="togglePush"
        >
          {{ state.enabled ? '关闭推送' : '开启推送' }}
        </button>
      </div>
      <small v-if="!supported">请使用 HTTPS。在 iPhone 上，请先添加到主屏幕，再从主屏幕打开。</small>
      <small v-else-if="denied">请先在系统设置中允许此应用发送通知。</small>
      <div class="channel">
        <span>Bark 备用</span>
        <button
          class="outline"
          :disabled="busy || (!state.bark && !/^[A-Za-z0-9_-]{8,128}$/.test(bark.trim()))"
          @click="toggleBark"
        >
          {{ state.bark ? '移除 Bark' : '启用 Bark' }}
        </button>
      </div>
      <input
        v-if="!state.bark"
        type="password"
        autocomplete="off"
        aria-label="Bark 设备密钥"
        placeholder="Bark 设备密钥（可选）"
        v-model="bark"
        maxlength="128"
      />
      <small
        >系统推送未开启或发送失败时，才使用 Bark。启用后，api.day.app
        会收到设备密钥、事件类型和临时跳转链接，不含会话正文。</small
      >
      <button v-if="state.enabled || state.bark" class="outline" :disabled="busy" @click="test">
        发送测试通知
      </button>
      <small>本机设置即时生效，退出登录后清除。</small>
    </template>
    <button v-else class="outline" :disabled="busy" @click="load">
      {{ busy ? '正在读取…' : '重新读取' }}
    </button>
    <div role="status" v-if="message">{{ message }}</div>
  </div>
</template>
<style scoped>
.channels {
  display: grid;
  gap: 8px;
  min-width: 0;
}
.channel {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: wrap;
}
small {
  line-height: 1.5;
  color: var(--muted);
  overflow-wrap: anywhere;
}
input {
  min-width: 0;
  width: 100%;
  background: var(--field-bg);
  color: var(--field-text);
  border: 1px solid var(--field-border);
  border-radius: 7px;
  padding: 8px;
  font-size: 16px;
}
button {
  font-size: 13px;
  min-height: 38px;
}
</style>
