<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { request, type ApiSchema } from './api'
import { copyText } from './markdown'
type Device = ApiSchema<'DeviceView'>
defineProps<{ sshOnly?: boolean; pairingEnabled: boolean; passwordMode?: boolean }>()
const emit = defineEmits<{ close: []; changePassword: [] }>()
const items = ref<Device[]>([]),
  current = ref(''),
  label = ref(''),
  role = ref('read'),
  code = ref(''),
  error = ref(''),
  readError = ref(''),
  busy = ref(false)
const roleNames: Record<string, string> = {
  owner: '所有者',
  read: '仅查看',
  message: '查看与发送',
  interactive: '查看、发送与人工审批',
}
let readController = new AbortController()
onBeforeUnmount(() => readController.abort())
async function refresh() {
  readController.abort()
  const controller = new AbortController()
  readController = controller
  readError.value = ''
  try {
    const result = await request<ApiSchema<'DevicesResponse'>>(
      '/api/v1/devices',
      undefined,
      'GET',
      controller.signal,
    )
    if (controller.signal.aborted) return
    items.value = result.items
    current.value = result.currentDeviceId
  } catch (e) {
    if (!controller.signal.aborted) readError.value = (e as Error).message
  }
}
async function pair() {
  busy.value = true
  error.value = ''
  code.value = ''
  try {
    const result = await request<ApiSchema<'PairingResponse'>>('/api/v1/devices/pairings', {
      label: label.value.trim(),
      role: role.value,
    })
    code.value = result.code
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function revoke(id: string) {
  if (!window.confirm('撤销此设备的远程访问授权？不会中断 Codex 会话。')) return
  try {
    await request(`/api/v1/devices/${encodeURIComponent(id)}`, undefined, 'DELETE')
    await refresh()
  } catch (e) {
    error.value = (e as Error).message
  }
}
onMounted(refresh)
</script>
<template>
  <div class="modal-scrim" @click.self="emit('close')">
    <section class="dialog" role="dialog" aria-modal="true" aria-label="设备授权">
      <header class="dialog-header">
        <div>
          <p class="eyebrow">SECURITY</p>
          <h2>可信设备</h2>
        </div>
        <button class="icon-btn dialog-close" title="关闭" @click="emit('close')">×</button>
      </header>
      <div class="dialog-body">
        <p v-if="error || readError" class="error">{{ error || readError }}</p>
        <div v-for="d in items" :key="d.id" class="device-row">
          <div>
            <strong>{{ d.label }}</strong>
            <p class="muted small">
              {{ roleNames[d.role] ?? d.role }} ·
              {{ d.id === current ? '当前设备' : new Date(d.createdAt * 1000).toLocaleDateString() }}
            </p>
            <p v-if="d.authMethod === 'ssh'" class="muted small">
              SSH · Linux {{ d.linuxUser }} (UID {{ d.linuxUid }})
            </p>
          </div>
          <button v-if="d.id !== current" class="outline" @click="revoke(d.id)">撤销</button>
        </div>
        <form v-if="pairingEnabled" class="pair-form" @submit.prevent="pair">
          <h3>配对其他设备</h3>
          <label>设备名称<input v-model="label" maxlength="80" placeholder="例如：手机" required /></label
          ><label
            >访问权限<select v-model="role">
              <option value="read">仅查看</option>
              <option value="message">查看与发送</option>
              <option value="interactive">查看、发送与人工审批</option>
            </select></label
          ><button class="primary" :disabled="busy || !label.trim()">生成一次性配对码</button>
        </form>
        <p v-if="sshOnly" class="muted small">
          SSH-only 模式不提供设备配对；浏览器使用已认证的当前 Linux 用户通道。撤销浏览器设备不会终止 SSH
          隧道。
        </p>
        <button v-if="passwordMode" class="outline" @click="emit('changePassword')">修改密码</button>
        <p v-if="passwordMode" class="muted small">使用用户名和密码登录新设备，可在这里撤销已有设备。</p>
        <div v-if="pairingEnabled && code" class="pair-result">
          <p>仅在可信设备的配对登录页面输入。5 分钟有效，只能使用一次。</p>
          <code>{{ code }}</code><button class="outline" @click="copyText(code)">复制配对码</button>
        </div>
      </div>
    </section>
  </div>
</template>
<style scoped>
.device-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
}
.pair-form {
  display: grid;
  gap: 12px;
  margin-top: 20px;
}
.pair-form label {
  display: grid;
  gap: 6px;
}
.pair-form input,
.pair-form select {
  padding: 10px;
  border: 1px solid var(--field-border);
  border-radius: 8px;
}
.pair-result {
  margin-top: 16px;
  display: grid;
  gap: 8px;
  overflow-wrap: anywhere;
}
</style>
