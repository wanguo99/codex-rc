<script setup lang="ts">
import { useDialogFocus } from './dialogFocus'
const { dialog, trap } = useDialogFocus()
import { onMounted, ref } from 'vue'
import { request } from './api'
import type { components } from './generated-central-api'
type View = components['schemas']['CentralPushView']
type Row = { target: string; label: string; thread: { id: string; title: string } }
const props = defineProps<{ rows: Row[] }>()
const emit = defineEmits<{ close: [] }>()
const supported = 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window
const status = ref<View | null>(null),
  paused = ref(false),
  muted = ref<string[]>([]),
  busy = ref(false),
  error = ref('')
const key = (target: string, thread: string) => JSON.stringify([target, thread])
function apply(value: View) {
  status.value = value
  paused.value = value.paused
  muted.value = value.mutedThreads.map((m) => key(m.targetId, m.threadId))
}
async function refresh() {
  try {
    apply(await request<View>('/api/v2/push'))
  } catch (e) {
    error.value = e instanceof Error ? e.message : '通知设置不可用。'
  }
}
function decode(value: string) {
  const raw = atob(value.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (value.length % 4)) % 4))
  return Uint8Array.from(raw, (c) => c.charCodeAt(0))
}
async function notificationRegistration() {
  const scope = location.pathname === '/central/' ? '/central/' : '/'
  const registration = await navigator.serviceWorker.getRegistration(scope)
  if (registration?.scope === location.origin + scope) return registration
}
async function enable() {
  if (!supported || !status.value?.publicKey || busy.value) return
  busy.value = true
  error.value = ''
  try {
    if ((await Notification.requestPermission()) !== 'granted') throw new Error('未授予通知权限。')
    const registration = await notificationRegistration()
    if (!registration?.active) throw new Error('通知服务尚未就绪。')
    const subscription =
      (await registration.pushManager.getSubscription()) ??
      (await registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: decode(status.value.publicKey),
      }))
    const value = subscription.toJSON()
    if (!value.endpoint || !value.keys) throw new Error('订阅数据不可用。')
    apply(
      await request<View>('/api/v2/push', {
        endpoint: value.endpoint,
        keys: value.keys,
        paused: paused.value,
        mutedThreads: muted.value.map((v) => {
          const [targetId, threadId] = JSON.parse(v)
          return { targetId, threadId }
        }),
      }),
    )
  } catch (e) {
    error.value = e instanceof Error ? e.message : '通知订阅失败。'
  } finally {
    busy.value = false
  }
}
async function disable() {
  busy.value = true
  error.value = ''
  try {
    await request('/api/v2/push', undefined, 'DELETE')
    if (supported) {
      const registration = await notificationRegistration()
      await (await registration?.pushManager.getSubscription())?.unsubscribe()
    }
    await refresh()
  } catch (e) {
    error.value = e instanceof Error ? e.message : '取消订阅失败。'
  } finally {
    busy.value = false
  }
}
onMounted(refresh)
</script>
<template>
  <div class="modal-scrim" @click.self="!busy && emit('close')">
    <section
      class="dialog"
      ref="dialog"
      @keydown="trap"
      role="dialog"
      aria-modal="true"
      aria-label="中心通知设置"
      @keydown.esc="!busy && emit('close')"
    >
      <header class="dialog-header">
        <h2>中心通知设置</h2>
        <button
          class="dialog-close icon-btn"
          aria-label="关闭通知设置"
          :disabled="busy"
          @click="emit('close')"
        >
          ×
        </button>
      </header>
      <div class="dialog-body notification-settings">
        <p class="muted">
          仅向此设备发送通用待处理、任务结束或连接状态，点击后重新核验环境和会话权限。不包含命令、文件或聊天内容。
        </p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="!supported" class="muted">当前浏览器不支持 Web Push；手机可能需要先添加到主屏幕。</p>
        <p v-else-if="status && !status.available" class="muted">
          中心服务尚未配置 CODEX_RC_CENTRAL_PUSH_CONTACT。
        </p>
        <template v-else-if="status?.available">
          <label><input type="checkbox" v-model="paused" />暂停通知</label>
          <h3>静音会话</h3>
          <label v-for="row in props.rows" :key="key(row.target, row.thread.id)"
            ><input type="checkbox" v-model="muted" :value="key(row.target, row.thread.id)" />{{
              row.label
            }}
            · {{ row.thread.title }}</label
          >
          <button class="primary" :disabled="busy" @click="enable">
            {{ status.subscribed ? '更新订阅' : '启用后台通知' }}
          </button>
        </template>
        <button v-if="status?.subscribed" class="outline" :disabled="busy" @click="disable">取消订阅</button>
      </div>
      <footer class="dialog-footer">
        <button class="outline" :disabled="busy" @click="emit('close')">关闭</button>
      </footer>
    </section>
  </div>
</template>
