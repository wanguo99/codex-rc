<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { request, type ApiSchema } from './api'
import type { ThreadSummary } from './types'
import { useDialogFocus } from './dialogFocus'
const props = defineProps<{ threads: Pick<ThreadSummary, 'id' | 'title'>[] }>()
const emit = defineEmits<{ close: [] }>()
const { dialog, trap } = useDialogFocus()
type PushStatus = ApiSchema<'PushStatusResponse'>
const status = ref<PushStatus | null>(null),
  paused = ref(false),
  muted = ref<string[]>([]),
  error = ref(''),
  readError = ref(''),
  busy = ref(false)
const supported =
  window.isSecureContext &&
  'serviceWorker' in navigator &&
  'PushManager' in window &&
  'Notification' in window
let readController = new AbortController()
onBeforeUnmount(() => readController.abort())
async function refresh() {
  readController.abort()
  const controller = new AbortController()
  readController = controller
  readError.value = ''
  try {
    const r = await request<PushStatus>('/api/v1/push', undefined, 'GET', controller.signal)
    if (controller.signal.aborted) return
    status.value = r
    paused.value = r.paused
    muted.value = r.mutedThreads ?? []
  } catch (e) {
    if (!controller.signal.aborted) readError.value = (e as Error).message
  }
}
function decode(key: string) {
  const raw = atob(key.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (key.length % 4)) % 4))
  return Uint8Array.from(raw, (c) => c.charCodeAt(0))
}
async function enable() {
  if (!supported || !status.value?.publicKey) return
  busy.value = true
  error.value = ''
  try {
    const permission = await Notification.requestPermission()
    if (permission !== 'granted') throw new Error('浏览器未授予通知权限。')
    const registration = await Promise.race([
      navigator.serviceWorker.ready,
      new Promise<never>((_, reject) =>
        window.setTimeout(() => reject(new Error('通知服务尚未就绪，请刷新后重试。')), 8000),
      ),
    ])
    const subscription =
      (await registration.pushManager.getSubscription()) ??
      (await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: decode(status.value.publicKey),
      }))
    const data = subscription.toJSON()
    if (!data.endpoint || !data.keys) throw new Error('订阅数据不可用。')
    status.value = await request<PushStatus>('/api/v1/push', {
      endpoint: data.endpoint,
      keys: data.keys,
      paused: paused.value,
      mutedThreads: muted.value,
    })
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function disable() {
  busy.value = true
  error.value = ''
  try {
    await request('/api/v1/push', undefined, 'DELETE')
    if (supported) {
      const registration = await navigator.serviceWorker.getRegistration()
      await (await registration?.pushManager.getSubscription())?.unsubscribe()
    }
    await refresh()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
onMounted(refresh)
</script>
<template>
  <div class="modal-scrim" @click.self="emit('close')">
    <section
      ref="dialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-label="通知设置"
      @keydown="trap"
      @keydown.esc.stop="!busy && emit('close')"
    >
      <header class="dialog-header">
        <div>
          <p class="eyebrow">NOTIFICATIONS</p>
          <h2>通知设置</h2>
        </div>
        <button class="dialog-close icon-btn" aria-label="关闭通知设置" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body notification-settings">
        <p class="muted">
          通知只显示需要处理、任务结束或连接异常等通用状态。点击后重新验证登录及会话权限，不包含聊天内容、代码或命令。
        </p>
        <p v-if="error || readError" class="error">{{ error || readError }}</p>
        <p v-if="!supported" class="muted">当前浏览器不支持 Web Push；手机可能需要先添加到主屏幕。</p>
        <p v-else-if="status && !status.available" class="muted">
          服务器尚未配置通知服务（CODEX_RC_PUSH_CONTACT）。
        </p>
        <template v-else-if="status?.available"
          ><label><input type="checkbox" v-model="paused" />暂停通知（免打扰）</label>
          <h3>静音会话</h3>
          <label v-for="t in threads" :key="t.id"
            ><input type="checkbox" v-model="muted" :value="t.id" />{{ t.title }}</label
          ><button class="primary" :disabled="busy" @click="enable">
            {{ status.subscribed ? '更新通知设置' : '启用后台通知' }}</button
          ><button v-if="status.subscribed" class="outline" :disabled="busy" @click="disable">
            取消订阅
          </button></template
        >
      </div>
    </section>
  </div>
</template>
<style scoped>
.notification-settings {
  display: grid;
  gap: 10px;
}
.notification-settings label {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 36px;
  overflow-wrap: anywhere;
}
</style>
