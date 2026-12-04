<script setup lang="ts">
import CentralSessions from './CentralSessions.vue'
import CentralIdentityDialog from './CentralIdentityDialog.vue'
import { useCentralIdentity } from './centralScope'
import { usePromptLibrary } from './promptLibrary'
import EnvironmentConnection from './EnvironmentConnection.vue'
import EnvironmentEnrollment from './EnvironmentEnrollment.vue'
import RememberLogin from './RememberLogin.vue'
import PasswordChangeForm from './PasswordChangeForm.vue'
import AccountMenu from './AccountMenu.vue'
import AccountProfile from './AccountProfile.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { loadAppearance, saveAppearance, type Appearance } from './appearance'
import {
  ApiError,
  bindRecentConfirmation,
  IdentityConfirmationCancelled,
  request,
  READ_CONNECTION_LOST,
  confirmReadConnection,
  isTransientReadError,
  resetReadConnection,
} from './api'
import type { components } from './generated-central-api'
type Schema<T extends keyof components['schemas']> = components['schemas'][T]
type Session = Schema<'SessionView'>
const themeMode = ref<Appearance['theme']>(loadAppearance().theme)
const systemTheme = window.matchMedia('(prefers-color-scheme: dark)')
const themeNames = { system: '跟随系统', light: '浅色', dark: '深色' }
function applyTheme() {
  document.documentElement.dataset.theme =
    themeMode.value === 'system' ? (systemTheme.matches ? 'dark' : 'light') : themeMode.value
  saveAppearance({ ...loadAppearance(), theme: themeMode.value })
}
function changeTheme() {
  themeMode.value = themeMode.value === 'system' ? 'light' : themeMode.value === 'light' ? 'dark' : 'system'
}
watch(themeMode, applyTheme, { immediate: true })
systemTheme.addEventListener('change', applyTheme)
onBeforeUnmount(() => systemTheme.removeEventListener('change', applyTheme))
const railExpanded = ref(loadAppearance().railExpanded)
watch(railExpanded, (value) => saveAppearance({ ...loadAppearance(), railExpanded: value }))
const sessionsPane = ref<InstanceType<typeof CentralSessions> | null>(null)
function updateViewport() {
  const vp = window.visualViewport
  const root = document.documentElement
  if (innerWidth <= 760 && vp && Math.abs(vp.scale - 1) < 0.01 && vp.height > 0) {
    root.style.setProperty('--central-height', Math.round(vp.height) + 'px')
    root.style.setProperty('--central-top', Math.max(0, Math.round(vp.offsetTop)) + 'px')
  } else {
    root.style.removeProperty('--central-height')
    root.style.removeProperty('--central-top')
  }
}
const identity = useCentralIdentity()
const { session, generation, workspaceKey } = identity
const promptLibrary = usePromptLibrary(
  '/api/v2/prompts',
  computed(() =>
    session.value?.authenticated && !session.value.mustChangePassword ? workspaceKey.value : null,
  ),
)
const loading = ref(true),
  busy = ref(false),
  error = ref('')
const identityPrompt = ref<{ action: string; resolve: (ok: boolean) => void } | null>(null)
function settleIdentity(ok: boolean) {
  const pending = identityPrompt.value
  identityPrompt.value = null
  if (ok && session.value) session.value.needsConfirmation = false
  pending?.resolve(ok)
}
function askIdentity(path: string, method: string) {
  if (!session.value?.authenticated || identityPrompt.value) return Promise.resolve(false)
  const action =
    path === '/api/v2/enroll-ssh' || path === '/api/v2/environment-requests'
      ? '添加运行环境'
      : path.endsWith('/connect')
        ? '连接运行环境'
        : path.startsWith('/api/v2/admin/')
          ? '管理 Web 用户'
          : path.startsWith('/api/v2/devices/')
            ? '管理登录设备'
            : method === 'DELETE'
              ? '移除授权'
              : '更新运行环境配置'
  return new Promise<boolean>((resolve) => {
    identityPrompt.value = { action, resolve }
  })
}
bindRecentConfirmation(askIdentity)
const connectionNotice = ref('')
const showPasswordChange = ref(false)
const showAccountProfile = ref(false)
let identityRetry = false
let checking = false
function readLost() {
  connectionNotice.value = '连接异常，正在自动重连…'
  identityRetry = true
}
function readRestored() {
  connectionNotice.value = ''
  identityRetry = false
  confirmReadConnection()
}
const username = ref('admin'),
  password = ref(''),
  remember = ref(true)
