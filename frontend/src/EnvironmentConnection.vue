<script setup lang="ts">
import { computed, ref, onBeforeUnmount, watch } from 'vue'
import { ApiError, IdentityConfirmationCancelled, request, opaqueId } from './api'
import type { components } from './generated-central-api'
import { readSshKeyFile } from './sshKeyFile'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const props = defineProps<{ target: Schema<'TargetView'>; locked: boolean }>()
const emit = defineEmits<{
  changed: []
  status: [value: Schema<'ConnectionStatus'>]
  fail: [error: unknown]
}>()
const open = ref(false),
  busy = ref(false),
  error = ref(''),
  readError = ref(''),
  credentialError = ref(''),
  password = ref('')
const credentialsLoaded = ref(false)
let methodChosen = false
const method = ref<'password' | 'dedicated' | 'private_key' | 'saved_password'>('password')
const savedPassword = ref<Schema<'SavedPasswordView'> | null>(null)
const canRememberPassword = ref(false)
const rememberPassword = ref(false)
const privateKey = ref(''),
  passphrase = ref('')
function clearSecrets() {
  password.value = privateKey.value = passphrase.value = ''
}
function chooseMethod() {
  methodChosen = true
  clearSecrets()
}
async function readKey(event: Event) {
  const input = event.target as HTMLInputElement
  const v = version
  const current = () => v === version && open.value && method.value === 'private_key' && input.isConnected
  try {
    const content = await readSshKeyFile(input)
    if (content !== undefined && current()) privateKey.value = content
  } catch (e) {
    if (current()) error.value = (e as Error).message
  }
}
const status = ref<Schema<'ConnectionStatus'> | null>(null),
  key = ref<Schema<'CredentialView'> | null>(null)
const connectionState = computed(() => props.target.connectionState ?? status.value?.state ?? 'offline')
const recovering = computed(() => status.value?.state === 'connecting' && !!status.value.errorCode)
const canDisconnect = computed(
  () => connectionState.value === 'online' || connectionState.value === 'connecting',
)
const candidate = ref<Schema<'CandidateView'> | null>(null)
const newLabel = ref<string | null>(null),
  publicInput = ref<string | null>(null)
