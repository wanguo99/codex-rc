<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { request } from './api'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const emit = defineEmits<{ changed: []; fail: [error: unknown] }>()
const open = ref(false),
  busy = ref(false)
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
})
async function refresh() {
  const rev = ++revision
  try {
    const [bindings, requests] = await Promise.all([
      request<Schema<'ApprovalList'>>('/api/v2/approved-bindings'),
      request<Schema<'EnvironmentRequestList'>>('/api/v2/environment-requests'),
    ])
    if (!active || rev !== revision) return
    approvals.value = bindings.items.filter((b) => !b.targetId)
    pending.value = requests.items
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
    const result = await request<Schema<'EnrollmentResult'>>('/api/v2/environment-requests', form.value)
    if (active && result.approvalId) await claim(result.approvalId)
    if (active) open.value = false
  })
}
onMounted(refresh)
</script>
<template>
  <div class="central-actions">
    <button class="outline" :aria-expanded="open" @click="open = !open">
      {{ open ? '收起登记表' : '添加运行环境' }}
    </button>
    <button v-if="pending.length || open" class="outline" :disabled="busy" @click="refresh">
      刷新登记状态
    </button>
  </div>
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
          v-model.trim="form.socketPath"
          placeholder="根据 Linux 用户自动生成"
          required
          maxlength="107"
          autocapitalize="none"
          spellcheck="false"
      /></label>
      <button
        v-if="form.socketPath !== defaultSocket(form.linuxUser)"
        type="button"
        class="outline"
        @click="form.socketPath = defaultSocket(form.linuxUser)"
      >
        使用默认路径
      </button>
    </div>
    <button class="primary" :disabled="busy">提交登记</button>
  </form>
  <div v-for="item in pending" :key="item.id" class="central-row">
    <div>
      <strong>{{ item.label }}</strong>
      <p class="muted small">待核准 · {{ item.linuxUser }}@{{ item.address }} · {{ item.port }}</p>
    </div>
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
.central-enroll-form input {
  font-size: 1rem;
  min-width: 0;
}
.fingerprint {
  overflow-wrap: anywhere;
}
</style>
