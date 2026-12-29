<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { request, type ApiSchema } from './api'

const path = '/api/v2/notifications'
const state = ref<ApiSchema<'NotificationStatus'>>()
const busy = ref(false)
const message = ref('')
const bark = ref('')
const supported =
  window.isSecureContext &&
  'serviceWorker' in navigator &&
  'PushManager' in window &&
  'Notification' in window
const denied = ref(supported && Notification.permission === 'denied')
async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try {
    await action()
  } catch {
    message.value = '操作未确认，请检查网络和系统通知权限后重新打开设置。'
  } finally {
    busy.value = false
  }
}
function load() {
  return run(async () => {
    state.value = await request(path)
  })
}
onMounted(load)
let disposed = false
onBeforeUnmount(() => {
  disposed = true
})
async function change(body: ApiSchema<'NotificationChange'>) {
  if (disposed) return
  state.value = await request(path, body, 'PUT')
}
function togglePush() {
  void run(async () => {
    const current = state.value
    if (!current) return
    if (current.enabled) {
      await change({ subscription: null })
      const registration = await navigator.serviceWorker?.getRegistration()
      const subscription = await registration?.pushManager.getSubscription()
      if (!disposed) await subscription?.unsubscribe()
      return
    }
    if ((await Notification.requestPermission()) !== 'granted') {
      denied.value = Notification.permission === 'denied'
      message.value = '未获得通知权限。'
      return
    }
    const registration = await navigator.serviceWorker.getRegistration()
    if (!registration?.active) {
      message.value = '通知服务尚未就绪，请刷新页面后再试。'
      return
    }
    const key = Uint8Array.from(atob(current.publicKey.replace(/-/g, '+').replace(/_/g, '/')), (c) =>
      c.charCodeAt(0),
    )
    const existing = await registration.pushManager.getSubscription()
    if (disposed) return
    if (
      existing &&
      String(new Uint8Array(existing.options.applicationServerKey ?? new ArrayBuffer(0))) !== String(key)
    )
      await existing.unsubscribe()
    const subscription = await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: key,
    })
    const keys = subscription.toJSON().keys
    if (!keys) throw new Error()
    await change({
      subscription: { endpoint: subscription.endpoint, keys: { auth: keys.auth, p256dh: keys.p256dh } },
    })
  })
}
function toggleBark() {
  void run(async () => {
    const barkKey = state.value?.bark ? null : bark.value.trim()
    bark.value = ''
    await change({ barkKey })
  })
}
function test() {
  void run(async () => {
    const result = await request<ApiSchema<'DeliveryResult'>>(path + '/test', {})
    message.value = {
      web: '系统推送服务已接收，请查看本机通知。',
      bark: 'Bark 已接收，请查看手机通知。',
      failed: '发送失败，请检查通知权限或 Bark 密钥。',
    }[result.channel]
    if (disposed) return
    state.value = await request(path)
  })
}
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