const newUsername = ref(''),
  newPassword = ref('')
const targets = ref<Schema<'TargetView'>[]>([]),
  devices = ref<Schema<'DeviceView'>[]>([]),
  users = ref<Schema<'UserView'>[]>([])
const tab = ref<'targets' | 'devices' | 'users' | 'threads'>('targets')
const notificationRef = ref<{ target: string; thread: string | null } | null>(null)
function notificationMessage(event: MessageEvent) {
  const data = event.data
  if (
    data?.type !== 'open-thread' ||
    typeof data.targetId !== 'string' ||
    !data.targetId ||
    data.targetId.length > 128
  )
    return
  notificationRef.value = {
    target: data.targetId,
    thread: typeof data.threadId === 'string' && data.threadId.length <= 128 ? data.threadId : null,
  }
  if (session.value?.authenticated && !session.value.mustChangePassword) tab.value = 'threads'
}
function readNotificationLink() {
  const params = new URLSearchParams(location.hash.slice(1))
  const target = params.get('target')
  if (target && target.length <= 128) {
    const thread = params.get('thread')
    notificationRef.value = { target, thread: thread && thread.length <= 128 ? thread : null }
    history.replaceState(history.state, '', location.pathname + location.search)
  }
}

const admin = computed(() => session.value?.user?.platformRole === 'admin')
const accountName = computed(() => session.value?.user?.username ?? '当前账户')
const accountRole = computed(() => (admin.value ? '平台管理员' : '普通用户'))
function openProfilePassword() {
  showAccountProfile.value = false
  showPasswordChange.value = true
}
function openProfileDevices() {
  showAccountProfile.value = false
  void select('devices')
}

