<script setup lang="ts">
import { backdropDismiss } from '../backdropDismiss'
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { SessionLink } from '../domain/scope'
import { identityKey } from '../domain/scope'
import { CentralAdapter } from '../adapters/central'
import AccountTicketForm from './AccountTicketForm.vue'
import StartupShell from './StartupShell.vue'
import ServiceNotice from './ServiceNotice.vue'
import RecoverySettings from './RecoverySettings.vue'
import type { AccountSeed } from './accountRecovery'
import { loginNames, updateNames, saveLogin, fillLogin } from './savedLogins'
import LogoutPending from '../LogoutPending.vue'
import { useLogout } from '../useLogout'
import PasswordChangeForm from '../PasswordChangeForm.vue'
import AccountMenu from '../AccountMenu.vue'
import AccountProfile from '../AccountProfile.vue'
import type WorkspaceComponent from '../workspace/SessionWorkspace.vue'
import { clearOpenSession, clearReadingPositions } from '../workspace/openSessionHistory'
import { usePromptLibrary } from '../promptLibrary'
import { useDialogFocus } from '../dialogFocus'
import type { CentralPanel } from './CentralTools.vue'
import {
  request,
  type ApiSchema,
  AUTH_EXPIRED,
  bindCentralDevice,
  bindMutationReadiness,
  resetReadConnection,
} from '../api'
import { watchLoginChange, notifyLoginChange, rememberDevice, replacedEvent } from '../browserLogin'
import { createSessionCoordinator } from '../auth/sessionCoordinator'
import { resetDocumentTheme } from '../documentTheme'

