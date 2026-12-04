<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { opaqueId, request } from './api'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const emit = defineEmits<{ changed: []; fail: [error: unknown] }>()
const open = ref(false),
  busy = ref(false)
const selfService = ref(false)
const policyReady = ref(false)
const method = ref<'password' | 'private_key'>('password')
const password = ref(''),
  privateKey = ref(''),
  passphrase = ref(''),
  notice = ref('')
function toggleForm() {
  open.value = !open.value
  clearSecrets()
}
function clearSecrets() {
  password.value = privateKey.value = passphrase.value = ''
}
async function readKey(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  if (file.size > 16384) {
    notice.value = '私钥文件超过 16 KB。'
    input.value = ''
    return
  }
  try {
    const content = await file.text()
    if (active && open.value && method.value === 'private_key' && input.isConnected)
      privateKey.value = content
  } catch {
    if (active) notice.value = '无法读取私钥文件。'
  } finally {
    input.value = ''
  }
}
function usePending(item: Schema<'EnvironmentRequestView'>) {
  form.value = {
    label: item.label,
    address: item.address,
    port: item.port,
    linuxUser: item.linuxUser,
    socketPath: item.socketPath,
  }
  clearSecrets()
  open.value = true
}
const approvals = ref<Schema<'ApprovalView'>[]>([]),
  pending = ref<Schema<'EnvironmentRequestView'>[]>([])