function clearSession() {
  identity.clear()
  showPasswordChange.value = false
  showAccountProfile.value = false
  targets.value = []
  devices.value = []
  users.value = []
  password.value = ''
  settleIdentity(false)
  newPassword.value = ''
  newUsername.value = ''
  tab.value = 'targets'
  connectionNotice.value = ''
  identityRetry = false
  resetReadConnection()
}
function failure(e: unknown, started: number) {
  if (started !== generation.value || e instanceof IdentityConfirmationCancelled) return
  if (e instanceof ApiError && e.status === 401) clearSession()
  error.value = e instanceof Error ? e.message : '请求失败'
}
async function loadTab(): Promise<boolean> {
  if (!session.value?.authenticated || session.value.mustChangePassword) return false
  const started = generation.value
  const chosenTab = tab.value
  const expectedUser = session.value.user?.id,
    expectedDevice = session.value.deviceId
  async function stillAuthorized() {
    if (started !== generation.value || chosenTab !== tab.value) return false
    if (connectionNotice.value) {
      // A retried response might have crossed a cookie/identity change in
      // another browser tab; recheck the Web identity before using its data.
      const actual = await request<Session>('/api/v2/auth/session')
      if (started !== generation.value || chosenTab !== tab.value) return false
      if (!actual.authenticated || actual.user?.id !== expectedUser || actual.deviceId !== expectedDevice) {
        clearSession()
        error.value = '登录身份已变化，请重新确认。'
        return false
      }
    }
    return started === generation.value && chosenTab === tab.value
  }
  try {
    if (tab.value === 'targets') {
      const result = await request<Schema<'TargetList'>>('/api/v2/targets')
      if (!(await stillAuthorized())) return false
      targets.value = result.items
    } else if (tab.value === 'devices') {
      const result = await request<Schema<'DevicesView'>>('/api/v2/devices')
      if (!(await stillAuthorized())) return false
      devices.value = result.items
    } else if (tab.value === 'users' && admin.value) {
      const result = await request<Schema<'UserList'>>('/api/v2/admin/users')
      if (!(await stillAuthorized())) return false
      users.value = result.items
    }
    return started === generation.value
  } catch (e) {
    if (started === generation.value && isTransientReadError(e)) readLost()
    else failure(e, started)
    return false
  }
}
async function loadSession() {
  const started = generation.value
  try {
    const value = await request<Session>('/api/v2/auth/session')
    if (started !== generation.value) return
    identity.accept(value)
    if (value.authenticated && !value.mustChangePassword && notificationRef.value) tab.value = 'threads'
    if (!value.authenticated || value.mustChangePassword || (await loadTab())) readRestored()
  } catch (e) {
    if (started === generation.value && isTransientReadError(e)) readLost()
    else failure(e, started)
  } finally {
    loading.value = false
  }
}
async function login() {
  if (busy.value || !username.value.trim() || !password.value) return
  busy.value = true
  error.value = ''
  const entered = password.value
  password.value = ''
  clearSession()
  const started = generation.value
  try {
    await request('/api/v2/auth/login', {
      username: username.value.trim(),
      password: entered,
      remember: remember.value,
    })
    await loadSession()
  } catch (e) {
    failure(e, started)
  } finally {
    busy.value = false
  }
}
async function passwordChanged() {
  clearSession()
  loading.value = true
  await loadSession()
}
async function logout() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await request('/api/v2/auth/logout', {})
    notificationRef.value = null
    clearSession()
  } catch (e) {
    clearSession()
    error.value = '退出结果未确认，请检查连接后重试。'
  } finally {
    busy.value = false
  }
}
async function select(value: typeof tab.value) {
  if (value === 'users' && !admin.value) return
  tab.value = value
  error.value = ''
  await loadTab()
}
async function createUser() {
  if (!admin.value || busy.value || newPassword.value.length < 12) return
  const started = generation.value
  const secret = newPassword.value
  newPassword.value = ''
  busy.value = true
  error.value = ''
  try {
    await request('/api/v2/admin/users', { username: newUsername.value.trim(), password: secret })
    if (started === generation.value) {
      newUsername.value = ''
      await loadTab()
    }
  } catch (e) {
    failure(e, started)
  } finally {
    busy.value = false
  }
}
async function changeUser(user: Schema<'UserView'>) {
  if (!admin.value || busy.value || user.platformRole === 'admin') return
  if (!window.confirm(user.enabled ? '禁用此账号并撤销其登录设备？' : '重新启用此账号？')) return
  const started = generation.value
  busy.value = true
  error.value = ''
  try {
    await request('/api/v2/admin/users/' + encodeURIComponent(user.id), { enabled: !user.enabled }, 'PATCH')
    if (started === generation.value) await loadTab()
  } catch (e) {
    failure(e, started)
  } finally {
    busy.value = false
  }
}
async function revoke(device: Schema<'DeviceView'>) {
  if (busy.value || !window.confirm('撤销此浏览器设备的访问授权？')) return
  const started = generation.value
  busy.value = true
  error.value = ''
  try {
    await request('/api/v2/devices/' + encodeURIComponent(device.id), undefined, 'DELETE')
    if (started === generation.value) {
      if (device.id === session.value?.deviceId) clearSession()
      else await loadTab()
    }
  } catch (e) {
    failure(e, started)
  } finally {
    busy.value = false
  }
}
let sessionTimer: number | undefined
async function checkIdentity() {
  if (busy.value || checking || (!session.value?.authenticated && !identityRetry)) return
  checking = true
  const started = generation.value
  try {
    if (!session.value?.authenticated) {
      await loadSession()
      return
    }
    const next = await request<Session>('/api/v2/auth/session')
    if (started !== generation.value) return
    if (
      !next.authenticated ||
      next.user?.id !== session.value?.user?.id ||
      next.deviceId !== session.value?.deviceId
    ) {
      clearSession()
      error.value = '登录身份已变化，请重新确认。'
    } else {
      session.value.needsConfirmation = next.needsConfirmation
      session.value.mustChangePassword = next.mustChangePassword
      if (
        (connectionNotice.value || tab.value === 'targets') &&
        (await loadTab()) &&
        started === generation.value
      )
        readRestored()
    }
  } catch (e) {
    if (started === generation.value && isTransientReadError(e)) readLost()
    else if (e instanceof ApiError && e.status === 401) failure(e, started)
  } finally {
    checking = false
  }
}
onMounted(() => {
  readNotificationLink()
  updateViewport()
  window.addEventListener('resize', updateViewport)
  window.visualViewport?.addEventListener('resize', updateViewport)
  window.visualViewport?.addEventListener('scroll', updateViewport)
  navigator.serviceWorker?.addEventListener('message', notificationMessage)
  window.addEventListener(READ_CONNECTION_LOST, readLost)
  window.addEventListener('online', checkIdentity)
  checking = true
  void loadSession().finally(() => {
    checking = false
  })
  sessionTimer = window.setInterval(() => void checkIdentity(), 5000)
})
onBeforeUnmount(() => {
  window.removeEventListener('resize', updateViewport)
  window.visualViewport?.removeEventListener('resize', updateViewport)
  window.visualViewport?.removeEventListener('scroll', updateViewport)
  document.documentElement.style.removeProperty('--central-height')
  document.documentElement.style.removeProperty('--central-top')
  navigator.serviceWorker?.removeEventListener('message', notificationMessage)
  settleIdentity(false)
  bindRecentConfirmation(null)
  identity.invalidate()
  clearInterval(sessionTimer)
  window.removeEventListener(READ_CONNECTION_LOST, readLost)
  window.removeEventListener('online', checkIdentity)
})
</script>
<template>
  <div v-if="loading || !session?.authenticated" class="login-shell">
    <section class="login-card">
      <div class="login-brand">
        <div class="brandmark">&gt;_</div>
        <div><strong>Codex RC</strong><small>CENTRAL WORKSPACE</small></div>
      </div>
      <h1>{{ loading ? '正在连接工作台' : '登录中心服务' }}</h1>
      <p class="muted">使用独立 RC 用户账号管理自己的运行环境。此登录不接收 SSH 密码或密钥。</p>
      <form v-if="!loading" @submit.prevent="login">
        <label for="central-user">用户名</label
        ><input id="central-user" v-model="username" autocomplete="username" maxlength="40" required />
        <label for="central-password">密码</label
        ><input
          id="central-password"
          v-model="password"
          type="password"
          autocomplete="current-password"
          maxlength="256"
          required
        />
        <RememberLogin v-model="remember" />
        <button class="primary" :disabled="busy || !username.trim() || !password">
          {{ busy ? '登录中…' : '进入工作台' }}
        </button>
      </form>
      <p v-if="connectionNotice" class="muted" role="status">{{ connectionNotice }}</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </section>
  </div>
  <div v-else-if="session?.mustChangePassword" class="login-shell">
    <section class="login-card">
      <h1>设置新密码</h1>
      <PasswordChangeForm
        endpoint="/api/v2/auth/password"
        :initial="true"
        @changed="passwordChanged"
        @logout="logout"
        @expired="clearSession"
      />
    </section>
  </div>
  <main
    v-else
    class="central-shell"
    :class="{
      'central-rail-expanded': railExpanded,
      'central-chat-workspace': tab === 'threads',
    }"
  >
    <header class="central-header">
      <div class="brandmark">&gt;_</div>
      <div>
        <strong>Codex RC</strong>
        <p class="muted small">中心服务 · {{ session.workspace?.label }}</p>
      </div>
      <span class="central-header-spacer" aria-hidden="true"></span>
      <button
        class="outline central-theme-toggle"
        type="button"
        aria-label="切换界面主题"
        :title="'当前主题：' + themeNames[themeMode]"
        @click="changeTheme"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <circle cx="12" cy="12" r="8" />
          <path d="M12 4a8 8 0 0 1 0 16Z" fill="currentColor" />
        </svg>
        <span>主题</span>
      </button>
      <AccountMenu
        :name="accountName"
        :role-label="accountRole"
        variant="header"
        :disabled="busy"
        @profile="showAccountProfile = true"
        @logout="logout"
      />
    </header>
    <CentralIdentityDialog
      v-if="identityPrompt"
      :username="accountName"
      :action="identityPrompt.action"
      @confirmed="settleIdentity(true)"
      @cancel="settleIdentity(false)"
      @expired="clearSession"
    />
    <AccountProfile
      v-if="showAccountProfile"
      :name="accountName"
      :role-label="accountRole"
      auth-label="Web 密码认证"
      mode-label="中心服务"
      :workspace="session.workspace?.label"
      :can-change-password="true"
      :can-devices="true"
      devices-label="可信设备"
      @close="showAccountProfile = false"
      @password="openProfilePassword"
      @devices="openProfileDevices"
    />
    <div v-if="showPasswordChange" class="modal-scrim" @click.self="showPasswordChange = false">
      <section class="dialog" role="dialog" aria-modal="true" aria-label="修改密码">
        <header class="dialog-header">
          <h2>修改密码</h2>
          <button class="dialog-close icon-btn" title="关闭" @click="showPasswordChange = false">×</button>
        </header>
        <div class="dialog-body">
          <PasswordChangeForm
            endpoint="/api/v2/auth/password"
            :initial="false"
            @changed="passwordChanged"
            @cancel="showPasswordChange = false"
            @expired="clearSession"
          />
        </div>
      </section>
    </div>
    <nav class="central-nav" aria-label="中心工作台">
      <button
        v-if="tab === 'threads'"
        type="button"
        class="outline central-create-action"
        aria-label="新建会话"
        title="新建会话"
        :disabled="!sessionsPane?.canCreateSession || busy"
        @click="sessionsPane?.openCreateSession($event)"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
          <path d="M12 5v14M5 12h14" stroke-linecap="round" /></svg
        ><span class="rail-label">新建会话</span>
      </button>
      <button
        class="outline"
        aria-label="运行环境"
        title="运行环境"
        :aria-pressed="tab === 'targets'"
        @click="select('targets')"
      >
        <span aria-hidden="true">▣</span><span class="rail-label">运行环境</span>
      </button>
      <button
        v-if="targets.some((t) => t.manageable)"
        class="outline"
        aria-label="会话"
        title="会话"
        :aria-pressed="tab === 'threads'"
        @click="select('threads')"
      >
        <span aria-hidden="true">▤</span><span class="rail-label">会话</span>
      </button>
      <button
        class="outline"
        aria-label="可信设备"
        title="可信设备"
        :aria-pressed="tab === 'devices'"
        @click="select('devices')"
      >
        <span aria-hidden="true">◇</span><span class="rail-label">可信设备</span>
      </button>
      <button
        v-if="admin"
        class="outline"
        aria-label="用户管理"
        title="用户管理"
        :aria-pressed="tab === 'users'"
        @click="select('users')"
      >
        <span aria-hidden="true">♙</span><span class="rail-label">用户管理</span>
      </button>
      <button
        class="outline central-rail-toggle"
        :aria-expanded="railExpanded"
        :aria-label="railExpanded ? '收起侧栏' : '展开侧栏'"
        :title="railExpanded ? '收起侧栏' : '展开侧栏'"
        @click="railExpanded = !railExpanded"
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
          <rect x="3" y="4" width="18" height="16" rx="3" />
          <path d="M9 4v16" />
          <path
            :d="railExpanded ? 'm16 9-3 3 3 3' : 'm13 9 3 3-3 3'"
            stroke-linecap="round"
            stroke-linejoin="round"
          />
        </svg>
        <span class="rail-label">{{ railExpanded ? '收起侧栏' : '展开侧栏' }}</span>
      </button>
    </nav>
    <section class="central-content" :class="{ 'central-thread-content': tab === 'threads' }">
      <p v-if="connectionNotice" class="muted" role="status">{{ connectionNotice }}</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <template v-if="tab === 'targets'">
        <div class="environment-page-head">
          <div>
            <h2>运行环境</h2>
            <p class="muted small">通过 SSH 连接 Linux 服务器，管理该用户的 Codex 会话。</p>
          </div>
          <span class="environment-count"
            >{{ targets.filter((t) => t.connectionState === 'online').length }} 台已连接 /
            {{ targets.length }} 台环境</span
          >
        </div>
        <EnvironmentEnrollment
          :key="session.deviceId ?? ''"
          @changed="loadTab"
          @fail="failure($event, generation)"
        />
        <section v-if="targets.length" class="environment-list" aria-label="已登记环境">
          <h3>我的运行环境</h3>
          <article v-for="target in targets" :key="target.id" class="environment-card">
            <div class="environment-card-title">
              <div class="environment-icon" aria-hidden="true">&gt;_</div>
              <div class="environment-card-name">
                <strong>{{ target.label }}</strong>
                <p class="muted small">{{ target.kind === 'ssh' ? 'SSH 远程环境' : '本机环境' }}</p>
              </div>
              <span
                class="environment-badge"
                :data-state="target.status === 'disabled' ? 'disabled' : target.connectionState || 'offline'"
              >
                {{
                  target.status === 'disabled'
                    ? '已停用'
                    : !target.manageable
                      ? '待配置'
                      : { online: '已连接', connecting: '验证中', failed: '连接失败', offline: '未连接' }[
                          target.connectionState || 'offline'
                        ]
                }}
              </span>
            </div>
            <div class="environment-card-actions">
              <button v-if="target.connectionState === 'online'" class="primary" @click="select('threads')">
                查看会话
              </button>
              <EnvironmentConnection
                v-if="target.manageable"
                :target="target"
                @changed="loadTab"
                @fail="failure($event, generation)"
              />
            </div>
          </article>
        </section>
        <div v-else class="central-empty environment-empty">
          <div aria-hidden="true" class="environment-empty-icon">&gt;_</div>
          <strong>还没有运行环境</strong>
          <p class="muted small">添加服务器并通过 SSH 验证后，即可在会话页统一管理 Codex。</p>
        </div>
      </template>
      <CentralSessions
        ref="sessionsPane"
        :key="workspaceKey ?? generation"
        :template-library="promptLibrary"
        :device-id="session.deviceId ?? ''"
        :open-ref="notificationRef"
        @opened="notificationRef = null"
        v-else-if="tab === 'threads'"
        @fail="failure($event, generation)"
      />
      <template v-else-if="tab === 'devices'">
        <h2>可信设备</h2>
        <p class="muted small">撤销设备需要最近登录确认，不会影响 Codex 运行中的任务。</p>
        <div v-for="device in devices" :key="device.id" class="central-row">
          <div>
            <strong>浏览器设备</strong>
            <p class="muted small">
              {{ device.id === session.deviceId ? '当前设备' : device.active ? '已登录' : '已过期' }} ·
              {{ new Date(device.createdAt * 1000).toLocaleString() }}
            </p>
          </div>
          <button class="outline" :disabled="busy" @click="revoke(device)">撤销</button>
        </div>
      </template>
      <template v-else-if="tab === 'users' && admin">
        <h2>用户管理</h2>
        <p class="muted small">平台管理权限不包含其他用户的运行环境或会话访问权。</p>
        <div v-for="user in users" :key="user.id" class="central-row">
          <div>
            <strong>{{ user.username }}</strong>
            <p class="muted small">
              {{ user.platformRole === 'admin' ? '平台管理员' : '普通用户' }} ·
              {{ user.enabled ? '已启用' : '已禁用' }}
            </p>
          </div>
          <button
            v-if="user.platformRole !== 'admin'"
            class="outline"
            :disabled="busy"
            @click="changeUser(user)"
          >
            {{ user.enabled ? '禁用' : '启用' }}
          </button>
        </div>
        <form class="central-form" @submit.prevent="createUser">
          <h3>创建普通用户</h3>
          <label for="new-user">用户名</label
          ><input id="new-user" v-model="newUsername" autocomplete="off" required maxlength="40" />
          <label for="new-password">初始密码</label
          ><input
            id="new-password"
            v-model="newPassword"
            type="password"
            autocomplete="new-password"
            required
            minlength="12"
            maxlength="256"
          />
          <button class="primary" :disabled="busy || !newUsername.trim() || newPassword.length < 12">
            创建用户
          </button>
        </form>
      </template>
    </section>
  </main>