// The shell is exclusively the Central workspace.
const adapter = new CentralAdapter()
const authSession = createSessionCoordinator(adapter, bindCentralDevice, clearScope)
const auth = authSession.state
bindMutationReadiness(() => !!auth.value?.identity && authSession.canWrite(auth.value.identity))
const busy = ref(false)
const error = ref('')
const username = ref('')
const saveName = ref(false)
const keepLogin = ref(false)
const offlineCheck = ref(false)
const nameField = ref<HTMLInputElement>()
const names = ref(loginNames())
const openNames = ref(false)
function dismissNames(event: Event) {
  if (!(event.target instanceof Element && event.target.closest('.login-names'))) openNames.value = false
}
function closeNames() {
  openNames.value = false
  nameField.value?.focus()
}
function focusNames() {
  if (!names.value.length) return
  openNames.value = true
  void nextTick(() => document.querySelector<HTMLButtonElement>('.login-options button')?.focus())
}
function toggleNames() {
  names.value = loginNames()
  openNames.value = !openNames.value
}
function chooseName(name: string) {
  username.value = name
  openNames.value = false
  const field = document.querySelector<HTMLInputElement>('#login-password')
  if (field) {
    void fillLogin(name, field)
  }
}
const ticketForm = ref<AccountSeed | null>(null)
const ticketFormVersion = ref(0)
const ticketAccepted = ref(false)
const accountPanel = ref<'profile' | 'password' | 'recovery' | null>(null)
const centralPanel = ref<CentralPanel | 'tutorial' | null>(null)
const centralToolsLocked = ref(false)
const SessionWorkspace = defineAsyncComponent({
  loader: () => import('../workspace/SessionWorkspace.vue'),
  loadingComponent: StartupShell,
  errorComponent: StartupShell,
  delay: 0,
})
const CentralTools = defineAsyncComponent(() => import('./CentralTools.vue'))
const TutorialPanel = defineAsyncComponent(() => import('./TutorialPanel.vue'))
const workspace = ref<InstanceType<typeof WorkspaceComponent> | null>(null)
const notification = ref<SessionLink | null>(null)
const { dialog: passwordDialog, trap: trapPassword } = useDialogFocus('passwordDialog')
const { trap: trapRecovery } = useDialogFocus('recoveryDialog')
watch(passwordDialog, (dialog) => dialog?.querySelector('input')?.focus({ preventScroll: true }))
const lifetime = new AbortController()
const replaced = ref(false)
function lockPage() {
  authSession.invalidate()
  replaced.value = true
  resetDocumentTheme()
}
function enterCurrent() {
  rememberDevice(null)
  location.reload()
}
function cover(hidden: boolean) {
  const root = document.getElementById('app')
  if (root) {
    root.inert = hidden
    root.style.visibility = hidden ? 'hidden' : ''
  }
}
async function recheck(cross = false) {
  if (logoutPending.value || replaced.value) return
  const previous = auth.value?.identity
  if (!previous) return
  if (cross) authSession.invalidate(previous)
  cover(true)
  try {
    await authSession.restore(lifetime.signal)
    offlineCheck.value = false
  } catch {
    // A failed transport says nothing about the cookie. Keep private UI covered until verified.
    offlineCheck.value = !!auth.value?.identity
    if (!offlineCheck.value) error.value = '暂时无法核验登录'
  } finally {
    cover(offlineCheck.value)
  }
}
const account = computed(() => auth.value?.account)
watch(
  account,
  (value) => {
    document.title = value ? value.name + ' · Codex RC' : 'Codex RC'
  },
  { immediate: true },
)
const accountAuth = '用户名 / 密码'
const canChangePassword = computed(() => !!account.value?.canChangePassword)
const promptScope = computed(() =>
  workspace.value && auth.value?.identity && auth.value.promptLibraryAccess && !auth.value.mustChangePassword
    ? identityKey(auth.value.identity)
    : null,
)
const promptLibrary = usePromptLibrary(adapter.promptEndpoint, promptScope)
const workspaceKey = computed(() => (auth.value?.identity ? identityKey(auth.value.identity) : ''))
async function readIdentity() {
  const state = await authSession.restore(lifetime.signal)
  if (state && (!state.identity || state.mustChangePassword)) {
    clearOpenSession()
    clearReadingPositions()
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
  if (!(form instanceof HTMLFormElement)) return
  const fields = new FormData(form)
  const name = String(fields.get('username') ?? '').trim()
  const value = String(fields.get('password') ?? '')
  username.value = name
  const save = saveName.value
  saveName.value = false
  openNames.value = false
  const secretField = form.elements.namedItem('password')
  if (secretField instanceof HTMLInputElement) secretField.value = ''
  resetDocumentTheme()
  await runAuth(async () => {
    const remember = !!auth.value?.rememberDays && keepLogin.value
    await authSession.login({
      username: name,
      password: value,
      remember,
    })
    if (!auth.value?.mustChangePassword) keepLogin.value = false
    if (save && auth.value?.authenticated && !auth.value.mustChangePassword && account.value?.name === name) {
      void saveLogin(name, value)
      names.value = loginNames()
    }
  })
}
function openTicket(seed: AccountSeed) {
  ticketFormVersion.value++
  ticketForm.value = seed
  ticketAccepted.value = false
  error.value = ''
  openNames.value = false
}
function acceptedTicket(name: string) {
  username.value = name
  ticketAccepted.value = true
  ticketForm.value = null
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
  if (centralPanel.value === 'targets') closeCentralTools()
  else centralPanel.value = 'targets'
}
function toggleUsers() {
  if (!account.value?.platformAdmin || centralToolsLocked.value) return
  if (centralPanel.value === 'users') closeCentralTools()
  else {
    closeAccount()
    centralPanel.value = 'users'
  }
}
function toggleTutorial() {
  if (centralToolsLocked.value) return
  if (centralPanel.value === 'tutorial') closeCentralTools()
  else {
    closeAccount()
    centralPanel.value = 'tutorial'
  }
}
function openProfile() {
  if (centralToolsLocked.value || workspace.value?.closeSettings(false) === false) return
  centralPanel.value = null
  workspace.value?.closeDrawer(false)
  accountPanel.value = 'profile'
}
function viewEnvironment(target: string, create = false) {
  closeCentralTools()
  workspace.value?.showEnvironment(target, create)
}
let noticeSequence = 0
async function resolveNotice(ticket: unknown) {
  const identity = workspaceKey.value
  if (
    !identity ||
    logoutPending.value ||
    replaced.value ||
    typeof ticket !== 'string' ||
    !/^[\w-]{32}$/.test(ticket)
  )
    return
  const sequence = ++noticeSequence
  try {
    const dest = await request<ApiSchema<'NotificationLink'>>('/api/v2/notifications/open/' + ticket)
    if (sequence === noticeSequence && identity === workspaceKey.value && !lifetime.signal.aborted)
      notification.value = notificationLink(dest.target, dest.thread)
  } catch {
    // Leave the current session intact for expired or revoked links.
  }
}
function notificationLink(target: unknown, thread: unknown): SessionLink | null {
  const threadId = typeof thread === 'string' && thread.length > 0 && thread.length <= 128 ? thread : null
  return typeof target === 'string' && target.length > 0 && target.length <= 128 ? { target, threadId } : null
}
watch([workspace, notification], ([pane, link]) => {
  if (!pane?.openNotification || !link) return
  notification.value = null
  pane.openNotification(link)
})
watch(account, (value) => {
  if (!value?.platformAdmin && centralPanel.value === 'users') centralPanel.value = null
})
function clearScope() {
  if (offlineCheck.value) {
    offlineCheck.value = false
    cover(false)
  }
  noticeSequence++
  clearOpenSession()
  clearReadingPositions()
  closeAccount()
  centralPanel.value = null
  centralToolsLocked.value = false
  notification.value = null
  resetReadConnection()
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
  'central',
  () => {
    authSession.invalidate()
    notifyLoginChange()
  },
  (changed) => {
    if (changed) rememberDevice(null)
    notifyLoginChange()
    void loadIdentity()
  },
)
watch(
  [authSession.phase, logoutPending],
  ([phase, pending]) => {
    if (pending || phase === 'signed-out' || phase === 'restricted') resetDocumentTheme()
  },
  { immediate: true, flush: 'sync' },
)

function logout() {
  const device = auth.value?.identity?.deviceId
  if (device && !busy.value) beginLogout(device)
}
async function passwordChanged() {
  keepLogin.value = false
  rememberDevice(null)
  notifyLoginChange()
  closeAccount()
  authSession.invalidate()
  await nextTick()
  await loadIdentity()
}
function expired() {
  if (!auth.value?.authenticated) return
  void authSession.recover().catch((e) => {
    if (!lifetime.signal.aborted) error.value = (e as Error).message
  })
}
// A copied invitation may change only the fragment of an already open login
// page. Handle that navigation as well as a fresh page load, without retaining
// the bearer code in browser history.
function openInvitationFromHash() {
  if (!auth.value) return
  const hash = new URLSearchParams(location.hash.slice(1))
  if (hash.has('notice') && hash.get('account') !== 'invite') {
    history.replaceState(history.state, '', location.pathname + location.search)
    void resolveNotice(hash.get('notice'))
    return
  }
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
  const opts = { signal: lifetime.signal }
  navigator.serviceWorker?.addEventListener?.(
    'message',
    (event) => {
      if (event.data?.type === 'rc-open-notice') void resolveNotice(event.data.ticket)
    },
    opts,
  )
  window.addEventListener(replacedEvent, lockPage, opts)
  watchLoginChange(() => void recheck(true), lifetime.signal)
  window.addEventListener(
    'pagehide',
    (e) => {
      if (e.persisted && auth.value?.identity) cover(true)
    },
    opts,
  )
  window.addEventListener(
    'pageshow',
    (e) => {
      if (e.persisted) void recheck()
    },
    opts,
  )
  document.addEventListener(
    'visibilitychange',
    () => {
      if (document.visibilityState === 'visible') void recheck()
    },
    opts,
  )
  window.addEventListener(
    'online',
    () => {
      if (offlineCheck.value) void recheck()
      else if (!auth.value && !logoutPending.value && !replaced.value) void loadIdentity()
    },
    opts,
  )
  window.addEventListener(AUTH_EXPIRED, expired)
  window.addEventListener('hashchange', openInvitationFromHash)
  const hash = new URLSearchParams(location.hash.slice(1))
  const inviteName = hash.get('username') ?? ''
  const inviteCode = hash.get('code') ?? ''
  const inviteLink = hash.get('account') === 'invite'
  const registrationRequested = new URLSearchParams(location.search).get('register') === '1'
  if (inviteLink) history.replaceState(history.state, '', location.pathname + location.search)
  const ticket = hash.get('notice')
  if (ticket) history.replaceState(history.state, '', location.pathname + location.search)
  const link = notificationLink(hash.get('target'), hash.get('thread'))
  if (link && !inviteLink) {
    history.replaceState(history.state, '', location.pathname + location.search)
    notification.value = link
  }
  if (logoutPending.value) return
  await loadIdentity()
  if (!inviteLink) await resolveNotice(ticket)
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
})
onBeforeUnmount(() => {
  lifetime.abort()
  authSession.dispose()
  bindMutationReadiness(null)
  window.removeEventListener(AUTH_EXPIRED, expired)
  window.removeEventListener('hashchange', openInvitationFromHash)
})

