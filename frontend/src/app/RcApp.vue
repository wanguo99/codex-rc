<script setup lang="ts">
import { backdropDismiss } from '../backdropDismiss'
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { SessionLink } from '../domain/scope'
import { identityKey } from '../domain/scope'
import { ApiV2Adapter } from '../adapters/apiV2'
import AccountTicketForm from './AccountTicketForm.vue'
import StartupShell from './StartupShell.vue'
import ServiceNotice from './ServiceNotice.vue'
import RecoverySettings from './RecoverySettings.vue'
import type { AccountSeed } from './accountRecovery'

import LogoutPending from '../LogoutPending.vue'
import { useLogout } from '../useLogout'
import PasswordChangeForm from '../PasswordChangeForm.vue'
import AccountMenu from '../AccountMenu.vue'
import AccountProfile from '../AccountProfile.vue'
import type WorkspaceComponent from '../workspace/SessionWorkspace.vue'
import { clearOpenSession } from '../workspace/openSessionHistory'
import { clearReadingPositions } from '../workspace/readingPositions'
import { usePromptLibrary } from '../promptLibrary'
import { useDialogFocus } from '../dialogFocus'
import type { ManagementTab } from './ManagementPanel.vue'
import {
  request,
  type ApiSchema,
  AUTH_EXPIRED,
  bindSessionDevice,
  bindMutationReadiness,
  resetReadConnection,
} from '../api'
import { watchLoginChange, notifyLoginChange, rememberDevice, replacedEvent } from '../browserLogin'
import { createSessionCoordinator } from '../auth/sessionCoordinator'
import { resetDocumentTheme } from '../documentTheme'