</template>
<style scoped>
.central-shell {
  min-height: 100vh;
  background: var(--surface);
  color: var(--text);
  padding: 20px;
  display: grid;
  align-content: start;
  gap: 16px;
}
.central-header {
  display: flex;
  gap: 10px;
  align-items: center;
  flex-wrap: wrap;
  padding: 12px;
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
}
.central-header-spacer {
  flex: 1;
}
.central-nav {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.central-nav button[aria-pressed='true'] {
  background: var(--accent-bg);
  color: var(--accent);
}
.central-content {
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px;
  display: grid;
  gap: 12px;
  min-width: 0;
  max-width: 900px;
  width: 100%;
  margin: 0 auto;
}
.central-empty {
  padding: 30px 0;
  text-align: center;
}
.central-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}
.central-form {
  display: grid;
  gap: 8px;
  max-width: 380px;
}
.central-form input {
  width: 100%;
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--surface-soft);
}
@media (max-width: 760px) {
  .central-shell {
    padding: 10px;
  }
  .central-header,
  .central-content {
    padding: 12px;
  }
  .central-nav button {
    min-height: 44px;
  }
}
/* The workspace has its own bounded scrolling panes; keep the rest of the
   account/settings pages in normal document flow. */
.central-shell {
  grid-template-columns: 52px minmax(0, 1fr);
  gap: 8px;
  padding: 10px;
}
.central-shell.central-rail-expanded {
  grid-template-columns: 152px minmax(0, 1fr);
}
.central-header,
.central-shell > form {
  grid-column: 1/-1;
}
.central-header p {
  margin: 0;
}
.central-nav {
  flex-direction: column;
  align-self: start;
  flex-wrap: nowrap;
  min-width: 0;
}
.central-nav button {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 42px;
  padding: 6px;
  font-size: 14px;
  white-space: nowrap;
}
.central-nav button > span:first-child {
  font-size: 20px;
}
.central-nav .central-create-action {
  color: var(--accent);
  background: var(--accent-bg);
}
.central-create-action svg {
  width: 20px;
  height: 20px;
  flex: none;
}

