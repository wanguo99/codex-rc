<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ApiError, opaqueId, request } from './api'
import type { components } from './generated-api-v2'
import { readSshKeyFile } from './sshKeyFile'
import WorkspaceModal from './workspace/WorkspaceModal.vue'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const props = defineProps<{ enroll?: boolean; locked: boolean }>()
const ready = ref('')
const createFirst = ref(false)
let attempt = new AbortController()
let secretVersion = 0
const emit = defineEmits<{ view: [target: string, create?: boolean]; changed: []; fail: [error: unknown] }>()
const open = defineModel<boolean>('open', { required: true })
const busy = ref(false)
const addButton = ref<HTMLButtonElement>()
let actionVersion = 0
const selfService = ref(false)
const platformNames = { linux: 'Linux', windows: 'Windows 原生', macos: 'macOS' }
type Platform = keyof typeof platformNames
const platforms = ref<Platform[]>(['linux'])
const multiPlatform = computed(() => platforms.value.length > 1)
const firstUseAvailable = ref(false)
const hostConfirmation = ref<{ address: string; fingerprint: string; detected: Platform | 'unknown' } | null>(
  null,
)
const choice = ref<'' | Platform>('')
let resolveHostConfirmation: ((accepted: boolean) => void) | undefined
function confirmHost(accepted: boolean) {
  hostConfirmation.value = null
  resolveHostConfirmation?.(accepted)
  resolveHostConfirmation = undefined
}
const platform = ref<Platform>('linux')
const directForm = computed(() => selfService.value || platform.value !== 'linux')
const policyReady = ref(false)
const canRememberPassword = ref(false)
const rememberPassword = ref(false)
const method = ref<'password' | 'private_key'>('password')
const password = ref(''),
  privateKey = ref(''),
  passphrase = ref(''),
  notice = ref(''),
  formError = ref('')
