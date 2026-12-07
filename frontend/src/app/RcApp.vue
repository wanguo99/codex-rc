<script setup lang="ts">
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { DeploymentMode, SessionLink } from '../domain/scope'
import { identityKey } from '../domain/scope'
import { LocalAdapter } from '../adapters/local'
import { CentralAdapter } from '../adapters/central'
import type { AuthState, WorkspaceAdapter } from '../adapters/ports'
import AccountTicketForm from './AccountTicketForm.vue'
import RecoverySettings from './RecoverySettings.vue'
import type { AccountSeed } from './accountRecovery'
import RememberLogin from '../RememberLogin.vue'
import LogoutPending from '../LogoutPending.vue'
import { useLogout } from '../useLogout'
import PasswordChangeForm from '../PasswordChangeForm.vue'
import AccountMenu from '../AccountMenu.vue'
import AccountProfile from '../AccountProfile.vue'
import DevicesPanel from '../DevicesPanel.vue'
import SessionWorkspace from '../workspace/SessionWorkspace.vue'
import { clearOpenSession } from '../workspace/openSessionHistory'
import { usePromptLibrary } from '../promptLibrary'
import { useDialogFocus } from '../dialogFocus'
import type { CentralPanel } from './CentralTools.vue'
import { AUTH_EXPIRED, resetReadConnection } from '../api'
import { isolatedAccountTab } from '../tabSessions'