.central-nav .rail-label {
  display: none;
}
.central-rail-expanded .rail-label {
  display: inline;
}
.central-rail-expanded .central-nav button {
  justify-content: flex-start;
}
.central-content {
  max-width: 1100px;
  align-content: start;
}
.central-chat-workspace {
  height: var(--central-height, 100dvh);
  min-height: 0;
  grid-template-rows: auto minmax(0, 1fr);
  overflow: hidden;
}
.central-thread-content {
  max-width: none;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding: 8px;
  gap: 6px;
  overflow: hidden;
}
.central-thread-content > p {
  margin: 0;
}
@media (min-width: 761px) {
  .central-shell {
    min-height: 100dvh;
    grid-template-rows: auto minmax(0, 1fr);
    align-content: stretch;
  }
  .central-shell:not(.central-chat-workspace) .central-content {
    align-self: start;
  }
  .central-nav {
    align-self: stretch;
    min-height: 0;
    overflow-y: auto;
  }
  .central-shell:not(.central-chat-workspace) .central-nav {
    position: sticky;
    top: 10px;
    max-height: calc(100dvh - 100px);
  }
  .central-nav .central-rail-toggle {
    margin-top: auto;
    flex: none;
  }
}
.central-rail-toggle svg {
  width: 20px;
  height: 20px;
  flex: none;
}
@media (max-width: 760px) {
  .central-shell,
  .central-shell.central-rail-expanded {
    grid-template-columns: minmax(0, 1fr);
    padding: 4px;
    gap: 4px;
  }
  .central-chat-workspace {
    position: fixed;
    inset-inline: 0;
    top: var(--central-top, 0px);
    grid-template-rows: auto auto minmax(0, 1fr);
  }
  .central-header {
    padding: 5px 7px;
    gap: 5px;
    border-radius: 6px;
  }
  .central-header .brandmark {
    display: none;
  }
  .central-header button {
    padding: 4px 6px;
    font-size: 12px;
    min-height: 30px;
  }
  .central-header p {
    display: none;
  }
  .central-nav {
    flex-direction: row;
    gap: 4px;
    overflow: auto;
  }
  .central-nav button {
    flex: 1;
    min-height: 36px;
    padding: 4px;
  }
  .central-nav .rail-label {
    display: inline;
    font-size: 12px;
  }
  .central-nav .central-create-action {
    flex: 0 0 36px;
  }
  .central-nav .central-create-action .rail-label {
    display: none;
  }
  .central-nav .central-rail-toggle {
    display: none;
  }
  .central-content {
    padding: 7px;
  }
}
</style>

