<script setup lang="ts">
import { ref, onBeforeUnmount, useTemplateRef, watch } from 'vue'
import type { ConnectionPort, ManagedTarget, ConnectionStatus, RecoveryPolicy } from '../../ports/connections'
import WorkspaceModal from '../../shared/ui/WorkspaceModal.vue'
import { errors, useDiagnostics } from './useDiagnostics'
import SshSecretFields from './SshSecretFields.vue'
import { useConnectionStatus } from './useConnectionStatus'

const props = defineProps<{ target: ManagedTarget; port: ConnectionPort; locked: boolean; open: boolean }>()
const emit = defineEmits<{
  open: []
  close: []
  changed: []
  status: [value: ConnectionStatus]
  fail: [error: unknown]
}>()
const closeButton = useTemplateRef<HTMLButtonElement>('closeButton')
const renameField = useTemplateRef<HTMLInputElement>('renameField')
let returnTo: HTMLElement | null = null

const { port } = props
const { status, editor, busy, error, readError, credentialError, publishStatus, operate } =
  useConnectionStatus(
    props,
    (value) => emit('status', value),
    (cause) => emit('fail', cause),
  )
const {
  secret,
  method,
  key,
  candidate,
  savedPassword,
  canRememberPassword,
  credentialsLoaded,
  publicInput,
  chooseMethod,
  connect,
  forgetPassword,
  generate,
  prepare,
  verifyCandidate,
  discard,
} = editor
const { diagnostics, connectionState, recovering, canDisconnect } = useDiagnostics(props, status)
const newLabel = ref<string | null>(null)
const disconnectEpoch = ref<string | null>(null)
onBeforeUnmount(() => {
  if (props.open) emit('close')
})
watch(
  () => [props.open, props.target.id],
  () => {
    newLabel.value = disconnectEpoch.value = null
  },
)
function openDetails(trigger: EventTarget | null) {
  if (props.open || busy.value || props.locked) return
  returnTo = trigger instanceof HTMLElement ? trigger : null
  emit('open')
}
function dismiss() {
  if (!busy.value && !props.locked) emit('close')
}
watch(renameField, (field) => {
  field?.focus()
  field?.select()
})
// A disabled submit button can lose focus while the identity dialog is on top.
watch(
  () => busy.value || props.locked,
  (blocked) => {
    if (!blocked && props.open && document.activeElement === document.body)
      closeButton.value?.focus({ preventScroll: true })
  },
  { flush: 'post' },
)