const props = defineProps<{ mode: DeploymentMode; combined?: boolean; sharedLogin?: boolean }>()
const adapter: WorkspaceAdapter = props.mode === 'local' ? new LocalAdapter() : new CentralAdapter()
const auth = ref<AuthState | null>(null)
const switchMode = computed<DeploymentMode | undefined>(() => {
  if (!props.combined || isolatedAccountTab) return
  if (props.mode === 'local') return 'central'
  if (!props.sharedLogin || auth.value?.canUseLocal) return 'local'
})
const busy = ref(false)
const error = ref('')
const username = ref('')
const password = ref('')
const remember = ref(true)
const ticketForm = ref<AccountSeed | null>(null)
const ticketFormVersion = ref(0)
const ticketAccepted = ref(false)
const pairing = ref(false)
const accountPanel = ref<'profile' | 'password' | 'devices' | 'recovery' | null>(null)
const centralPanel = ref<CentralPanel | 'support' | null>(null)
const centralToolsLocked = ref(false)
const CentralTools = defineAsyncComponent(() => import('./CentralTools.vue'))
const SupportTickets = defineAsyncComponent(() => import('./SupportTickets.vue'))
const workspace = ref<InstanceType<typeof SessionWorkspace> | null>(null)
const notification = ref<SessionLink | null>(null)
const { dialog: passwordDialog, trap: trapPassword } = useDialogFocus()
const { dialog: recoveryDialog, trap: trapRecovery } = useDialogFocus()
watch(passwordDialog, (dialog) => dialog?.querySelector('input')?.focus({ preventScroll: true }))
const lifetime = new AbortController()
const account = computed(() => auth.value?.account)
watch(
  account,
  (value) => {
    document.title = value ? value.name + ' · Codex RC' : 'Codex RC'
  },
  { immediate: true },
)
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
async function readIdentity() {
  const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
  const state = await adapter.identity(signal)
  if (!signal.aborted && !logoutPending.value) {
    if (!state.identity || state.mustChangePassword) clearOpenSession()
    auth.value = state
  }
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
async function login(event?: SubmitEvent) {
  if (busy.value) return
  const form = event?.currentTarget
  // Password managers and browser form restoration can change live DOM fields
  // without dispatching input events. Submit the displayed values, never stale refs.
  if (!(form instanceof HTMLFormElement) && auth.value?.method !== 'ssh') return
  const fields = form instanceof HTMLFormElement ? new FormData(form) : null
  const name = String(fields?.get('username') ?? '').trim()
  const value = String(fields?.get('password') ?? '')
  username.value = name
  password.value = ''
  const secretField = form instanceof HTMLFormElement ? form.elements.namedItem('password') : null
  if (secretField instanceof HTMLInputElement) secretField.value = ''
  await runAuth(async () => {
    if (pairing.value && adapter.pair) await adapter.pair(value, remember.value)
    else
      await adapter.login({
        username: name,
        password: value,
        remember: auth.value?.rememberDays !== 0 && remember.value,
      })
    if (!lifetime.signal.aborted) await readIdentity()
  })
}
function openTicket(seed: AccountSeed) {
  ticketFormVersion.value++
  ticketForm.value = seed
  ticketAccepted.value = false
  error.value = password.value = ''
}
function acceptedTicket(name: string) {
  username.value = name
  ticketAccepted.value = true
  ticketForm.value = null
}
function togglePairing() {
  pairing.value = !pairing.value
  password.value = ''
}
function closeAccount() {
  accountPanel.value = null
}
function closeAccountProfile() {
  closeAccount()
  workspace.value?.restoreAccountFocus()
}
function closeCentralTools() {
  if (centralToolsLocked.value) return
  centralPanel.value = null
  workspace.value?.restoreRailFocus()
}
function toggleConnections() {
  if (centralToolsLocked.value) return
  if (centralPanel.value === 'targets' || centralPanel.value === 'tutorial') closeCentralTools()
  else centralPanel.value = 'targets'
}
function toggleUsers() {
  if (props.mode !== 'central' || !account.value?.platformAdmin || centralToolsLocked.value) return
  if (centralPanel.value === 'users') closeCentralTools()
  else {
    closeAccount()
    centralPanel.value = 'users'
  }
}
function toggleSupport() {
  if (props.mode !== 'central' || !auth.value?.supportTickets || centralToolsLocked.value) return
  if (centralPanel.value === 'support') closeCentralTools()
  else {
    closeAccount()
    centralPanel.value = 'support'
  }
}
function openProfile() {
  if (centralToolsLocked.value || workspace.value?.closeSettings(false) === false) return
  centralPanel.value = null
  workspace.value?.closeRail(false)
  accountPanel.value = 'profile'
}
function openDevices() {
  if (!canDevices.value || centralToolsLocked.value || workspace.value?.closeSettings(false) === false) return
  if (props.mode === 'central') {
    closeAccount()
    centralPanel.value = 'devices'
  } else accountPanel.value = 'devices'
}
function viewEnvironment(target: string) {
  closeCentralTools()
  workspace.value?.showEnvironment(target)
}
function notificationLink(target: unknown, thread: unknown): SessionLink | null {
  const threadId = typeof thread === 'string' && thread.length > 0 && thread.length <= 128 ? thread : null
  if (props.mode === 'local') return target == null && threadId ? { target: 'local', threadId } : null
  return typeof target === 'string' && target.length > 0 && target.length <= 128 ? { target, threadId } : null
}
function notificationMessage(event: MessageEvent) {
  if (isolatedAccountTab || event.data?.type !== 'open-thread') return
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
    clearOpenSession()
    closeAccount()
    centralPanel.value = null
    centralToolsLocked.value = false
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
  clearOpenSession()
  closeAccount()
  centralPanel.value = null
  centralToolsLocked.value = false
  notification.value = null
  resetReadConnection()
  auth.value = null
  void loadIdentity()
}
// A copied invitation may change only the fragment of an already open login
// page. Handle that navigation as well as a fresh page load, without retaining
// the bearer code in browser history.
function openInvitationFromHash() {
  if (props.mode !== 'central' || !auth.value) return
  const hash = new URLSearchParams(location.hash.slice(1))
  if (hash.get('account') !== 'invite') return
  const inviteName = hash.get('username') ?? ''
  const inviteCode = hash.get('code') ?? ''
  history.replaceState(history.state, '', location.pathname + location.search)
  if (
    auth.value.accountTickets &&
    !auth.value.authenticated &&
    (!inviteName || /^[a-z0-9][a-z0-9._-]{2,39}$/.test(inviteName)) &&
    /^[a-zA-Z0-9_-]{32,128}$/.test(inviteCode)
  ) {
    openTicket({ flow: 'invite', username: inviteName, code: inviteCode })
  }
}
onMounted(async () => {
  window.addEventListener(AUTH_EXPIRED, expired)
  window.addEventListener('hashchange', openInvitationFromHash)
  const hash = new URLSearchParams(location.hash.slice(1))
  const inviteName = hash.get('username') ?? ''
  const inviteCode = hash.get('code') ?? ''
  const inviteLink = props.mode === 'central' && hash.get('account') === 'invite'
  const registrationRequested =
    props.mode === 'central' && new URLSearchParams(location.search).get('register') === '1'
  if (inviteLink) history.replaceState(history.state, '', location.pathname + location.search)
  const link = notificationLink(hash.get('target'), hash.get('thread'))
  if (link && !inviteLink) {
    history.replaceState(history.state, '', location.pathname + location.search)
    notification.value = link
  }
  navigator.serviceWorker?.addEventListener('message', notificationMessage)
  if (logoutPending.value) return
  await loadIdentity()
  if (
    inviteLink &&
    auth.value?.accountTickets &&
    !auth.value.authenticated &&
    (!inviteName || /^[a-z0-9][a-z0-9._-]{2,39}$/.test(inviteName)) &&
    /^[a-zA-Z0-9_-]{32,128}$/.test(inviteCode)
  ) {
    openTicket({ flow: 'invite', username: inviteName, code: inviteCode })
  } else if (
    registrationRequested &&
    !inviteLink &&
    auth.value?.publicRegistration &&
    !auth.value.authenticated
  ) {
    const url = new URL(location.href)
    url.searchParams.delete('register')
    history.replaceState(history.state, '', url)
    openTicket({ flow: 'register' })
  }
  if (auth.value?.method === 'ssh' && !auth.value.authenticated) await login()
})
onBeforeUnmount(() => {
  lifetime.abort()
  window.removeEventListener(AUTH_EXPIRED, expired)
  window.removeEventListener('hashchange', openInvitationFromHash)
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
    :can-manage-connections="mode === 'central'"
    :can-manage-users="mode === 'central' && !!account?.platformAdmin"
    :users-open="centralPanel === 'users'"
    :support-open="centralPanel === 'support'"
    :can-support="mode === 'central' && !!auth.supportTickets"
    :connections-open="!!centralPanel"
    :connections-locked="centralToolsLocked"
    :shell-modal="!!accountPanel"
    :switch-mode="switchMode"
    @devices="openDevices"
    @connections="toggleConnections"
    @users="toggleUsers"
    @support="toggleSupport"
    @close-connections="closeCentralTools"
  >
    <template #account="{ connectionState }">
      <AccountMenu
        v-if="account"
        :name="account.name"
        :role-label="account.roleLabel"
        :connection-state="connectionState"
        :disabled="busy"
        :switch-mode="switchMode"
        @profile="openProfile"
        @logout="logout"
      />
    </template>
    <template #connections="{ mobile }">
      <SupportTickets
        v-if="centralPanel === 'support' && auth?.supportTickets && account"
        :key="account.platformAdmin ? 'support-admin' : 'support-user'"
        :mobile="mobile"
        :username="account.name"
        :admin="!!account.platformAdmin"
        @close="closeCentralTools"
        @locked="centralToolsLocked = $event"
      />
      <CentralTools
        v-else-if="mode === 'central' && auth?.identity && account && centralPanel !== 'support'"
        :panel="centralPanel"
        :mobile="mobile"
        :device-id="auth.identity.deviceId"
        :name="account.name"
        :admin="!!account.platformAdmin"
        :account-tickets="!!auth.accountTickets"
        :account-recovery="!!auth.accountRecovery"
        :can-offboard="!!auth.canOffboard"
        :can-use-local="!combined && !!auth.canUseLocal"
        :random-password="!!auth.randomInitialPassword"
        :verify="verifyCentral"
        @select="centralPanel = $event"
        @locked="centralToolsLocked = $event"
        @close="closeCentralTools"
        @view="viewEnvironment"
        @changed="workspace?.refresh()"
        @expired="expired"
      />
    </template>
  </SessionWorkspace>
  <div v-else class="login-shell">
    <section class="login-card">
      <div class="login-brand">
        <div class="brandmark">&gt;_</div>
        <strong>Codex RC</strong>
      </div>
      <h1>
        {{
          auth?.mustChangePassword
            ? '设置新密码'
            : ticketForm?.flow === 'register'
              ? '注册普通账号'
              : ticketForm?.flow === 'recover'
                ? '找回密码'
                : ticketForm?.flow === 'invite'
                  ? '接受注册邀请'
                  : ticketForm
                    ? '管理员恢复码'
                    : '登录工作台'
        }}
      </h1>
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
        :key="ticketFormVersion"
        :seed="ticketForm"
        @cancel="ticketForm = null"
        @admin-recovery="openTicket({ flow: 'admin-recovery', username: $event })"
        @accepted="acceptedTicket"
      />
      <form v-else-if="auth && !auth.authenticated" method="post" @submit.prevent="login">
        <template v-if="auth.method !== 'ssh'">
          <label v-if="auth.method === 'password'"
            >用户名<input
              v-model="username"
              name="username"
              autocomplete="username"
              autocapitalize="none"
              :spellcheck="false"
              maxlength="40"
              required
          /></label>
          <label>
            {{ auth.method === 'password' ? '密码' : pairing ? '一次性配对码' : '访问口令' }}
            <input
              v-model="password"
              name="password"
              type="password"
              autocomplete="current-password"
              required
            />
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
      <a
        v-if="auth?.publicRegistration && !auth.authenticated && !ticketForm"
        class="outline registration-link"
        href="/central/?register=1"
        @click.exact.prevent="openTicket({ flow: 'register', username })"
      >
        注册账号
      </a>
      <button
        v-if="(auth?.accountRecovery || auth?.accountTickets) && !auth.authenticated && !ticketForm"
        type="button"
        class="outline"
        @click="openTicket({ flow: auth?.accountRecovery ? 'recover' : 'admin-recovery', username })"
      >
        忘记密码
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
    :can-recover="auth?.accountRecovery"
    @close="closeAccountProfile"
    @password="accountPanel = 'password'"
    @recovery="accountPanel = 'recovery'"
    @devices="openDevices"
    @clear-device="workspace?.clearDeviceData()"
  />
  <div
    v-if="accountPanel === 'recovery' && auth?.accountRecovery"
    class="modal-scrim"
    @click.self="closeAccount"
  >
    <section
      ref="recoveryDialog"
      class="dialog"
      role="dialog"
      aria-modal="true"
      aria-label="找回设置"
      @keydown="trapRecovery"
      @keydown.esc.stop="closeAccount"
    >
      <header class="dialog-header">
        <h2>找回设置</h2>
        <button class="dialog-close icon-btn" aria-label="关闭找回设置" @click="closeAccount">×</button>
      </header>
      <div class="dialog-body"><RecoverySettings :admin="!!account?.platformAdmin" /></div>
    </section>
  </div>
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
</template>

<style scoped>
.registration-link {
  display: inline-block;
  color: inherit;
  text-decoration: none;
}
</style>
