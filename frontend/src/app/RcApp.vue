<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { DeploymentMode, SessionLink } from '../domain/scope'
import { identityKey } from '../domain/scope'
import { LocalAdapter } from '../adapters/local'
import { CentralAdapter } from '../adapters/central'
import type { AuthState, WorkspaceAdapter } from '../adapters/ports'
import AccountTicketForm from './AccountTicketForm.vue'
import RememberLogin from '../RememberLogin.vue'
import LogoutPending from '../LogoutPending.vue'
import { useLogout } from '../useLogout'
import PasswordChangeForm from '../PasswordChangeForm.vue'
import AccountMenu from '../AccountMenu.vue'
import AccountProfile from '../AccountProfile.vue'
import DevicesPanel from '../DevicesPanel.vue'
import SessionWorkspace from '../workspace/SessionWorkspace.vue'
import { usePromptLibrary } from '../promptLibrary'
import { useDialogFocus } from '../dialogFocus'
import type { CentralPanel } from './CentralTools.vue'
import {
  AUTH_EXPIRED,
  ApiError,
  IdentityConfirmationCancelled,
  opaqueId,
  request,
  resetReadConnection,
} from '../api'
import type { components } from '../generated-central-api'

const props = defineProps<{ mode: DeploymentMode; combined?: boolean; sharedLogin?: boolean }>()
const adapter: WorkspaceAdapter = props.mode === 'local' ? new LocalAdapter() : new CentralAdapter()
const auth = ref<AuthState | null>(null)
const switchMode = computed<DeploymentMode | undefined>(() => {
  if (!props.combined) return
  if (props.mode === 'local') return 'central'
  if (!props.sharedLogin || auth.value?.canUseLocal) return 'local'
})
const busy = ref(false)
const error = ref('')
const username = ref('')
const password = ref('')
const remember = ref(true)
const ticketForm = ref(false)
const ticketAccepted = ref(false)
const pairing = ref(false)
const accountPanel = ref<'profile' | 'password' | 'devices' | null>(null)
const centralPanel = ref<CentralPanel | null>(null)
const connectingLocal = ref(false)
const localConnectionError = ref('')
const CentralTools = defineAsyncComponent(() => import('./CentralTools.vue'))
const workspace = ref<InstanceType<typeof SessionWorkspace> | null>(null)
const notification = ref<SessionLink | null>(null)
const { dialog: passwordDialog, trap: trapPassword } = useDialogFocus()
watch(passwordDialog, (dialog) => dialog?.querySelector('input')?.focus({ preventScroll: true }))
const lifetime = new AbortController()
const account = computed(() => auth.value?.account)
const accountAuth = computed(() => {
  switch (auth.value?.method) {
    case 'ssh':
      return 'SSH 私有通道'
    case 'token':
      return '访问口令 / 设备认证'
    default:
      return '用户名 / 密码'
  }
})
const canDevices = computed(() => !!account.value?.canDevices)
const canChangePassword = computed(() => auth.value?.method === 'password' && !!account.value?.canDevices)
const promptScope = computed(() =>
  auth.value?.identity && auth.value.promptLibraryAccess && !auth.value.mustChangePassword
    ? identityKey(auth.value.identity)
    : null,
)
const promptLibrary = usePromptLibrary(adapter.promptEndpoint, promptScope)
const workspaceKey = computed(() => (auth.value?.identity ? identityKey(auth.value.identity) : ''))
async function connectLocal() {
  if (connectingLocal.value) return
  const key = workspaceKey.value
  connectingLocal.value = true
  localConnectionError.value = ''
  try {
    const target = await request<components['schemas']['TargetView']>('/api/v2/local-target/connect', {
      operationId: opaqueId(),
    })
    if (workspaceKey.value !== key) return
    if (target.connectionState === 'online') viewEnvironment(target.id)
    else centralPanel.value = 'targets'
    void workspace.value?.refresh()
  } catch (cause) {
    if (workspaceKey.value !== key || cause instanceof IdentityConfirmationCancelled) return
    if (cause instanceof ApiError && cause.status === 401) expired()
    else localConnectionError.value = cause instanceof Error ? cause.message : '本机连接失败。'
  } finally {
    connectingLocal.value = false
  }
}
watch(workspaceKey, () => {
  localConnectionError.value = ''
})
async function readIdentity() {
  const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
  const state = await adapter.identity(signal)
  if (!signal.aborted && !logoutPending.value) auth.value = state
}
async function runAuth(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await action()
  } catch (e) {
    if (!lifetime.signal.aborted) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
const loadIdentity = () => runAuth(readIdentity)
async function login() {
  if (busy.value) return
  const value = password.value
  password.value = ''
  await runAuth(async () => {
    if (pairing.value && adapter.pair) await adapter.pair(value, remember.value)
    else
      await adapter.login({
        username: username.value.trim(),
        password: value,
        remember: auth.value?.rememberDays !== 0 && remember.value,
      })
    if (!lifetime.signal.aborted) await readIdentity()
  })
}
function openTicket() {
  ticketForm.value = true
  ticketAccepted.value = false
  error.value = password.value = ''
}
function acceptedTicket(name: string) {
  username.value = name
  ticketAccepted.value = true
  ticketForm.value = false
}
function togglePairing() {
  pairing.value = !pairing.value
  password.value = ''
}
function closeAccount() {
  accountPanel.value = null
}
function openDevices() {
  if (!canDevices.value) return
  if (props.mode === 'central') {
    closeAccount()
    centralPanel.value = 'devices'
  } else accountPanel.value = 'devices'
}
function viewEnvironment(target: string) {
  centralPanel.value = null
  workspace.value?.showEnvironment(target)
}
function notificationLink(target: unknown, thread: unknown): SessionLink | null {
  const threadId = typeof thread === 'string' && thread.length > 0 && thread.length <= 128 ? thread : null
  if (props.mode === 'local') return target == null && threadId ? { target: 'local', threadId } : null
  return typeof target === 'string' && target.length > 0 && target.length <= 128 ? { target, threadId } : null
}
function notificationMessage(event: MessageEvent) {
  if (event.data?.type !== 'open-thread') return
  const link = notificationLink(event.data.targetId, event.data.threadId)
  if (link) notification.value = link
}
watch([workspace, notification], ([pane, link]) => {
  if (!pane || !link) return
  notification.value = null
  pane.openNotification(link)
})
async function verifyCentral(signal: AbortSignal) {
  const expected = workspaceKey.value
  if (props.mode !== 'central' || !expected) return false
  const state = await adapter.identity(signal)
  if (signal.aborted || workspaceKey.value !== expected) return false
  if (!state.identity || state.mustChangePassword || identityKey(state.identity) !== expected) {
    expired()
    return false
  }
  auth.value = state
  if (!state.account?.platformAdmin && centralPanel.value === 'users') centralPanel.value = null
  return true
}
const {
  pending: logoutPending,
  phase: logoutPhase,
  busy: logoutBusy,
  begin: beginLogout,
  retry,
  check,
  acceptNewIdentity,
} = useLogout(
  props.mode,
  !!props.sharedLogin,
  () => {
    closeAccount()
    centralPanel.value = null
    notification.value = null
    resetReadConnection()
    adapter.clearIdentity()
    auth.value = null
  },
  () => {
    void loadIdentity()
  },
)

function logout() {
  const device = auth.value?.identity?.deviceId ?? auth.value?.deviceId
  if (device && !busy.value) beginLogout(device)
}
async function passwordChanged() {
  closeAccount()
  auth.value = null
  await nextTick()
  await loadIdentity()
}
function expired() {
  if (!auth.value?.authenticated) return
  closeAccount()
  centralPanel.value = null
  notification.value = null
  resetReadConnection()
  auth.value = null
  void loadIdentity()
}
onMounted(async () => {
  window.addEventListener(AUTH_EXPIRED, expired)
  const hash = new URLSearchParams(location.hash.slice(1))
  const link = notificationLink(hash.get('target'), hash.get('thread'))
  if (link) {
    history.replaceState(history.state, '', location.pathname + location.search)
    notification.value = link
  }
  navigator.serviceWorker?.addEventListener('message', notificationMessage)
  if (logoutPending.value) return
  await loadIdentity()
  if (auth.value?.method === 'ssh' && !auth.value.authenticated) await login()
})
onBeforeUnmount(() => {
  lifetime.abort()
  window.removeEventListener(AUTH_EXPIRED, expired)
  navigator.serviceWorker?.removeEventListener('message', notificationMessage)
})
</script>

<template>
  <LogoutPending
    v-if="logoutPending"
    :phase="logoutPhase"
    :busy="logoutBusy"
    @retry="retry"
    @check="check"
    @change="acceptNewIdentity"
  />
  <SessionWorkspace
    v-else-if="auth?.identity && !auth.mustChangePassword"
    :key="workspaceKey"
    ref="workspace"
    :identity="auth.identity"
    :adapter="adapter"
    :manage-threads="auth.manageThreads"
    :delete-threads="auth.deleteThreads"
    :prompt-library="auth.promptLibraryAccess ? promptLibrary : undefined"
    @expired="expired"
    :can-devices="mode === 'local' && canDevices"
    :shell-modal="!!accountPanel || !!centralPanel"
    :switch-mode="switchMode"
    @devices="openDevices"
  >
    <template #account="{ variant, expanded }">
      <button
        v-if="mode === 'central' && !combined && auth?.canUseLocal"
        type="button"
        class="outline environment-trigger"
        :class="{ 'environment-trigger-rail': variant === 'rail' }"
        aria-label="本机（Local）"
        :disabled="connectingLocal"
        @click="connectLocal"
      >
        {{ connectingLocal ? '正在连接本机…' : variant === 'header' || expanded ? '本机（Local）' : '本机' }}
      </button>
      <span v-if="localConnectionError" class="error" role="alert">{{ localConnectionError }}</span>
      <button
        v-if="mode === 'central'"
        type="button"
        class="outline environment-trigger"
        :class="{ 'environment-trigger-rail': variant === 'rail' }"
        aria-label="管理运行环境"
        title="管理运行环境"
        @click="centralPanel = 'targets'"
      >
        {{ variant === 'header' || expanded ? '运行环境' : '环境' }}
      </button>
      <AccountMenu
        v-if="account"
        :name="account.name"
        :role-label="account.roleLabel"
        :variant="variant"
        :expanded="expanded"
        :disabled="busy"
        :switch-mode="switchMode"
        @profile="accountPanel = 'profile'"
        @logout="logout"
      />
    </template>
  </SessionWorkspace>
  <div v-else class="login-shell">
    <section class="login-card">
      <div class="login-brand">
        <div class="brandmark">&gt;_</div>
        <strong>Codex RC</strong>
      </div>
      <h1>{{ auth?.mustChangePassword ? '设置新密码' : ticketForm ? '使用一次性凭据' : '登录工作台' }}</h1>
      <p v-if="ticketAccepted && !ticketForm" role="status">密码已设置，请登录。</p>
      <PasswordChangeForm
        v-if="auth?.mustChangePassword"
        :endpoint="adapter.passwordEndpoint"
        :remember-days="auth?.rememberDays"
        :initial="true"
        @changed="passwordChanged"
        @logout="logout"
        @expired="expired"
      />
      <AccountTicketForm
        v-else-if="ticketForm && auth?.accountTickets && !auth.authenticated"
        @cancel="ticketForm = false"
        @accepted="acceptedTicket"
      />
      <form v-else-if="auth && !auth.authenticated" @submit.prevent="login">
        <template v-if="auth.method !== 'ssh'">
          <label v-if="auth.method === 'password'"
            >用户名<input v-model="username" autocomplete="username" required
          /></label>
          <label>
            {{ auth.method === 'password' ? '密码' : pairing ? '一次性配对码' : '访问口令' }}
            <input v-model="password" type="password" autocomplete="current-password" required />
          </label>
          <RememberLogin v-model="remember" :days="auth.rememberDays" />
        </template>
        <button class="primary" :disabled="busy">
          {{ auth.method === 'ssh' ? '验证 SSH 通道' : '登录' }}
        </button>
      </form>
      <button v-else class="outline" :disabled="busy" @click="loadIdentity">重新读取登录状态</button>
      <button
        v-if="auth?.method === 'token' && !auth.authenticated && adapter.pair"
        type="button"
        class="outline"
        :disabled="busy"
        @click="togglePairing"
      >
        {{ pairing ? '使用访问口令' : '使用设备配对码' }}
      </button>
      <button
        v-if="auth?.accountTickets && !auth.authenticated && !ticketForm"
        type="button"
        class="outline"
        @click="openTicket"
      >
        使用邀请或恢复码
      </button>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </section>
  </div>
  <AccountProfile
    v-if="accountPanel === 'profile' && account"
    :name="account.name"
    :role-label="account.roleLabel"
    :workspace="account.workspace"
    :auth-label="accountAuth"
    :mode-label="mode === 'local' ? '本机直连' : '中心服务'"
    :can-change-password="canChangePassword"
    :can-devices="canDevices"
    @close="closeAccount"
    @password="accountPanel = 'password'"
    @devices="openDevices"
    @clear-device="workspace?.clearDeviceData()"
  />
  <div v-if="accountPanel === 'password' && canChangePassword" class="modal-scrim" @click.self="closeAccount">
    <section
      ref="passwordDialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-label="修改密码"
      @keydown="trapPassword"
      @keydown.esc.stop="closeAccount"
    >
      <header class="dialog-header">
        <h2>修改密码</h2>
        <button class="dialog-close icon-btn" aria-label="关闭修改密码" @click="closeAccount">×</button>
      </header>
      <div class="dialog-body">
        <PasswordChangeForm
          :endpoint="adapter.passwordEndpoint"
          :remember-days="auth?.rememberDays"
          :initial="false"
          @changed="passwordChanged"
          @cancel="closeAccount"
          @expired="expired"
        />
      </div>
    </section>
  </div>
  <DevicesPanel
    v-if="mode === 'local' && accountPanel === 'devices' && canDevices"
    :ssh-only="auth?.method === 'ssh'"
    :pairing-enabled="auth?.method === 'token'"
    :password-mode="auth?.method === 'password'"
    @change-password="accountPanel = 'password'"
    @close="closeAccount"
  />
  <CentralTools
    v-if="mode === 'central' && auth?.identity && !auth.mustChangePassword && account"
    :key="workspaceKey"
    :panel="centralPanel"
    :device-id="auth.identity.deviceId"
    :name="account.name"
    :admin="!!account.platformAdmin"
    :account-tickets="!!auth.accountTickets"
    :can-offboard="!!auth.canOffboard"
    :random-password="!!auth.randomInitialPassword"
    :verify="verifyCentral"
    @select="centralPanel = $event"
    @close="centralPanel = null"
    @view="viewEnvironment"
    @changed="workspace?.refresh()"
    @expired="expired"
  />
</template>

<style scoped>
.environment-trigger-rail {
  color: #edf2fa;
  border-color: #ffffff44;
  background: transparent;
  padding-inline: 5px;
}
</style>
