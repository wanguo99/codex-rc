<script setup lang="ts">
import { backdropDismiss } from '../shared/browser/backdropDismiss'
import { computed, defineAsyncComponent, onMounted, provide, ref, shallowRef, watch } from 'vue'
import { useNoticeNavigation } from '../application/runtime/useNoticeNavigation'
import { identityKey } from '../domain/scope'
import { ApiV2Adapter } from '../adapters/v2/workspace'
import { standaloneCatalogs } from '../adapters/v2/modelCatalogs'
import { standaloneCatalogKey } from '../ports/models'
import { planToolsPort } from '../adapters/v2/planTools'
import { planToolsKey } from '../ports/planTools'
import {
  AccountTicketForm,
  RecoverySettings,
  PasswordChangeForm,
  AccountMenu,
  AccountProfile,
} from '../features/account'
import { accountPort } from '../adapters/v2/account'
import type { AccountSeed } from '../ports/account'
import StartupShell from './StartupShell.vue'
import ServiceNotice from './ServiceNotice.vue'

import LogoutPending from '../LogoutPending.vue'
import type { TerminalPort } from '../ports/terminal'
import type WorkspaceComponent from '../workspace/SessionWorkspace.vue'
import { clearOpenSession } from '../shared/browser/openSessionHistory'
import { clearReadingPositions } from '../browserStorage'
import { usePromptLibrary } from '../application/queries/promptLibrary'
import { promptPort } from '../adapters/v2/prompts'
import { useDialogFocus } from '../shared/accessibility/dialogFocus'
import { useDialogLoader } from '../shared/ui/dialogLoader'
import WorkspaceModal from '../shared/ui/WorkspaceModal.vue'
import type { ManagementTab } from './ManagementPanel.vue'
import { identityPort } from '../adapters/v2/identity'
import { loadTutorialPanel } from '../features/tutorial'
import { useWebSession } from '../auth/useWebSession'