function closeForm() {
  if (props.locked || hostConfirmation.value || (busy.value && !directForm.value)) return
  attempt.abort()
  actionVersion++
  busy.value = false
  clearSecrets()
  formError.value = ''
  open.value = false
}
function openForm() {
  form.value = { label: '', address: '', linuxUser: '', port: 22, socketPath: '' }
  platform.value = 'linux'
  method.value = 'password'
  ready.value = notice.value = ''
  open.value = true
  formError.value = ''
  rememberPassword.value = false
  clearSecrets()
}
function clearSecrets() {
  secretVersion++
  password.value = privateKey.value = passphrase.value = ''
}
async function readKey(event: Event) {
  const input = event.target as HTMLInputElement
  const version = ++secretVersion
  const current = () =>
    version === secretVersion && active && open.value && method.value === 'private_key' && input.isConnected
  try {
    const content = await readSshKeyFile(input)
    if (content !== undefined && current()) privateKey.value = content
  } catch (e) {
    if (current()) formError.value = (e as Error).message
  }
}
function usePending(item: Schema<'EnvironmentRequestView'>) {
  platform.value = 'linux'
  rememberPassword.value = false
  formError.value = ''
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
watch(
  () => [form.value.address, form.value.linuxUser, form.value.port, platform.value],
  () => {
    changePlatform()
    attempt.abort()
    confirmHost(false)
  },
  { flush: 'sync' },
)
let active = true
let revision = 0
onBeforeUnmount(() => {
  active = false
  attempt.abort()
  confirmHost(false)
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
    approvals.value = policy.directOnly ? [] : bindings.items.filter((b) => !b.targetId)
    pending.value = requests.items
    selfService.value = policy.selfService
    const available: Platform[] = ['linux']
    if (policy.windowsAvailable) available.push('windows')
    if (policy.macosAvailable) available.push('macos')
    platforms.value = available
    firstUseAvailable.value = policy.firstUseAvailable === true
    if (!available.includes(platform.value)) platform.value = 'linux'
    canRememberPassword.value = policy.canRememberPassword ?? false
    if (!policyReady.value && props.enroll) open.value = true
    policyReady.value = true
  } catch (e) {
    if (active && rev === revision) emit('fail', e)
  }
}
async function action(work: () => Promise<void>) {
  if (busy.value) return
  const version = ++actionVersion
  busy.value = true
  formError.value = ''
  try {
    await work()
    if (active && version === actionVersion) {
      await refresh()
      emit('changed')
    }
  } catch (e) {
    if (active && version === actionVersion) {
      if (e instanceof ApiError && e.status === 401) emit('fail', e)
      else formError.value = e instanceof Error ? e.message : '操作未完成，请重试。'
    }
  } finally {
    if (version === actionVersion) busy.value = false
  }
}
async function claim(id: string) {
  await request('/api/v2/targets', { approvalId: id })
}
function submit() {
  void action(async () => {
    notice.value = ready.value = ''
    if (directForm.value) {
      attempt.abort()
      const { signal } = (attempt = new AbortController())
      const { label, address, port, linuxUser } = form.value
      let selected: Platform = platform.value
      let confirmationId: string | undefined
      if ((firstUseAvailable.value || multiPlatform.value) && selfService.value) {
        const host = await request<Schema<'SSHHostConfirmation'>>(
          '/api/v2/ssh-host-check',
          {
            address,
            port,
            linuxUser,
          },
          'POST',
          signal,
        )
        if (!active || signal.aborted) return
        if (host.sshPlatform !== 'unknown') selected = host.sshPlatform ?? 'linux'
        else if (!host.confirmationId || !host.fingerprint) throw new Error('无法确认 SSH 主机身份。')
        if (host.confirmationId && host.fingerprint) {
          choice.value = ''
          hostConfirmation.value = {
            address: `${address}:${port}`,
            fingerprint: host.fingerprint,
            detected: host.sshPlatform,
          }
          if (
            !(await new Promise<boolean>((resolve) => (resolveHostConfirmation = resolve))) ||
            !active ||
            signal.aborted
          )
            return
          if (host.sshPlatform === 'unknown') {
            const chosen = choice.value as Platform | ''
            if (!chosen || !platforms.value.includes(chosen)) return
            selected = chosen
          }
          confirmationId = host.confirmationId
        }
      }
      const credential =
        method.value === 'password'
          ? {
              method: 'password',
              password: password.value,
              remember: canRememberPassword.value && rememberPassword.value,
              operationId: opaqueId(),
            }
          : {
              method: 'private_key',
              privateKey: privateKey.value,
              passphrase: passphrase.value || null,
              operationId: opaqueId(),
            }
      clearSecrets()
      const result = await request<Schema<'ConnectionStatus'>>(
        '/api/v2/enroll-' + (selected === 'linux' ? '' : selected + '-') + 'ssh',
        {
          label,
          address,
          port,
          [selected + 'User']: linuxUser,
          confirmationId,
          credential,
        },
        'POST',
        signal,
      )
      if (!active || signal.aborted) return
      if (result.state === 'online' && result.targetId) {
        createFirst.value = result.catalogEmpty === true
        ready.value = result.targetId
      } else notice.value = '已添加连接，请在连接管理中查看状态。'
    } else {
      const result = await request<Schema<'EnrollmentResult'>>('/api/v2/environment-requests', form.value)
      if (active && result.approvalId) await claim(result.approvalId)
      if (active && !result.approvalId) notice.value = '登记申请已提交，等待部署者核准。'
    }
    if (active) open.value = false
  })
}
function changePlatform() {
  formError.value = ''
  rememberPassword.value = false
  clearSecrets()
}
onMounted(refresh)
</script>
<template>
  <div class="enrollment-header">
    <h3>{{ selfService || multiPlatform ? 'SSH 连接' : '连接登记' }}</h3>
    <div class="enrollment-actions">
      <slot name="actions" :refresh-enrollment="refresh" :busy="busy" />
      <button
        type="button"
        class="primary enrollment-toggle"
        ref="addButton"
        aria-haspopup="dialog"
        aria-label="添加 Codex 设备"
        title="新增 SSH 连接"
        :disabled="!policyReady || busy"
        @click="openForm"
      >
        <span aria-hidden="true">＋</span>
      </button>
    </div>
  </div>
  <p v-if="policyReady && !selfService && !multiPlatform" class="muted small">
    申请授权后，再使用 SSH 验证连接。
  </p>
  <div v-if="ready" class="enrollment-notice">
    <p role="status">设备已就绪。</p>
    <button
      v-for="create in [createFirst, !createFirst]"
      :key="String(create)"
      :class="create === createFirst ? 'primary' : 'outline'"
      @click="emit('view', ready, create)"
    >
      {{ create ? '新建会话' : '继续已有会话' }}
    </button>
  </div>
  <p v-if="notice" class="enrollment-notice" role="status">{{ notice }}</p>
  <p v-if="formError && !open" class="error enrollment-error" role="alert">{{ formError }}</p>
  <Teleport v-if="open" to="body">
    <WorkspaceModal
      label="新增 SSH 连接"
      :return-to="addButton"
      :inert="locked || !!hostConfirmation"
      @close="closeForm"
    >
      <header class="dialog-header">
        <h2>新增 SSH 连接</h2>
        <button
          type="button"
          class="icon-btn dialog-close"
          aria-label="关闭新增连接"
          :disabled="busy && !directForm"
          @click="closeForm"
        >
          ×
        </button>
      </header>
      <form id="ssh-enrollment" class="dialog-body enrollment-form" @submit.prevent="submit">
        <fieldset :disabled="busy" class="enrollment-fields">
          <h4>1. 服务器连接信息</h4>
          <p v-if="selfService" class="muted small enrollment-wide">
            {{
              multiPlatform
                ? '自动识别 ' + platforms.map((os) => platformNames[os]).join(' / ')
                : '当前部署仅开放 Linux SSH 接入'
            }}
          </p>
          <label
            >主机 IP<input
              v-model.trim="form.address"
              required
              maxlength="45"
              autocapitalize="none"
              spellcheck="false"
          /></label>

          <label
            >SSH 用户名<input
              v-model.trim="form.linuxUser"
              required
              maxlength="64"
              autocapitalize="none"
              spellcheck="false"
          /></label>
          <template v-if="directForm">
            <h4>2. SSH 身份验证</h4>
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
              <label class="enrollment-wide"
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
            <label v-if="method === 'password' && canRememberPassword" class="remember-ssh enrollment-wide"
              ><input v-model="rememberPassword" type="checkbox" />记住 SSH 密码（加密保存）</label
            >
            <p class="muted small enrollment-wide">
              {{
                firstUseAvailable && platform === 'linux'
                  ? '首次连接新主机会显示 SSH 指纹。'
                  : '仅连接可信 SSH 主机。'
              }}
              未勾选时不保存密码，私钥上传仅用于本次验证。{{
                method === 'password' && !canRememberPassword ? ' 当前服务未初始化加密凭据库。' : ''
              }}
            </p>
          </template>
          <p v-else class="muted small enrollment-wide">自助 SSH 登记未配置；当前使用人工核准流程。</p>
          <details class="enrollment-wide" :open="!directForm">
            <summary>高级设置</summary>
            <div class="enrollment-fields">
              <label v-if="multiPlatform && !selfService">
                <span id="enrollment-platform-label">连接类型</span>
                <select v-model="platform" aria-labelledby="enrollment-platform-label">
                  <option v-for="os in platforms" :key="os" :value="os">{{ platformNames[os] }}</option>
                </select>
              </label>
              <label
                >SSH 端口<input v-model.number="form.port" type="number" required min="1" max="65535"
              /></label>
              <div class="enrollment-field">
                <label
                  >连接名称<input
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
              <div v-if="!directForm" class="enrollment-field enrollment-wide">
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
            </div>
          </details>
        </fieldset>
        <p v-if="busy" class="muted small" role="status">正在连接设备…</p>
        <p v-else class="muted small">
          {{ directForm ? '验证成功后自动登记并连接，可立即查看会话。' : '提交申请不会直接连接目标服务器。' }}
        </p>
        <p v-if="formError" class="error enrollment-error" role="alert">{{ formError }}</p>
      </form>
      <div class="dialog-footer enrollment-footer">
        <button type="button" class="outline" :disabled="busy" @click="closeForm">取消</button>
        <button type="submit" form="ssh-enrollment" class="primary" :disabled="busy">
          {{ busy ? '正在验证…' : directForm ? '验证并连接' : '提交登记' }}
        </button>
      </div>
    </WorkspaceModal>
    <WorkspaceModal v-if="hostConfirmation" label="确认 SSH 主机" @close="confirmHost(false)">
      <header class="dialog-header"><h2>确认 SSH 主机</h2></header>
      <div class="dialog-body">
        <p>是否信任该主机？请核对 {{ hostConfirmation.address }} 的 Ed25519 指纹，无法确认时请取消。</p>
        <p class="fingerprint">{{ hostConfirmation.fingerprint }}</p>
        <label v-if="hostConfirmation.detected === 'unknown'"
          >目标系统
          <select v-model="choice">
            <option value="" disabled>未识别，请选择</option>
            <option v-for="os in platforms" :key="os" :value="os">{{ platformNames[os] }}</option>
          </select>
        </label>
        <p v-else>
          目标系统 ·
          {{ platformNames[hostConfirmation.detected] }}
        </p>
      </div>
      <div class="dialog-footer">
        <button type="button" class="outline" @click="confirmHost(false)">取消</button>
        <button
          type="button"
          class="primary"
          :disabled="hostConfirmation.detected === 'unknown' && !choice"
          @click="confirmHost(true)"
        >
          信任并连接
        </button>
      </div>
    </WorkspaceModal>
  </Teleport>
  <h3 v-if="pending.length || approvals.length" class="pending-heading">尚未完成的登记</h3>
  <div v-for="item in pending" :key="item.id" class="enrollment-row">
    <div>
      <strong>{{ item.label }}</strong>
      <p class="muted small">
        {{ selfService ? '待连接' : '待核准' }} · {{ item.linuxUser }}@{{ item.address }} · {{ item.port }}
      </p>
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
  <div v-for="item in approvals" :key="item.id" class="enrollment-row">
    <div>
      <strong>{{ item.label }}</strong>
      <p class="muted small">{{ item.linuxUser }}@{{ item.address }} · {{ item.port }}</p>
      <small class="fingerprint">{{ item.hostFingerprint }}</small>
    </div>
    <button class="outline" :disabled="busy" @click="action(() => claim(item.id))">添加已核准连接</button>
  </div>
</template>
<style scoped>
.enrollment-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.enrollment-header h3 {
  font-size: 17px;
  white-space: nowrap;
}
.enrollment-actions {
  display: flex;
  align-items: center;
  gap: 6px;
}
.enrollment-actions button,
.enrollment-actions :slotted(button) {
  min-height: 36px;
  padding: 5px 9px;
  font-size: 13px;
  white-space: nowrap;
}
.enrollment-actions .enrollment-toggle {
  display: inline-grid;
  place-items: center;
  min-width: 36px;
  padding: 0;
  font-size: 21px;
  line-height: 1;
}
.enrollment-form > p {
  margin: 0;
}
.enrollment-notice,
.enrollment-error {
  margin: 0;
  padding: 9px 12px;
  border-radius: 8px;
  border: 1px solid var(--border);
}
.enrollment-notice {
  background: var(--surface-soft);
}
.enrollment-form {
  display: grid;
  gap: 10px;
  overscroll-behavior: contain;
  align-content: start;
  min-width: 0;
}
.pending-heading {
  font-size: 15px;
  margin: 0;
}
.enrollment-fields {
  border: 0;
  padding: 0;
  margin: 0;
  min-width: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  align-items: start;
}
.enrollment-fields h4 {
  grid-column: 1/-1;
  font-size: 13px;
  margin: 4px 0 0;
  padding: 7px 10px;
  border-radius: 6px;
  background: var(--surface-soft);
  color: var(--text);
}
.enrollment-wide {
  grid-column: 1/-1;
  margin: 0;
}
.enrollment-form label,
.enrollment-field {
  display: grid;
  gap: 5px;
  min-width: 0;
  font-size: 14px;
}
.enrollment-form input,
.enrollment-form select,
.enrollment-form textarea {
  font-size: 16px;
  min-width: 0;
  width: 100%;
}
.enrollment-form input:not([type='checkbox']),
.enrollment-form select {
  min-height: 38px;
}
.enrollment-form .remember-ssh {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
}
.enrollment-form .remember-ssh input {
  width: auto;
  flex: none;
}
.enrollment-field button {
  justify-self: start;
}
.enrollment-footer {
  align-items: stretch;
  flex: none;
  justify-content: flex-end;
  gap: 10px;
}
.enrollment-footer button {
  min-height: 44px;
  padding-block: 8px;
  font-size: 14px;
}
.fingerprint {
  overflow-wrap: anywhere;
}
.enrollment-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 11px 13px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 9px;
}
.enrollment-row > div {
  flex: 1 1 160px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.enrollment-row p {
  margin: 4px 0 0;
}
@media (max-width: 600px) {
  .enrollment-actions button,
  .enrollment-actions :slotted(button) {
    min-height: 44px;
  }
  .enrollment-actions .enrollment-toggle {
    min-width: 44px;
  }
  .enrollment-fields {
    grid-template-columns: minmax(0, 1fr);
  }
  .enrollment-form {
    padding: 12px 14px;
  }
  .enrollment-footer {
    padding: 10px 14px;
    justify-content: flex-end;
  }
  .enrollment-footer button {
    flex: 1;
    white-space: nowrap;
    padding-inline: 6px;
  }
}
</style>