const backdropEvents = backdropDismiss(closeAccount)
</script>

<template>
  <Teleport v-if="offlineCheck" to="body">
    <main class="login-shell" style="position: fixed; inset: 0">
      <h1>暂时无法核验登录</h1>
      <button class="primary" @click="recheck()">重新连接</button>
    </main>
  </Teleport>
  <main v-if="replaced" class="login-page">
    <section class="login-card">
      <h1>登录已变更</h1>
      <button type="button" class="reenter-workspace" @click="enterCurrent">重新进入工作台</button>
    </section>
  </main>
  <LogoutPending
    v-else-if="logoutPending"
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
    :verify-sensitive="authSession.verifySensitive"
    :identity-current="authSession.isCurrent"
    :identity-write-ready="authSession.canWrite"
    :revalidate-recovery="authSession.revalidateRecovery"
    @degraded="authSession.degrade"
    :manage-threads="auth.manageThreads"
    :delete-threads="auth.deleteThreads"
    :prompt-library="auth.promptLibraryAccess ? promptLibrary : undefined"
    @expired="expired"
    :can-manage-connections="true"
    :can-manage-users="!!account?.platformAdmin"
    :manage-updates="auth.manageUpdates"
    :users-open="centralPanel === 'users'"
    :tutorial-open="centralPanel === 'tutorial'"
    :connections-open="!!centralPanel"
    :connections-locked="centralToolsLocked"
    :shell-modal="!!accountPanel"
    @connections="toggleConnections"
    @users="toggleUsers"
    @tutorial="toggleTutorial"
    @close-connections="closeCentralTools"
  >
    <template #connectionNotice="{ issue }">
      <ServiceNotice :issue="issue" />
    </template>
    <template #account="{ connectionState, navigation, footer, openNavigation, onMenuChange }">
      <AccountMenu
        v-if="account"
        :name="account.name"
        :role-label="account.roleLabel"
        :connection-state="connectionState"
        :navigation="navigation"
        :footer="footer"
        @open-navigation="openNavigation"
        @menu-change="onMenuChange"
        :disabled="busy"
        @profile="openProfile"
        @logout="logout"
      />
    </template>
    <template #connections="{ mobile, enroll }">
      <TutorialPanel v-if="centralPanel === 'tutorial'" :mobile="mobile" @close="closeCentralTools" />
      <CentralTools
        :enroll="enroll"
        v-else-if="auth?.identity && account"
        :panel="centralPanel"
        :mobile="mobile"
        :identity="auth.identity"
        :identity-current="authSession.isCurrent"
        :identity-write-ready="authSession.canWrite"
        :name="account.name"
        :admin="!!account.platformAdmin"
        :account-tickets="!!auth.accountTickets"
        :account-recovery="!!auth.accountRecovery"
        :can-offboard="!!auth.canOffboard"
        :random-password="!!auth.randomInitialPassword"
        :verify-sensitive="authSession.verifySensitive"
        @locked="centralToolsLocked = $event"
        @close="closeCentralTools"
        @view="viewEnvironment"
        @changed="workspace?.refresh()"
        @expired="expired"
      />
    </template>
  </SessionWorkspace>
  <StartupShell v-else-if="!auth && !error" />
  <div v-else class="login-shell" @pointerdown="dismissNames" @focusin="dismissNames">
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
        :initial="true"
        :remember="keepLogin && !!auth.rememberDays"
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
        <div class="login-names" @keydown.esc="closeNames">
          <label for="login-name">用户名</label>
          <input
            id="login-name"
            ref="nameField"
            @keydown.down.prevent="focusNames"
            @focus="names = loginNames()"
            @input="openNames = false"
            v-model="username"
            name="username"
            autocomplete="username"
            autocapitalize="none"
            :spellcheck="false"
            maxlength="40"
            required
          />
          <button
            v-if="names.length"
            type="button"
            aria-label="已记住的账号"
            tabindex="-1"
            :aria-expanded="openNames"
            @click="toggleNames"
          />
          <div v-if="openNames && names.length" class="login-options">
            <div v-for="name in names" :key="name">
              <button type="button" @click="chooseName(name)">
                <span class="avatar" aria-hidden="true">{{ name[0].toUpperCase() }}</span>{{ name }}
              </button>
              <button
                type="button"
                :aria-label="'移除账号 ' + name"
                title="仅从列表移除"
                @click="names = updateNames(name)"
              >
                ×
              </button>
            </div>
          </div>
        </div>
        <div class="login-password-field">
          <label for="login-password">密码</label>
          <input
            id="login-password"
            name="password"
            type="password"
            autocomplete="current-password"
            required
          />
          <button
            v-if="(auth.accountRecovery || auth.accountTickets) && !ticketForm"
            type="button"
            class="login-text-action"
            @click="openTicket({ flow: auth.accountRecovery ? 'recover' : 'admin-recovery', username })"
          >
            忘记密码
          </button>
        </div>
        <div class="login-duration">
          <label><input type="checkbox" v-model="saveName" />记住账号，使用浏览器填充密码</label>
          <label v-if="auth.rememberDays"
            ><input type="checkbox" v-model="keepLogin" />保持登录
            {{ auth.rememberDays }} 天（仅限个人设备）</label
          >
        </div>
        <button class="primary" :disabled="busy">登录</button>
      </form>
      <button v-else class="outline" :disabled="busy" @click="loadIdentity">重新读取登录状态</button>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div v-if="auth?.publicRegistration && !auth.authenticated && !ticketForm" class="login-registration">
        <span>还没有账号？</span>
        <a
          class="login-text-action"
          href="/central/?register=1"
          @click.exact.prevent="openTicket({ flow: 'register', username })"
        >
          注册账号
        </a>
      </div>
    </section>
  </div>
  <AccountProfile
    v-if="accountPanel === 'profile' && account"
    :name="account.name"
    :role-label="account.roleLabel"
    :workspace="account.workspace"
    :auth-label="accountAuth"
    mode-label="中心服务"
    :can-change-password="canChangePassword"
    :can-recover="auth?.accountRecovery"
    @close="closeAccountProfile"
    @password="accountPanel = 'password'"
    @recovery="accountPanel = 'recovery'"
    @clear-device="workspace?.clearDeviceData()"
  />
  <div v-if="accountPanel === 'recovery' && auth?.accountRecovery" class="modal-scrim" v-on="backdropEvents">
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
  <div v-if="accountPanel === 'password' && canChangePassword" class="modal-scrim" v-on="backdropEvents">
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
          :initial="false"
          @changed="passwordChanged"
          @cancel="closeAccount"
          @expired="expired"
        />
      </div>
    </section>
  </div>