const adapter = new ApiV2Adapter()
provide(planToolsKey, planToolsPort)
provide(standaloneCatalogKey, standaloneCatalogs)
const {
  signal,
  authSession,
  auth,
  busy,
  error,
  username,
  password,
  passwordVisible,
  expired,
  syncCredentials,
  togglePassword,
  keepLogin,
  offlineCheck,
  nameField,
  replaced,
  enterCurrent,
  recheck,
  loadIdentity,
  login,
  logoutPending,
  logoutPhase,
  logoutBusy,
  retry,
  check,
  acceptNewIdentity,
  logout,
  passwordChanged,
} = useWebSession(identityPort, { clearScope, clearNavigation })
const ticketForm = ref<AccountSeed | null>(null)
const ticketFormVersion = ref(0)
const ticketAccepted = ref(false)
const accountPanel = ref<'profile' | 'password' | 'recovery' | null>(null)
const managementPanel = ref<ManagementTab | 'tutorial' | null>(null)
const managementLocked = ref(false)
// Keep the independent socket adapter in the authenticated workspace chunk.
const terminalPort = shallowRef<TerminalPort>()
const SessionWorkspace = defineAsyncComponent({
  loader: async () => {
    const { default: view, transport } = await import('./SessionWorkspace')
    terminalPort.value = transport
    return view
  },
  loadingComponent: StartupShell,
  errorComponent: StartupShell,
  delay: 0,
})
// A hidden slot must not fetch the management views. Reuse the loaded
// component within this workspace and cancel a pending open when it closes.
function panelFailed() {
  workspace.value?.showToast('管理面板加载失败，请刷新页面后重试。')
}
const ManagementPanel = useDialogLoader(
  () => managementPanel.value === 'targets' || managementPanel.value === 'users',
  () => import('./ManagementPanel.vue'),
  closeManagementPanel,
  panelFailed,
)
const TutorialPanel = useDialogLoader(
  () => managementPanel.value === 'tutorial',
  loadTutorialPanel,
  closeManagementPanel,
  panelFailed,
)
// Vue forwards the async component ref to its loading and error shells too.
// Neither shell owns a prompt library or can receive notification navigation.
const workspaceView = ref<InstanceType<typeof WorkspaceComponent | typeof StartupShell> | null>(null)
const workspace = computed(() => {
  const view = workspaceView.value
  return view && 'refresh' in view ? view : null
})
const { dialog: passwordDialog, trap: trapPassword } = useDialogFocus('passwordDialog')
const { trap: trapRecovery } = useDialogFocus('recoveryDialog')
watch(passwordDialog, (dialog) => dialog?.querySelector('input')?.focus({ preventScroll: true }))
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
const promptLibrary = usePromptLibrary(promptPort, promptScope)
const workspaceKey = computed(() => (auth.value?.identity ? identityKey(auth.value.identity) : ''))
// Invitations and administrator recovery consume tickets. Self-service flows have their own flags.
watch([auth, ticketForm], ([session, ticket]) => {
  if (!ticket) return
  const capability =
    ticket.flow === 'register'
      ? 'publicRegistration'
      : ticket.flow === 'recover'
        ? 'accountRecovery'
        : 'accountTickets'
  if (!session?.[capability] || session.authenticated) ticketForm.value = null
})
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
const {
  clear: clearNotice,
  restoreLink,
  resolveNotice,
} = useNoticeNavigation(adapter.notifications, signal, workspace, () =>
  logoutPending.value || replaced.value ? '' : workspaceKey.value,
)
watch(account, (value) => {
  if (!value?.platformAdmin && managementPanel.value === 'users') managementPanel.value = null
})
function clearNavigation() {
  clearOpenSession()
  clearReadingPositions()
}
function clearScope() {
  clearNotice()
  clearNavigation()
  closeAccount()
  managementPanel.value = null
  managementLocked.value = false
  ManagementPanel.value = undefined
  TutorialPanel.value = undefined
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
  const opts = { signal }
  navigator.serviceWorker?.addEventListener?.(
    'message',
    (event) => {
      if (event.data?.type === 'rc-open-notice') void resolveNotice(event.data.ticket)
    },
    opts,
  )
  window.addEventListener('hashchange', openInvitationFromHash, opts)
  const hash = new URLSearchParams(location.hash.slice(1))
  const inviteName = hash.get('username') ?? ''
  const inviteCode = hash.get('code') ?? ''
  const inviteLink = hash.get('account') === 'invite'
  const registrationRequested = new URLSearchParams(location.search).get('register') === '1'
  if (inviteLink) history.replaceState(history.state, '', location.pathname + location.search)
  const ticket = hash.get('notice')
  if (ticket) history.replaceState(history.state, '', location.pathname + location.search)
  if (!inviteLink && restoreLink(hash)) {
    history.replaceState(history.state, '', location.pathname + location.search)
  }
  if (logoutPending.value) return
  await loadIdentity()
  if (signal.aborted) return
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
    ref="workspaceView"
    :identity="auth.identity"
    :adapter="adapter"
    :terminal-port="terminalPort!"
    :verify-sensitive="authSession.verifySensitive"
    :identity-current="authSession.isCurrent"
    :identity-write-ready="authSession.canWrite"
    :revalidate-recovery="authSession.revalidateRecovery"
    @degraded="authSession.degrade"
    @cancel-notice="clearNotice"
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
      <TutorialPanel
        v-if="managementPanel === 'tutorial' && TutorialPanel"
        :mobile="mobile"
        @close="closeManagementPanel"
      />
      <ManagementPanel
        :enroll="enroll"
        v-else-if="managementPanel !== 'tutorial' && ManagementPanel && auth?.identity && account"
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
      <WorkspaceModal v-else-if="managementPanel" label="正在打开管理面板" @close="closeManagementPanel">
        <button type="button" @click="closeManagementPanel">取消打开管理面板</button>
      </WorkspaceModal>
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
        :key="workspaceKey"
        :port="accountPort"
        :initial="true"
        :remember="keepLogin && !!auth.rememberDays"
        @changed="passwordChanged"
        @logout="logout"
        @expired="expired"
      />
      <AccountTicketForm
        v-else-if="ticketForm && auth && !auth.authenticated"
        :key="ticketFormVersion"
        :port="accountPort"
        :seed="ticketForm"
        :account-tickets="!!auth.accountTickets"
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
      <div class="dialog-body">
        <RecoverySettings
          :key="workspaceKey"
          :port="accountPort"
          :admin="!!account?.platformAdmin"
          @expired="expired"
        />
      </div>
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
          :key="workspaceKey"
          :port="accountPort"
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