const root = () => '/api/v2/targets/' + encodeURIComponent(props.target.id)
const errors: Record<string, string> = {
  ssh_host_identity: 'SSH 主机指纹不匹配，请联系部署者复核。',
  ssh_authentication: 'SSH 认证失败，请核对目标账号的密码或已授权公钥。',
  ssh_connection: '无法连接 SSH 服务，请检查设备是否在线。',
  ssh_socket_unavailable: 'SSH 已连接，无法打开 Codex Socket。请检查后台和路径权限。',
  ssh_daemon_start_failed:
    '已尝试启动 Codex 共享后台，但默认 Socket 仍不可用，请检查目标账号的 CLI 和后台状态。',
  ssh_windows_proxy_unavailable: 'Windows Codex 代理不可用，请检查 Codex CLI 及同账号的默认后台。',
  ssh_windows_codex_unavailable:
    '该 SSH 账号无法运行 cmd.exe /d /c codex --version，请检查 Codex CLI 安装和 SSH 的 PATH。',
  ssh_windows_daemon_unverified:
    'Codex CLI 可以运行，但默认后台状态查询失败。请核对 CLI 版本、Windows 账号和 CODEX_HOME。',
  ssh_windows_daemon_start_failed:
    '已尝试启动 Windows Codex 共享后台，但后台未就绪。请用同一账号在非管理员 PowerShell 中检查 Codex 后台。',
  ssh_windows_proxy_handshake: 'Windows 默认 Codex 后台可以访问，但通过 SSH 的代理握手失败。',
  codex_handshake: 'Codex Socket 握手失败。',
  codex_verification: '无法读取目标 Codex 会话目录。',
  codex_initialize_timeout: 'Codex 初始化超时。',
  codex_initialize_failed: 'SSH 已连接，但 Codex 初始化失败。',
  codex_catalog_timeout: 'Codex 已初始化，但读取目录超时。',
  codex_catalog_rejected: '目标 Codex 未接受会话目录查询。',
  codex_account_changed: '目标 Codex 账号已变化，请核对账号后重新连接。',
  codex_connection_lost: 'Codex 连接已断开，请核对设备及凭据后重新连接。',
  codex_recovery_exhausted: '自动重连后连接仍不稳定，请检查 Codex 后台再重新连接。',
  authorization_changed: '连接授权已变化，请刷新。',
}
let version = 0
let timer: ReturnType<typeof setTimeout> | undefined
let statusRead: AbortController | undefined
let credentialRead: AbortController | undefined
let credentialReadAt = -Infinity
function failure(e: unknown, notice = error) {
  if (e instanceof IdentityConfirmationCancelled) return
  if (e instanceof ApiError && (e.status === 401 || e.status === 404)) emit('fail', e)
  notice.value = e instanceof Error ? e.message : '读取连接失败。'
}
function cancelReads() {
  version++
  clearTimeout(timer)
  statusRead?.abort()
  credentialRead?.abort()
  statusRead = credentialRead = undefined
}
function close(keepStatus = false) {
  cancelReads()
  open.value = false
  clearSecrets()
  error.value = ''
  readError.value = ''
  credentialError.value = ''
  credentialsLoaded.value = false
  credentialReadAt = -Infinity
  if (!keepStatus) status.value = null
  key.value = null
  newLabel.value = null
  publicInput.value = null
  candidate.value = null
  method.value = 'password'
  methodChosen = false
  savedPassword.value = null
  rememberPassword.value = false
  canRememberPassword.value = false
  busy.value = false
  if (keepStatus) schedule(version)
}
onBeforeUnmount(() => close())
watch(
  () => props.target.id,
  () => close(),
  { flush: 'sync' },
)