</template>

<style>
.login-names {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
}
.login-card .login-names input {
  grid-area: 2/1;
  padding-right: 46px;
}
.login-names > button {
  grid-area: 2/1;
  justify-self: end;
  display: grid;
  place-items: center;
  color: var(--muted);
  z-index: 1;
}
.login-names > button::before {
  content: '';
  width: 9px;
  height: 9px;
  border: solid currentColor;
  border-width: 0 2px 2px 0;
  transform: translateY(-2px) rotate(45deg);
}
.login-names > button:hover,
.login-names > button[aria-expanded='true'] {
  color: var(--accent);
}
.login-names > button[aria-expanded='true']::before {
  transform: translateY(2px) rotate(225deg);
}
.login-names button {
  min-width: 42px;
  min-height: 42px;
  font-size: 20px;
}
.login-options {
  position: absolute;
  top: 100%;
  width: 100%;
  z-index: 2;
  max-height: min(260px, 40dvh);
  overflow: auto;
  background: var(--dialog-bg);
  border: 1px solid var(--border);
  border-radius: 10px;
  box-shadow: var(--shadow-card);
}
.login-options div,
.login-options button:first-child {
  display: flex;
  align-items: center;
  gap: 10px;
}
.login-options div:hover {
  background: var(--accent-bg);
}
.login-options button:first-child {
  flex: 1;
  padding: 6px;
  text-align: left;
  overflow-wrap: anywhere;
  font-size: 15px;
}
.login-options button + button {
  color: var(--danger);
}
</style>
<style scoped>
.reenter-workspace {
  min-height: 44px;
  padding: 0;
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 0.22em;
}
.login-password-field {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-areas: 'label recovery' 'input input';
  align-items: center;
  column-gap: 8px;
}
.login-password-field label {
  grid-area: label;
}
.login-password-field input {
  grid-area: input;
}
.login-password-field button {
  grid-area: recovery;
}
.login-text-action {
  display: inline-flex;
  align-items: center;
  min-height: 32px;
  padding: 4px 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--chat-link);
  text-decoration: none;
}
.login-text-action:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}
.login-text-action:focus-visible {
  outline: 2px solid var(--focus);
  outline-offset: 2px;
  border-radius: 3px;
}
.login-registration {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-wrap: wrap;
  gap: 0 6px;
  margin-top: 12px;
  font-size: 13px;
  color: var(--muted);
}
</style>