async function reconnect(event: MouseEvent) {
  const target = props.target.id
  const trigger = event.currentTarget
  const failure = await operate(port.reconnect, publishStatus)
  if (failure?.needsCredentials && props.target.id === target) openDetails(trigger)
}
function recoveryPolicy(event: Event) {
  const field = event.target as HTMLSelectElement
  const snapshot = status.value
  if (!snapshot?.recoveryPolicy) return
  const policy = field.value as RecoveryPolicy
  field.value = snapshot.recoveryPolicy
  const revision = snapshot.recoveryRevision
  if (revision === undefined) return
  return operate(
    (id, signal) => port.recovery(id, policy, revision, snapshot.connectionEpoch ?? null, signal),
    publishStatus,
  )
}
function askDisconnect(event: MouseEvent) {
  returnTo = event.currentTarget as HTMLElement
  return operate(port.status, (current) => {
    publishStatus(current)
    if (!current.connectionEpoch || !['online', 'connecting'].includes(current.state))
      throw new Error('连接已变化，请刷新后重新确认。')
    disconnectEpoch.value = current.connectionEpoch
  })
}
function disconnect() {
  const epoch = disconnectEpoch.value
  if (!epoch) return
  disconnectEpoch.value = null
  return operate(
    (id, signal) => port.disconnect(id, epoch, signal),
    (value) => {
      if (savedPassword.value && canRememberPassword.value) method.value = 'saved_password'
      publishStatus(value)
    },
  )
}
function rename() {
  const { configRevision } = props.target
  const label = newLabel.value
  if (!label || !configRevision) return
  return operate(
    (id, signal) => port.rename(id, label, configRevision, signal),
    () => {
      newLabel.value = null
      emit('changed')
    },
  )
}
function remove() {
  if (!window.confirm('从工作台移除“' + props.target.label + '”并删除为它保存的 SSH 凭据？')) return
  return operate(port.remove, () => {
    emit('close')
    emit('changed')
  })
}
</script>
<template>
  <div class="environment-card-actions">
    <slot name="actions" />
    <button class="outline" type="button" :disabled="busy || locked || !canDisconnect" @click="askDisconnect">
      断开
    </button>
    <button
      class="outline"
      type="button"
      :disabled="busy || locked || (canDisconnect && status?.progress !== 'waiting')"
      @click="reconnect"
    >
      连接
    </button>
    <button
      class="outline"
      type="button"
      :disabled="busy || locked"
      aria-haspopup="dialog"
      @click="openDetails($event.currentTarget)"
    >
      详情
    </button>
  </div>
  <p
    v-if="!open && (error || readError || (status?.state === 'failed' && status.errorCode))"
    class="connection-feedback error small"
    role="alert"
  >
    {{ error || readError || errors[status?.errorCode ?? ''] || '连接失败，请打开详情。' }}
  </p>
  <Teleport v-if="disconnectEpoch" to="body">
    <WorkspaceModal label="断开连接" :return-to="returnTo" @close="disconnectEpoch = null">
      <header class="dialog-header"><h2>断开连接</h2></header>
      <div class="dialog-body">
        <strong>{{ target.label }}</strong>
        <p>将断开所有页面对该连接的访问，Codex 任务继续运行。</p>
      </div>
      <footer class="dialog-footer">
        <button class="outline" @click="disconnectEpoch = null">取消</button>
        <button class="primary" :disabled="busy || locked" @click="disconnect">断开连接</button>
      </footer>
    </WorkspaceModal>
  </Teleport>
  <Teleport v-if="open" to="body">
    <WorkspaceModal label="连接详情" :return-to="returnTo" :inert="locked" @close="dismiss">
      <header class="dialog-header connection-dialog-header">
        <h2>连接详情</h2>
        <button
          ref="closeButton"
          class="icon-btn dialog-close"
          type="button"
          aria-label="关闭连接详情"
          :disabled="busy"
          @click="dismiss"
        >
          ×
        </button>
      </header>
      <div class="dialog-body environment-controls">
        <p class="muted small">此 SSH 连接由当前账号的各页面共享。</p>
        <div class="connection-detail-head">
          <strong>{{ target.label }}</strong>
          <span v-if="status" class="connection-detail-state" :data-state="status.state">
            <strong>{{
              status.progress
                ? {
                    waiting: '等待设备上线',
                    checking: 'SSH 已连接，正在检查 Codex',
                    starting: '正在启动 Codex',
                  }[status.progress]
                : recovering
                  ? '正在自动恢复'
                  : { online: '已连接', offline: '未连接', connecting: '正在连接', failed: '连接失败' }[
                      status.state
                    ]
            }}</strong>
          </span>
        </div>
        <p v-if="!status && !readError && !error" class="muted small" role="status">正在读取连接信息…</p>
        <p v-if="readError" class="muted" role="status">{{ readError }}</p>
        <p v-if="credentialError" class="muted" role="status">SSH 凭据状态暂不可用。{{ credentialError }}</p>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <template v-if="status">
          <details class="connection-diagnostics">
            <summary>连接诊断</summary>
            <dl class="connection-details">
              <div v-for="[name, value] in diagnostics" :key="name">
                <dt>{{ name }}</dt>
                <dd>{{ value }}</dd>
              </div>
            </dl>
            <p class="muted small">
              实时消息与历史读取仅显示当前打开的对话。重连期间请保留草稿，无需重复发送。
            </p>
          </details>
          <dl v-if="status.binding" class="connection-details">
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
                {{
                  status.lastVerifiedAt ? new Date(status.lastVerifiedAt * 1000).toLocaleString() : '尚未验证'
                }}
              </dd>
            </div>
            <div class="connection-fingerprint">
              <dt>主机指纹</dt>
              <dd>{{ status.binding.hostFingerprint }}</dd>
            </div>
          </dl>
          <slot
            name="tools"
            v-if="
              status.binding &&
              status.state === 'online' &&
              status.connectionEpoch &&
              connectionState === 'online'
            "
            :scope="{ target: target.id, epoch: status.connectionEpoch }"
            :label="status.binding.linuxUser + '@' + status.binding.address"
            :disabled="busy || locked"
          />
          <label v-if="status.recoveryPolicy"
            >设备上线后自动恢复
            <select
              class="recovery-policy"
              :value="status.recoveryPolicy"
              :disabled="busy || locked"
              @change="recoveryPolicy"
            >
              <option value="legacy">默认短时恢复</option>
              <option value="enabled" :disabled="status.state !== 'online'">开启</option>
              <option value="disabled">关闭</option>
            </select>
          </label>
          <p v-if="status.recoveryPolicy" class="muted small">
            开启后，有效登录期间将使用已验证的保存凭据持续重连，标准后台确认缺失时可启动一次
            Codex。关闭将停止自动连接。
          </p>
          <p v-if="status.manuallyDisconnected" role="status">已手动断开，请手动连接。</p>
          <p v-else-if="recovering" role="status">正在使用此前验证并保存的凭据恢复连接。</p>
          <p v-else-if="status.errorCode" role="status">
            {{ errors[status.errorCode] ?? '连接已结束，请重新验证。' }}
          </p>
          <form
            v-if="status.state === 'offline' || status.state === 'failed'"
            class="connection-auth-form"
            @submit.prevent="connect"
          >
            <h3>SSH 身份验证</h3>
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
            <SshSecretFields
              v-if="method === 'password' || method === 'private_key'"
              :secret="secret"
              :method="method"
              :can-remember="canRememberPassword"
            />
            <p v-else-if="method === 'saved_password'" class="muted small">
              使用服务端已加密保存的密码，无需重新输入。
            </p>
            <template v-else>
              <button v-if="!key" type="button" class="outline" :disabled="busy" @click="generate()">
                生成专用公钥
              </button>
              <button
                v-if="!key && publicInput === null"
                type="button"
                class="outline"
                @click="publicInput = ''"
              >
                登记已有公钥
              </button>
              <template v-if="!key && publicInput !== null">
                <label>Ed25519 公钥<textarea v-model.trim="publicInput" rows="2" maxlength="2048" /></label>
                <button
                  type="button"
                  class="outline"
                  :disabled="busy || !publicInput"
                  @click="generate(true)"
                >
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
            <p v-if="method === 'password' && credentialsLoaded && !canRememberPassword" class="muted small">
              服务未初始化加密凭据库，密码不会保存。
            </p>
            <button
              class="primary"
              :disabled="
                busy ||
                (method === 'password'
                  ? !secret.password.value
                  : method === 'private_key'
                    ? !secret.privateKey.value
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
            <h3>连接设置</h3>
            <div v-if="savedPassword" class="saved-password-info">
              <span class="muted small"
                >已加密保存 SSH 密码{{ canRememberPassword ? '' : '（凭据库当前不可用）' }}</span
              >
              <button class="outline" :disabled="busy" @click="forgetPassword">忘记密码</button>
            </div>
            <form v-if="newLabel !== null" class="connection-rename-form" @submit.prevent="rename">
              <label
                >连接显示名<input ref="renameField" v-model.trim="newLabel" maxlength="120" required
              /></label>
              <button class="outline" :disabled="busy || !newLabel || !target.configRevision">
                保存名称
              </button>
            </form>
            <div class="connection-settings-actions">
              <button
                v-if="newLabel === null"
                class="outline"
                :disabled="busy"
                @click="newLabel = target.label"
              >
                改名
              </button>
              <button class="outline connection-remove" :disabled="busy" @click="remove">移除连接</button>
            </div>
          </div>
        </template>
      </div>
    </WorkspaceModal>
  </Teleport>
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
.connection-dialog-header {
  flex: none;
  align-items: center;
  padding-block: 12px;
}
.environment-controls {
  min-width: 0;
  overflow-wrap: anywhere;
  overscroll-behavior: contain;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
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
.environment-controls h3 {
  margin: 0;
  font-size: 14px;
}
.connection-detail-state {
  flex: none;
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
.environment-controls label,
.connection-auth-form :deep(label) {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.connection-auth-form,
.connection-rename-form {
  gap: 10px;
}
.connection-auth-form > button,
.connection-rename-form > button {
  justify-self: end;
  min-height: 36px;
}
.environment-controls :is(input, select, textarea),
.connection-auth-form :deep(:is(input, textarea)) {
  min-width: 0;
  font-size: 1rem;
  width: 100%;
}
.connection-auth-form :deep(.remember-ssh) {
  display: flex;
  align-items: center;
  gap: 7px;
}
.connection-auth-form :deep(.remember-ssh input) {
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
  .environment-controls button,
  .connection-dialog-header .dialog-close {
    min-height: var(--touch);
    min-width: var(--touch);
  }
}
</style>