function publishStatus(value: Schema<'ConnectionStatus'>) {
  if (value.targetId !== props.target.id) throw new Error('连接已变化，请刷新。')
  const previous = status.value
  status.value = value
  readError.value = ''
  if (
    value.state !== (previous?.state ?? props.target.connectionState) ||
    value.lastVerifiedAt !== (previous?.lastVerifiedAt ?? props.target.lastVerifiedAt)
  )
    emit('status', value)
  return (
    !!previous &&
    value.state !== 'connecting' &&
    (value.state !== previous.state || value.operationId !== previous.operationId)
  )
}
function schedule(v: number) {
  clearTimeout(timer)
  if (v !== version || (!open.value && status.value?.state !== 'connecting')) return
  timer = setTimeout(() => void refreshStatus(v), status.value?.state === 'connecting' ? 750 : 10000)
}
async function refreshStatus(v: number) {
  if (v !== version || (!open.value && status.value?.state !== 'connecting')) return
  const controller = (statusRead = new AbortController())
  try {
    const value = await request<Schema<'ConnectionStatus'>>(
      root() + '/status',
      undefined,
      'GET',
      AbortSignal.any([controller.signal, AbortSignal.timeout(12000)]),
    )
    if (v !== version) return
    const changed = publishStatus(value)
    if (changed || Date.now() - credentialReadAt >= 30000) void refreshKeys(v, changed)
  } catch (e) {
    if (v === version) failure(e, readError)
  } finally {
    if (v === version) {
      statusRead = undefined
      schedule(v)
    }
  }
}
async function refreshKeys(v: number, force = false) {
  if (v !== version || !open.value || (credentialRead && !force)) return
  credentialRead?.abort()
  const controller = (credentialRead = new AbortController())
  credentialReadAt = Date.now()
  try {
    const state = await request<Schema<'CredentialState'>>(
      root() + '/credentials',
      undefined,
      'GET',
      AbortSignal.any([controller.signal, AbortSignal.timeout(12000)]),
    )
    if (v !== version || controller.signal.aborted) return
    key.value = state.active
    candidate.value = state.candidate
    savedPassword.value = state.savedPassword ?? null
    canRememberPassword.value = state.canRememberPassword ?? false
    if (!credentialsLoaded.value && !methodChosen && !password.value) {
      if (savedPassword.value && canRememberPassword.value) method.value = 'saved_password'
      else if (state.active?.hasPrivateKey) method.value = 'dedicated'
    }
    if (method.value === 'saved_password' && (!savedPassword.value || !canRememberPassword.value))
      method.value = 'password'
    credentialsLoaded.value = true
    credentialError.value = ''
  } catch (e) {
    if (v === version && !controller.signal.aborted) failure(e, credentialError)
  } finally {
    if (credentialRead === controller) credentialRead = undefined
  }
}
function openDetails() {
  if (open.value) return
  open.value = true
  cancelReads()
  const v = version
  void refreshKeys(v)
  void refreshStatus(v)
}
function show() {
  if (open.value) close(true)
  else openDetails()
}
async function operate(work: () => Promise<void>, refreshCredentials = false) {
  if (busy.value || props.locked) return
  cancelReads()
  const v = version
  error.value = ''
  busy.value = true
  try {
    await work()
  } catch (e) {
    if (v === version) failure(e)
  } finally {
    if (v === version) {
      busy.value = false
      schedule(v)
      if (refreshCredentials || !credentialsLoaded.value) void refreshKeys(v)
    }
  }
}
async function reconnect() {
  const target = props.target.id
  let needsDetails = false
  await operate(async () => {
    const v = version
    try {
      const body: Schema<'ReconnectBody'> = { operationId: opaqueId() }
      const value = await request<Schema<'ConnectionStatus'>>(root() + '/reconnect', body)
      if (v === version) publishStatus(value)
    } catch (e) {
      needsDetails = v === version && e instanceof ApiError && e.code === 'SAVED_SSH_CREDENTIALS_UNAVAILABLE'
      throw e
    }
  })
  if (needsDetails && props.target.id === target) openDetails()
}
function connect() {
  const body =
    method.value === 'password'
      ? {
          method: 'password',
          password: password.value,
          remember: canRememberPassword.value && rememberPassword.value,
          operationId: opaqueId(),
        }
      : method.value === 'private_key'
        ? {
            method: 'private_key',
            privateKey: privateKey.value,
            passphrase: passphrase.value || null,
            operationId: opaqueId(),
          }
        : method.value === 'saved_password'
          ? { method: 'saved_password', revision: savedPassword.value?.revision, operationId: opaqueId() }
          : { method: 'dedicated', revision: key.value?.revision, operationId: opaqueId() }
  clearSecrets()
  return operate(async () => {
    const v = version
    const value = await request<Schema<'ConnectionStatus'>>(root() + '/connect', body)
    if (v === version) {
      publishStatus(value)
      if (value.state !== 'connecting') void refreshKeys(v)
    }
  })
}
function disconnect() {
  return operate(async () => {
    const v = version
    const value = await request<Schema<'ConnectionStatus'>>(root() + '/disconnect', {})
    if (v === version) {
      if (savedPassword.value && canRememberPassword.value) method.value = 'saved_password'
      publishStatus(value)
    }
  })
}
function forgetPassword() {
  const revision = savedPassword.value?.revision
  if (!revision || !window.confirm('删除此连接保存的加密 SSH 密码？当前连接不受影响。')) return
  return operate(async () => {
    const v = version
    await request(root() + '/saved-password?revision=' + encodeURIComponent(revision), undefined, 'DELETE')
    if (v === version) {
      savedPassword.value = null
      if (method.value === 'saved_password') method.value = 'password'
    }
  }, true)
}
function generate(register = false) {
  return operate(async () => {
    const v = version
    const value = await request<Schema<'CredentialView'>>(
      root() + '/credentials',
      register ? { method: 'public_only', publicKey: publicInput.value } : {},
    )
    if (v === version) {
      key.value = value
      publicInput.value = null
    }
  }, true)
}
function prepare() {
  return operate(async () => {
    const v = version
    const value = await request<Schema<'CandidateView'>>(root() + '/credentials/rotate', {
      expectedRevision: key.value?.revision,
    })
    if (v === version) candidate.value = value
  }, true)
}
function verifyCandidate() {
  return operate(async () => {
    const v = version
    const value = await request<Schema<'ConnectionStatus'>>(root() + '/connect', {
      method: 'candidate',
      candidateId: candidate.value?.id,
      revision: candidate.value?.revision,
      operationId: opaqueId(),
    })
    if (v === version) {
      publishStatus(value)
      if (value.state !== 'connecting') void refreshKeys(v)
    }
  })
}
function discard() {
  return operate(async () => {
    const v = version
    await request(root() + '/credentials/candidates/' + candidate.value?.id, undefined, 'DELETE')
    if (v === version) candidate.value = null
  }, true)
}
function rename() {
  const expectedRevision = props.target.configRevision
  return operate(async () => {
    const v = version
    await request(root(), { label: newLabel.value, expectedRevision }, 'PATCH')
    if (v === version) {
      newLabel.value = null
      emit('changed')
    }
  })
}
function remove() {
  if (!window.confirm('从工作台移除“' + props.target.label + '”及其中心凭证？')) return
  return operate(async () => {
    const v = version
    await request(root(), undefined, 'DELETE')
    if (v === version) {
      close()
      emit('changed')
    }
  })
}
</script>
<template>
  <div class="environment-card-actions">
    <slot name="actions" />
    <button class="outline" type="button" :disabled="busy || locked || !canDisconnect" @click="disconnect">
      断开
    </button>
    <button class="outline" type="button" :disabled="busy || locked || canDisconnect" @click="reconnect">
      连接
    </button>
    <button class="outline" type="button" :disabled="busy" :aria-expanded="open" @click="show">
      详情
      <svg
        class="connection-chevron"
        :class="{ expanded: open }"
        viewBox="0 0 20 20"
        fill="none"
        stroke="currentColor"
        stroke-width="1.7"
        aria-hidden="true"
      >
        <path d="m5 8 5 5 5-5" stroke-linecap="round" stroke-linejoin="round" />
      </svg>
    </button>
  </div>
  <p
    v-if="!open && (error || readError || (status?.state === 'failed' && status.errorCode))"
    class="connection-feedback error small"
    role="alert"
  >
    {{ error || readError || errors[status?.errorCode ?? ''] || '连接失败，请打开详情。' }}
  </p>
  <section v-if="open" class="environment-controls" :aria-label="target.label + ' SSH 连接'">
    <p v-if="!status && !readError && !error" class="muted small" role="status">正在读取连接信息…</p>
    <p v-if="readError" class="muted" role="status">{{ readError }}</p>
    <p v-if="credentialError" class="muted" role="status">SSH 凭据状态暂不可用。{{ credentialError }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <template v-if="status">
      <div class="connection-detail-head">
        <h4>连接详情</h4>
        <span class="connection-detail-state" :data-state="status.state">
          <strong>{{
            recovering
              ? '正在自动恢复'
              : { online: '已连接', offline: '未连接', connecting: '正在连接', failed: '连接失败' }[
                  status.state
                ]
          }}</strong></span
        >
      </div>
      <dl class="connection-details">
        <div>
          <dt>SSH 地址</dt>
          <dd>
            {{ status.binding.linuxUser }}@{{ status.binding.address }} · {{ status.binding.port
            }}<template v-if="status.binding.sshPlatform === 'windows'"> · Windows 原生</template>
          </dd>
        </div>
        <div>
          <dt>上次验证</dt>
          <dd>
            {{ status.lastVerifiedAt ? new Date(status.lastVerifiedAt * 1000).toLocaleString() : '尚未验证' }}
          </dd>
        </div>
        <div class="connection-fingerprint">
          <dt>主机指纹</dt>
          <dd>{{ status.binding.hostFingerprint }}</dd>
        </div>
      </dl>
      <p v-if="recovering" role="status">正在使用此前验证并保存的凭据恢复连接。</p>
      <p v-else-if="status.errorCode" role="status">
        {{ errors[status.errorCode] ?? '连接已结束，请重新验证。' }}
      </p>
      <form
        v-if="status.state === 'offline' || status.state === 'failed'"
        class="connection-auth-form"
        @submit.prevent="connect"
      >
        <h4>SSH 身份验证</h4>
        <p class="muted small">使用目标设备的 SSH 凭据。Web 账号确认需要单独验证。</p>
        <label
          >SSH 认证方式<select v-model="method" @change="chooseMethod">
            <option v-if="savedPassword && canRememberPassword" value="saved_password">
              已保存的 SSH 密码
            </option>
            <option value="password">输入 SSH 密码</option>
            <option value="private_key">临时私钥</option>
            <option value="dedicated">专用密钥</option>
          </select></label
        >
        <label v-if="method === 'password'"
          >SSH 密码<input type="password" v-model="password" required maxlength="1024" autocomplete="off"
        /></label>
        <p v-else-if="method === 'saved_password'" class="muted small">
          使用服务端已加密保存的密码，无需重新输入。
        </p>
        <template v-else-if="method === 'private_key'">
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
        <template v-else>
          <button v-if="!key" type="button" class="outline" :disabled="busy" @click="generate()">
            生成专用公钥
          </button>
          <button v-if="!key && publicInput === null" type="button" class="outline" @click="publicInput = ''">
            登记已有公钥
          </button>
          <template v-if="!key && publicInput !== null">
            <label>Ed25519 公钥<textarea v-model.trim="publicInput" rows="2" maxlength="2048" /></label>
            <button type="button" class="outline" :disabled="busy || !publicInput" @click="generate(true)">
              保存公钥信息
            </button>
          </template>
          <p v-if="key && !key.hasPrivateKey" class="muted small">
            此公钥仅登记身份。可使用临时密码连接，或更换为专用密钥。
          </p>
          <label v-if="key"
            >{{ key.hasPrivateKey ? '在目标 Linux 用户中授权此公钥' : '已登记的公钥'
            }}<textarea :value="key.publicKey" rows="2" readonly />
          </label>
        </template>
        <label v-if="method === 'password' && canRememberPassword" class="remember-ssh"
          ><input type="checkbox" v-model="rememberPassword" />记住 SSH 密码（加密保存）</label
        >
        <p v-if="method === 'password' && credentialsLoaded && !canRememberPassword" class="muted small">
          服务未初始化加密凭据库，密码不会保存。
        </p>
        <button
          class="primary"
          :disabled="
            busy ||
            (method === 'password'
              ? !password
              : method === 'private_key'
                ? !privateKey
                : method === 'saved_password'
                  ? !savedPassword || !canRememberPassword
                  : !key?.hasPrivateKey)
          "
        >
          验证并连接
        </button>
      </form>
      <template
        v-if="method === 'dedicated' && key && (status.state === 'offline' || status.state === 'failed')"
      >
        <template v-if="candidate">
          <label>授权新公钥后验证并替换<textarea readonly rows="2" :value="candidate.publicKey" /></label>
          <button class="outline" :disabled="busy" @click="verifyCandidate">验证新密钥</button>
          <button class="outline" :disabled="busy" @click="discard">取消更换</button>
        </template>
        <button v-else class="outline" :disabled="busy" @click="prepare">更换专用密钥</button>
      </template>
      <div class="connection-settings">
        <h4>连接设置</h4>
        <div v-if="savedPassword" class="saved-password-info">
          <span class="muted small"
            >已加密保存 SSH 密码{{ canRememberPassword ? '' : '（凭据库当前不可用）' }}</span
          >
          <button class="outline" :disabled="busy" @click="forgetPassword">忘记密码</button>
        </div>
        <form v-if="newLabel !== null" class="connection-rename-form" @submit.prevent="rename">
          <label>连接显示名<input v-model.trim="newLabel" maxlength="120" required /></label>
          <button class="outline" :disabled="busy || !newLabel">保存名称</button>
        </form>
        <div class="connection-settings-actions">
          <button v-if="newLabel === null" class="outline" :disabled="busy" @click="newLabel = target.label">
            改名
          </button>
          <button class="outline connection-remove" :disabled="busy" @click="remove">移除连接</button>
        </div>
      </div>
    </template>
  </section>
</template>
<style scoped>
.environment-card-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
}
.connection-feedback {
  grid-column: 1/-1;
  margin: 0;
}
.environment-card-actions button,
.environment-card-actions :slotted(button) {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-height: 36px;
  padding: 7px 12px;
  font-size: 13px;
}
.connection-chevron {
  width: 14px;
  height: 14px;
}
.connection-chevron.expanded {
  transform: rotate(180deg);
}
.environment-controls {
  grid-column: 1/-1;
  min-width: 0;
  overflow-wrap: anywhere;
  border-top: 1px solid var(--border);
  padding-top: 12px;
  display: grid;
  gap: 10px;
}
.environment-controls p {
  margin: 0;
}
.connection-detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.environment-controls h4 {
  margin: 0;
  font-size: 13px;
}
.connection-detail-state {
  border-radius: 6px;
  padding: 4px 8px;
  font-size: 12px;
  color: var(--muted);
  background: var(--surface-soft);
}
.connection-detail-state[data-state='online'] {
  color: var(--success);
  background: var(--success-bg);
}
.connection-detail-state[data-state='failed'] {
  color: var(--danger);
  background: var(--danger-bg);
}
.connection-detail-state[data-state='connecting'] {
  color: var(--warning);
  background: var(--warning-bg);
}
.connection-details {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 14px;
  margin: 0;
  padding: 12px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-soft);
}
.connection-details dt {
  color: var(--muted);
  font-size: 12px;
}
.connection-details dd {
  margin: 3px 0 0;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.connection-fingerprint {
  grid-column: 1/-1;
}
.connection-fingerprint dd {
  font-family: ui-monospace, monospace;
  font-size: 12px;
}
.connection-settings-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.connection-settings {
  border-top: 1px solid var(--border);
  padding-top: 11px;
  display: grid;
  gap: 10px;
}
.connection-remove {
  color: var(--danger);
  border-color: var(--danger-border);
}
.connection-auth-form,
.connection-rename-form,
.environment-controls label {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.connection-auth-form,
.connection-rename-form {
  gap: 10px;
  width: min(100%, 580px);
}
.connection-auth-form > button,
.connection-rename-form > button {
  justify-self: end;
  min-height: 36px;
}
.environment-controls input,
.environment-controls select,
.environment-controls textarea {
  min-width: 0;
  font-size: 1rem;
  width: 100%;
}
.environment-controls .remember-ssh {
  display: flex;
  align-items: center;
  gap: 7px;
}
.environment-controls .remember-ssh input {
  width: auto;
  flex: none;
}
.saved-password-info {
  display: flex;
  align-items: center;
  gap: 7px;
  flex-wrap: wrap;
  justify-content: space-between;
  background: var(--surface-soft);
  border-radius: 7px;
  padding: 8px 10px;
}
@media (max-width: 620px) {
  .connection-details {
    grid-template-columns: minmax(0, 1fr);
    padding: 10px;
  }
  .environment-card-actions {
    justify-content: flex-end;
  }
}
</style>