<style scoped>
.environment-page-head {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
}
.environment-page-head h2,
.environment-page-head p,
.environment-list h3 {
  margin: 0;
}
.environment-page-head p {
  margin-top: 5px;
}
.environment-count {
  font-size: 12px;
  color: var(--muted);
  padding: 6px 9px;
  background: var(--surface-soft);
  border-radius: 8px;
}
.environment-list {
  display: grid;
  gap: 10px;
}
.environment-list h3 {
  font-size: 15px;
}
.environment-card {
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px;
  display: grid;
  gap: 10px;
  min-width: 0;
}
.environment-card-title {
  display: flex;
  gap: 9px;
  align-items: center;
  min-width: 0;
}
.environment-icon,
.environment-empty-icon {
  display: grid;
  place-items: center;
  background: var(--surface-soft);
  border: 1px solid var(--border);
  border-radius: 10px;
  color: var(--accent);
  flex: 0 0 38px;
  height: 38px;
  font: 700 16px monospace;
}
.environment-card-name {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.environment-card-name p {
  margin: 3px 0 0;
}
.environment-badge {
  font-size: 12px;
  white-space: nowrap;
  border: 1px solid var(--border);
  border-radius: 99px;
  padding: 4px 8px;
  color: var(--muted);
}
.environment-badge::before {
  content: '';
  display: inline-block;
  border-radius: 50%;
  width: 7px;
  height: 7px;
  background: currentColor;
  margin-right: 5px;
}
.environment-badge[data-state='online'] {
  color: var(--chat-diff-add-text);
}
.environment-badge[data-state='connecting'] {
  color: var(--accent);
}
.environment-badge[data-state='failed'] {
  color: var(--chat-diff-del-text);
}
.environment-card-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
  align-items: center;
}
.environment-empty {
  border: 1px dashed var(--border);
  border-radius: 12px;
  padding: 26px 12px;
  display: grid;
  justify-items: center;
  gap: 8px;
}
.environment-empty-icon {
  width: 42px;
}
.environment-empty p {
  margin: 0;
}
@media (max-width: 760px) {
  .environment-card {
    padding: 9px;
  }
  .environment-card-title {
    gap: 7px;
  }
}
</style>