const form = ref<Schema<'EnvironmentBody'>>({
  label: '',
  address: '',
  port: 22,
  linuxUser: '',
  socketPath: '',
})
function defaultSocket(user: string) {
  return /^[a-zA-Z_][a-zA-Z0-9_.-]{0,63}$/.test(user)
    ? `/home/${user}/.codex/app-server-control/app-server-control.sock`
    : ''
}
function defaultLabel(user: string, address: string) {
  return user && address ? `${user}@${address}` : ''
}
watch(
  () => [form.value.linuxUser, form.value.address] as const,
  ([user, address], [oldUser, oldAddress]) => {
    if (!form.value.socketPath || form.value.socketPath === defaultSocket(oldUser))
      form.value.socketPath = defaultSocket(user)
    if (!form.value.label || form.value.label === defaultLabel(oldUser, oldAddress))
      form.value.label = defaultLabel(user, address)
  },
)
let active = true
let revision = 0
onBeforeUnmount(() => {
  active = false
  clearSecrets()
})
async function refresh() {
  const rev = ++revision
  try {
    const [bindings, requests, policy] = await Promise.all([
      request<Schema<'ApprovalList'>>('/api/v2/approved-bindings'),
      request<Schema<'EnvironmentRequestList'>>('/api/v2/environment-requests'),
      request<Schema<'EnrollmentPolicy'>>('/api/v2/enrollment-policy'),
    ])
    if (!active || rev !== revision) return
    approvals.value = bindings.items.filter((b) => !b.targetId)
    pending.value = requests.items
    selfService.value = policy.selfService
    policyReady.value = true
  } catch (e) {
    if (active && rev === revision) emit('fail', e)
  }
}
async function action(work: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  try {
    await work()
    if (active) {
      await refresh()
      emit('changed')
    }
  } catch (e) {
    if (active) emit('fail', e)
  } finally {
    busy.value = false
  }
}
async function claim(id: string) {
  await request('/api/v2/targets', { approvalId: id })
}
function submit() {
  void action(async () => {
    notice.value = ''
    if (selfService.value) {
      const credential =
        method.value === 'password'
          ? { method: 'password', password: password.value, operationId: opaqueId() }
          : {
              method: 'private_key',
              privateKey: privateKey.value,
              passphrase: passphrase.value || null,
              operationId: opaqueId(),
            }
      clearSecrets()
      const { label, address, port, linuxUser } = form.value
      const result = await request<Schema<'ConnectionStatus'>>('/api/v2/enroll-ssh', {
        label,
        address,
        port,
        linuxUser,
        credential,
      })
      if (active)
        notice.value =
          result.state === 'online' ? 'SSH 验证成功，环境已连接。' : '环境已登记，请在管理连接中查看状态。'
    } else {
      const result = await request<Schema<'EnrollmentResult'>>('/api/v2/environment-requests', form.value)
      if (active && result.approvalId) await claim(result.approvalId)
      if (active && !result.approvalId) notice.value = '登记申请已提交，等待部署者核准。'
    }
    if (active) open.value = false
  })
}
onMounted(refresh)
</script>
<template>
  <div class="central-actions">
    <button class="outline" :aria-expanded="open" :disabled="!policyReady || busy" @click="toggleForm">
      {{ open ? '收起登记表' : '添加运行环境' }}
    </button>
    <button v-if="pending.length || open || !policyReady" class="outline" :disabled="busy" @click="refresh">
      刷新登记状态
    </button>
  </div>
  <p v-if="notice" class="muted small" role="status">{{ notice }}</p>
  <form v-if="open" class="central-enroll-form" @submit.prevent="submit">
    <label
      >主机 IP<input
        v-model.trim="form.address"
        required
        maxlength="45"
        autocapitalize="none"
        spellcheck="false"
    /></label>
    <label>SSH 端口<input v-model.number="form.port" type="number" required min="1" max="65535" /></label>
    <label
      >Linux 用户<input
        v-model.trim="form.linuxUser"
        required
        maxlength="64"
        autocapitalize="none"
        spellcheck="false"
    /></label>
    <div class="enrollment-field">
      <label
        >环境名称<input
          v-model.trim="form.label"
          required
          maxlength="120"
          placeholder="自动生成 user@hostname"
      /></label>
      <button
        v-if="form.label !== defaultLabel(form.linuxUser, form.address)"
        type="button"
        class="outline"
        @click="form.label = defaultLabel(form.linuxUser, form.address)"
      >
        使用默认名称
      </button>
    </div>
    <div class="enrollment-field">
      <label
        >Codex Socket 绝对路径<input
          :value="selfService ? defaultSocket(form.linuxUser) : form.socketPath"
          @input="form.socketPath = ($event.target as HTMLInputElement).value"
          :readonly="selfService"
          placeholder="根据 Linux 用户自动生成"
          required
          maxlength="107"
          autocapitalize="none"
          spellcheck="false"
      /></label>
      <button
        v-if="!selfService && form.socketPath !== defaultSocket(form.linuxUser)"
        type="button"
        class="outline"
        @click="form.socketPath = defaultSocket(form.linuxUser)"
      >
        使用默认路径
      </button>
    </div>
    <template v-if="selfService">
      <label
        >SSH 认证方式<select v-model="method" @change="clearSecrets()">
          <option value="password">密码</option>
          <option value="private_key">私钥</option>
        </select></label
      >
      <label v-if="method === 'password'"
        >SSH 密码<input v-model="password" type="password" required maxlength="1024" autocomplete="off"
      /></label>
      <template v-else>
        <label
          >OpenSSH Ed25519 私钥<textarea
            v-model="privateKey"
            rows="4"
            required
            maxlength="16384"
            autocomplete="off"
            spellcheck="false"
          />
        </label>
        <label>上传私钥文件<input type="file" @change="readKey" /></label>
        <label
          >私钥解密口令（可选）<input
            v-model="passphrase"
            type="password"
            maxlength="1024"
            autocomplete="off"
        /></label>
      </template>
      <p class="muted small">
        仅连接部署允许的可信 SSH 主机；临时密码及上传私钥不保存。验证成功后才登记环境。
      </p>
    </template>
    <p v-else class="muted small">自助 SSH 登记未配置；当前使用人工核准流程。</p>
    <button class="primary" :disabled="busy">
      {{ busy ? '正在验证…' : selfService ? '验证并连接' : '提交登记' }}
    </button>
  </form>
  <div v-for="item in pending" :key="item.id" class="central-row">
    <div>
      <strong>{{ item.label }}</strong>
      <p class="muted small">待核准 · {{ item.linuxUser }}@{{ item.address }} · {{ item.port }}</p>
    </div>
    <button v-if="selfService" class="outline" :disabled="busy" @click="usePending(item)">
      使用 SSH 连接
    </button>
    <button
      class="outline"
      :disabled="busy"
      @click="
        action(async () => {
          await request('/api/v2/environment-requests/' + item.id, undefined, 'DELETE')
        })
      "
    >
      取消登记
    </button>
  </div>
  <div v-for="item in approvals" :key="item.id" class="central-row">
    <div>
      <strong>{{ item.label }}</strong>
      <p class="muted small">{{ item.linuxUser }}@{{ item.address }} · {{ item.port }}</p>
      <small class="fingerprint">{{ item.hostFingerprint }}</small>
    </div>
    <button class="outline" :disabled="busy" @click="action(() => claim(item.id))">添加已核准环境</button>
  </div>
</template>
<style scoped>
.central-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 0.5rem;
  margin-block: 0.75rem;
}
.central-enroll-form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
  gap: 0.75rem;
  align-items: end;
  margin: 1rem 0;
}
.central-enroll-form label,
.enrollment-field {
  display: grid;
  gap: 0.25rem;
  font-size: 0.9rem;
}
.central-enroll-form input,
.central-enroll-form select,
.central-enroll-form textarea {
  font-size: 1rem;
  min-width: 0;
}
.fingerprint {
  overflow-wrap: anywhere;
}
</style>
