<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { DeploymentMode } from '../domain/scope'
import { identityKey } from '../domain/scope'
import { LocalAdapter } from '../adapters/local'
import { CentralAdapter } from '../adapters/central'
import type { AuthState, WorkspaceReader } from '../adapters/ports'
import RememberLogin from '../RememberLogin.vue'
import PasswordChangeForm from '../PasswordChangeForm.vue'
import AccountMenu from '../AccountMenu.vue'
import AccountProfile from '../AccountProfile.vue'
import DevicesPanel from '../DevicesPanel.vue'
import SessionWorkspace from '../workspace/SessionWorkspace.vue'
import { usePromptLibrary } from '../promptLibrary'
import { useDialogFocus } from '../dialogFocus'

const props = defineProps<{ mode: DeploymentMode }>()
const adapter: WorkspaceReader = props.mode === 'local' ? new LocalAdapter() : new CentralAdapter()
const auth = ref<AuthState | null>(null)
const busy = ref(false)
const error = ref('')
const username = ref('')
const password = ref('')
const remember = ref(true)
const pairing = ref(false)
const accountPanel = ref<'profile' | 'password' | 'devices' | null>(null)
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
const canDevices = computed(() => props.mode === 'local' && !!account.value?.canDevices)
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
  if (!signal.aborted) auth.value = state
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
    else await adapter.login({ username: username.value.trim(), password: value, remember: remember.value })
    if (!lifetime.signal.aborted) await readIdentity()
  })
}
function togglePairing() {
  pairing.value = !pairing.value
  password.value = ''
}
function closeAccount() {
  accountPanel.value = null
}
async function logout() {
  if (busy.value) return
  closeAccount()
  await runAuth(async () => {
    const previous = auth.value
    auth.value = previous
      ? { ...previous, authenticated: false, identity: null, account: undefined, mustChangePassword: false }
      : null
    try {
      await adapter.logout()
    } catch {
      throw new Error('退出结果未确认，请检查连接后重试。')
    }
  })
}
async function passwordChanged() {
  closeAccount()
  auth.value = null
  await nextTick()
  await loadIdentity()
}
function expired() {
  closeAccount()
  auth.value = null
  void loadIdentity()
}
onMounted(async () => {
  await loadIdentity()
  if (auth.value?.method === 'ssh' && !auth.value.authenticated) await login()
})
onBeforeUnmount(() => lifetime.abort())
</script>

<template>
  <SessionWorkspace
    v-if="auth?.identity && !auth.mustChangePassword"
    :key="workspaceKey"
    :identity="auth.identity"
    :adapter="adapter"
    :manage-threads="auth.manageThreads"
    :delete-threads="auth.deleteThreads"
    :prompt-library="auth.promptLibraryAccess ? promptLibrary : undefined"
    @expired="expired"
    :can-devices="canDevices"
    @devices="accountPanel = 'devices'"
  >
    <template #account="{ variant, expanded }">
      <AccountMenu
        v-if="account"
        :name="account.name"
        :role-label="account.roleLabel"
        :variant="variant"
        :expanded="expanded"
        :disabled="busy"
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
      <h1>{{ auth?.mustChangePassword ? '设置新密码' : '登录工作台' }}</h1>
      <PasswordChangeForm
        v-if="auth?.mustChangePassword"
        :endpoint="adapter.passwordEndpoint"
        :initial="true"
        @changed="passwordChanged"
        @logout="logout"
        @expired="expired"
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
          <RememberLogin v-model="remember" />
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
    @devices="accountPanel = 'devices'"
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
          :initial="false"
          @changed="passwordChanged"
          @cancel="closeAccount"
          @expired="expired"
        />
      </div>
    </section>
  </div>
  <DevicesPanel
    v-if="accountPanel === 'devices' && canDevices"
    :ssh-only="auth?.method === 'ssh'"
    :pairing-enabled="auth?.method === 'token'"
    :password-mode="auth?.method === 'password'"
    @change-password="accountPanel = 'password'"
    @close="closeAccount"
  />
</template>