const adapter = new ApiV2Adapter()
const authSession = createSessionCoordinator(adapter, bindSessionDevice, clearScope)
const auth = authSession.state
// Keep the login and workspace URLs in the same entry scope. Replacing the
// history entry preserves session anchors without leaving a stale login page.
watch(auth, (state) => {
  if (!state) return
  const url = new URL(location.href)
  const path = state.authenticated ? '/' : '/login'
  if (url.pathname === path) return
  url.pathname = path
  history.replaceState(history.state, '', url)
})
bindMutationReadiness(() => !!auth.value?.identity && authSession.canWrite(auth.value.identity))
const busy = ref(false)
const error = ref('')
const username = ref('')
const password = ref('')
const passwordVisible = ref(false)
const passwordField = ref<HTMLInputElement>()
watch(passwordField, (field) => {
  if (!field) {
    password.value = ''
    passwordVisible.value = false
  }
})
function togglePassword() {
  syncCredentials()
  passwordVisible.value = !passwordVisible.value
}
function syncCredentials() {
  // Autofill can update DOM values without firing input events.
  if (nameField.value) username.value = nameField.value.value
  if (passwordField.value) password.value = passwordField.value.value
}
const keepLogin = ref(false)
const { offlineCheck } = authSession
let retriedOnline = false
const nameField = ref<HTMLInputElement>()
const ticketForm = ref<AccountSeed | null>(null)
const ticketFormVersion = ref(0)
const ticketAccepted = ref(false)
const accountPanel = ref<'profile' | 'password' | 'recovery' | null>(null)
const managementPanel = ref<ManagementTab | 'tutorial' | null>(null)
const managementLocked = ref(false)
const SessionWorkspace = defineAsyncComponent({
  loader: () => import('../workspace/SessionWorkspace.vue'),
  loadingComponent: StartupShell,
  errorComponent: StartupShell,
  delay: 0,
})
const ManagementPanel = defineAsyncComponent(() => import('./ManagementPanel.vue'))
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
watch(offlineCheck, cover, { flush: 'sync' })
async function recheck(cross = false) {
  if (logoutPending.value || replaced.value) return
  const previous = auth.value?.identity
  if (!previous) return
  if (cross) authSession.invalidate(previous)
  cover(true)
  try {
    if (await authSession.restore(lifetime.signal)) retriedOnline = false
  } catch {
    // A failed transport says nothing about the cookie. Keep private UI covered until verified.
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
// The async component also binds this ref to StartupShell. Only SessionWorkspace exposes refresh.
const promptScope = computed(() =>
  typeof workspace.value?.refresh === 'function' &&
  auth.value?.identity &&
  auth.value.promptLibraryAccess &&
  !auth.value.mustChangePassword
    ? identityKey(auth.value.identity)
    : null,
)
const promptLibrary = usePromptLibrary(adapter.promptEndpoint, promptScope)
const workspaceKey = computed(() => (auth.value?.identity ? identityKey(auth.value.identity) : ''))
async function readIdentity() {
  const state = await authSession.restore(lifetime.signal)
  if (state) retriedOnline = false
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
  password.value = value
  passwordVisible.value = false
  resetDocumentTheme()
  await runAuth(async () => {
    const remember = !!auth.value?.rememberDays && keepLogin.value
    await authSession.login({
      username: name,
      password: value,
      remember,
    })
    if (!auth.value?.mustChangePassword) keepLogin.value = false
  })
}
function openTicket(seed: AccountSeed) {
  ticketFormVersion.value++
  ticketForm.value = seed
  ticketAccepted.value = false
  error.value = ''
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
function closeManagementPanel() {
  if (managementLocked.value) return
  managementPanel.value = null
  workspace.value?.restoreRailFocus()
}
function toggleConnections() {
  if (managementLocked.value) return
  if (managementPanel.value === 'targets') closeManagementPanel()
  else managementPanel.value = 'targets'
}
function toggleUsers() {
  if (!account.value?.platformAdmin || managementLocked.value) return
  if (managementPanel.value === 'users') closeManagementPanel()
  else {
    closeAccount()
    managementPanel.value = 'users'
  }
}
function toggleTutorial() {
  if (managementLocked.value) return
  if (managementPanel.value === 'tutorial') closeManagementPanel()
  else {
    closeAccount()
    managementPanel.value = 'tutorial'
  }
}
function openProfile() {
  if (managementLocked.value || workspace.value?.closeSettings(false) === false) return
  managementPanel.value = null
  workspace.value?.closeDrawer(false)
  accountPanel.value = 'profile'
}
function viewEnvironment(target: string, create = false) {
  closeManagementPanel()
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
  if (!value?.platformAdmin && managementPanel.value === 'users') managementPanel.value = null
})
function clearScope() {
  noticeSequence++
  clearOpenSession()
  clearReadingPositions()
  closeAccount()
  managementPanel.value = null
  managementLocked.value = false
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
      if (e.persisted && !offlineCheck.value) void recheck()
    },
    opts,
  )
  document.addEventListener(
    'visibilitychange',
    () => {
      if (document.visibilityState === 'visible' && !offlineCheck.value) void recheck()
    },
    opts,
  )
  window.addEventListener(
    'online',
    () => {
      if (retriedOnline || busy.value || logoutPending.value || replaced.value) return
      if (!auth.value || offlineCheck.value) {
        retriedOnline = true
        void (offlineCheck.value ? recheck() : loadIdentity())
      }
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
    :can-manage-users="!!account?.platformAdmin"
    :manage-updates="auth.manageUpdates"
    :users-open="managementPanel === 'users'"
    :tutorial-open="managementPanel === 'tutorial'"
    :connections-open="!!managementPanel"
    :connections-locked="managementLocked"
    :shell-modal="!!accountPanel"
    @connections="toggleConnections"
    @users="toggleUsers"
    @tutorial="toggleTutorial"
    @close-connections="closeManagementPanel"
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
      <TutorialPanel v-if="managementPanel === 'tutorial'" :mobile="mobile" @close="closeManagementPanel" />
      <ManagementPanel
        :enroll="enroll"
        v-else-if="auth?.identity && account"
        :panel="managementPanel"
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
        @locked="managementLocked = $event"
        @close="closeManagementPanel"
        @view="viewEnvironment"
        @changed="workspace?.refresh()"
        @expired="expired"
      />
    </template>
  </SessionWorkspace>
  <StartupShell v-else-if="!auth && !error" />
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
      <form v-else-if="auth && !auth.authenticated" method="post" autocomplete="on" @submit.prevent="login">
        <div class="login-username-field">
          <label for="login-name">用户名</label>
          <input
            id="login-name"
            ref="nameField"
            v-model="username"
            type="text"
            placeholder="请输入用户名"
            name="username"
            autocomplete="username"
            autocapitalize="none"
            :spellcheck="false"
            maxlength="40"
            required
          />
        </div>
        <div class="login-password-field">
          <label for="login-password">密码</label>
          <input
            id="login-password"
            ref="passwordField"
            v-model="password"
            placeholder="请输入密码"
            name="password"
            :type="passwordVisible ? 'text' : 'password'"
            autocomplete="current-password"
            required
          />
          <button
            type="button"
            class="password-toggle"
            :aria-label="passwordVisible ? '隐藏密码' : '显示密码'"
            aria-controls="login-password"
            @click="togglePassword"
          >
            <svg
              width="20"
              height="20"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="1.8"
              stroke-linecap="round"
              aria-hidden="true"
            >
              <path d="M2 12Q12 -3 22 12Q12 27 2 12Z" />
              <circle cx="12" cy="12" r="3" />
              <path v-if="passwordVisible" d="M3 3L21 21" />
            </svg>
          </button>
          <button
            v-if="(auth.accountRecovery || auth.accountTickets) && !ticketForm"
            type="button"
            class="login-text-action"
            @click="
              openTicket({
                flow: auth.accountRecovery ? 'recover' : 'admin-recovery',
                username: nameField?.value.trim(),
              })
            "
          >
            忘记密码
          </button>
        </div>
        <div v-if="auth.rememberDays" class="login-duration">
          <label
            ><input type="checkbox" v-model="keepLogin" @change="syncCredentials" />保持登录
            {{ auth.rememberDays }} 天（仅限个人设备）</label
          >
        </div>
        <button type="submit" class="primary" :disabled="busy">登录</button>
      </form>
      <button v-else class="outline" :disabled="busy" @click="loadIdentity">重新读取登录状态</button>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div v-if="auth?.publicRegistration && !auth.authenticated && !ticketForm" class="login-registration">
        <span>还没有账号？</span>
        <a
          class="login-text-action"
          href="/?register=1"
          @click.exact.prevent="openTicket({ flow: 'register', username: nameField?.value.trim() })"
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

<style scoped>
.reenter-workspace {
  min-height: 44px;
  padding: 0;
  color: var(--accent);
  text-decoration: underline;
  text-underline-offset: 0.22em;
}
.login-username-field {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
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
.login-card .login-password-field input {
  grid-area: input;
  padding-right: 48px;
}
.password-toggle {
  grid-area: input;
  justify-self: end;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 44px;
  height: 42px;
  color: var(--muted);
}
.password-toggle:hover {
  color: var(--accent);
}
.login-password-field .login-text-action {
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
