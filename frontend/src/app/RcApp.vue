<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { DeploymentMode } from '../domain/scope'
import { identityKey } from '../domain/scope'
import { LocalAdapter } from '../adapters/local'
import { CentralAdapter } from '../adapters/central'
import type { AuthState, WorkspaceReader } from '../adapters/ports'
import RememberLogin from '../RememberLogin.vue'
import PasswordChangeForm from '../PasswordChangeForm.vue'
import SessionWorkspace from '../workspace/SessionWorkspace.vue'
import { usePromptLibrary } from '../promptLibrary'

const props = defineProps<{ mode: DeploymentMode }>()
const adapter: WorkspaceReader = props.mode === 'local' ? new LocalAdapter() : new CentralAdapter()
const auth = ref<AuthState | null>(null)
const busy = ref(false)
const error = ref('')
const username = ref('')
const password = ref('')
const remember = ref(true)
const lifetime = new AbortController()
const promptScope = computed(() =>
  auth.value?.identity && auth.value.promptLibraryAccess && !auth.value.mustChangePassword
    ? identityKey(auth.value.identity)
    : null,
)
const promptLibrary = usePromptLibrary(adapter.promptEndpoint, promptScope)
const workspaceKey = computed(() => (auth.value?.identity ? identityKey(auth.value.identity) : ''))
async function loadIdentity() {
  busy.value = true
  error.value = ''
  try {
    const state = await adapter.identity(lifetime.signal)
    if (!lifetime.signal.aborted) auth.value = state
  } catch (e) {
    if (!lifetime.signal.aborted) error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function login() {
  if (busy.value) return
  busy.value = true
  const value = password.value
  password.value = ''
  try {
    await adapter.login({ username: username.value.trim(), password: value, remember: remember.value })
    await loadIdentity()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
async function logout() {
  if (busy.value) return
  auth.value = null
  busy.value = true
  try {
    await adapter.logout()
  } catch (e) {
    error.value = (e as Error).message
  }
  await loadIdentity()
}
function expired() {
  auth.value = null
  void loadIdentity()
}
onMounted(loadIdentity)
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
    @logout="logout"
  />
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
        @changed="loadIdentity"
        @logout="logout"
        @expired="expired"
      />
      <form v-else-if="auth && !auth.authenticated" @submit.prevent="login">
        <template v-if="auth.method !== 'ssh'">
          <label v-if="auth.method === 'password'"
            >用户名<input v-model="username" autocomplete="username" required
          /></label>
          <label
            >密码<input v-model="password" type="password" autocomplete="current-password" required
          /></label>
          <RememberLogin v-model="remember" />
        </template>
        <button class="primary" :disabled="busy">
          {{ auth.method === 'ssh' ? '验证 SSH 通道' : '登录' }}
        </button>
      </form>
      <button v-else class="outline" :disabled="busy" @click="loadIdentity">重新读取登录状态</button>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </section>
  </div>
</template>
