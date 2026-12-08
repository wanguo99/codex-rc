<script lang="ts">
export type CentralPanel = 'targets' | 'devices' | 'tutorial' | 'users'
</script>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import CentralIdentityDialog from '../CentralIdentityDialog.vue'
import EnvironmentManager from './EnvironmentManager.vue'
import ConnectionTutorial from './ConnectionTutorial.vue'
import { ApiError, bindRecentConfirmation, IdentityConfirmationCancelled, request } from '../api'
import type { components } from '../generated-central-api'
import WorkspacePanel from '../workspace/WorkspacePanel.vue'
import WorkspaceTabs from '../workspace/WorkspaceTabs.vue'
import { copyText } from '../clipboard'
import { invitationLink } from './accountRecovery'
import type { IdentityContext } from '../domain/scope'

type Schema<T extends keyof components['schemas']> = components['schemas'][T]
const props = defineProps<{
  panel: CentralPanel | null
  focusTarget?: string | null
  mobile: boolean
  deviceId: string
  identity: IdentityContext
  identityCurrent: (identity: IdentityContext, signal?: AbortSignal) => boolean
  identityWriteReady: (identity: IdentityContext, signal?: AbortSignal) => boolean
  name: string
  admin: boolean
  accountTickets: boolean
  accountRecovery: boolean
  canOffboard: boolean
  randomPassword: boolean
  verifySensitive: (identity: IdentityContext, signal: AbortSignal) => Promise<boolean>
}>()
const emit = defineEmits<{
  select: [panel: CentralPanel]
  close: []
  expired: []
  changed: []
  view: [target: string]
  locked: [value: boolean]
}>()
const targets = ref<Schema<'TargetView'>[]>([])
const devices = ref<Schema<'DeviceView'>[]>([])
const users = ref<Schema<'UserView'>[]>([])
const userTab = ref<'list' | 'create'>('list')
const userTabs = [
  { id: 'list', label: '用户列表' },
  { id: 'create', label: '创建用户' },
] as const
const tickets = ref<Schema<'TicketView'>[]>([])
const ticketPath = '/api/v2/admin/account-tickets'
const openInvitationPath = '/api/v2/admin/open-invitations'
const visibleTickets = computed(() =>
  tickets.value.filter((ticket) =>
    userTab.value === 'create' ? ticket.purpose === 'invite' : ticket.purpose === 'recovery',
  ),
)
const secret = ref('')
const secretIsLink = ref(false)
const secretExpiry = ref<number | null>(null)
const copied = ref(false)
const resetUser = ref<Schema<'UserView'> | null>(null)
const temporaryPassword = ref('')
const createMode = ref<'manual' | 'random' | 'invite'>('manual')
const createRole = ref<'admin' | 'user'>('user')
const inviteDuration = ref(86400)
const inviteDurations = [
  { seconds: 300, label: '5 分钟' },
  { seconds: 900, label: '15 分钟' },
  { seconds: 3600, label: '1 小时' },
  { seconds: 21600, label: '6 小时' },
  { seconds: 86400, label: '24 小时' },
  { seconds: 259200, label: '3 天' },
  { seconds: 604800, label: '7 天' },
  { seconds: 2592000, label: '30 天' },
]
const username = ref('')
const password = ref('')
const error = ref('')
const loading = ref(false)
const busy = ref(false)
const pending = ref<{ action: string; resolve: (accepted: boolean) => void } | null>(null)
const locked = computed(() => busy.value || !!pending.value)
const lifetime = new AbortController()
let read: AbortController | undefined
const labels = { targets: '连接管理', devices: '可信设备', tutorial: '连接管理', users: '用户管理' }
const tabs = [
  { id: 'targets', label: '运行环境' },
  { id: 'devices', label: '可信设备' },
  { id: 'tutorial', label: '使用教程' },
] as const
const paths = { targets: '/api/v2/targets', devices: '/api/v2/devices', users: '/api/v2/admin/users' }

function actionLabel(path: string, method: string) {
  if (['/api/v2/enroll-ssh', '/api/v2/enroll-windows-ssh', '/api/v2/environment-requests'].includes(path))
    return '添加运行环境'
  if (path.endsWith('/connect')) return '连接运行环境'
  if (path.startsWith('/api/v2/admin/')) return '管理 Web 用户'
  if (path === '/api/v2/auth/recovery-settings') return '设置密码找回方式'
  if (path.startsWith('/api/v2/devices/')) return '管理登录设备'
  return method === 'DELETE' ? '移除授权' : '更新运行环境配置'
}
function settle(accepted: boolean) {
  const current = pending.value
  pending.value = null
  current?.resolve(accepted)
}
bindRecentConfirmation((path, method) => {
  if (lifetime.signal.aborted || pending.value) return Promise.resolve(false)
  return new Promise<boolean>((resolve) => {
    pending.value = { action: actionLabel(path, method), resolve }
  })
})

function failure(value: unknown) {
  if (value instanceof IdentityConfirmationCancelled || lifetime.signal.aborted) return
  if (value instanceof ApiError && value.status === 401) {
    emit('expired')
    return
  }
  error.value = value instanceof Error ? value.message : '运行环境暂不可用。'
}
async function refresh() {
  read?.abort()
  error.value = ''
  const panel = props.panel
  if (!panel || panel === 'tutorial' || (panel === 'users' && !props.admin)) {
    loading.value = false
    return
  }
  const controller = (read = new AbortController())
  const signal = AbortSignal.any([lifetime.signal, controller.signal, AbortSignal.timeout(15000)])
  const identity = props.identity
  const current = () =>
    props.identityCurrent(identity, signal) && panel === props.panel && (panel !== 'users' || props.admin)
  loading.value = true
  try {
    if (!current()) return
    switch (panel) {
      case 'targets': {
        const result = await request<Schema<'TargetList'>>(paths.targets, undefined, 'GET', signal)
        if (current()) targets.value = result.items
        break
      }
      case 'devices': {
        const result = await request<Schema<'DevicesView'>>(paths.devices, undefined, 'GET', signal)
        if (current() && result.currentDeviceId === props.deviceId) devices.value = result.items
        break
      }
      case 'users': {
        const result = await request<Schema<'UserList'>>(paths.users, undefined, 'GET', signal)
        const issued = props.accountTickets
          ? await request<Schema<'TicketList'>>(ticketPath, undefined, 'GET', signal)
          : undefined
        const openInvites = props.accountTickets
          ? await request<Schema<'OpenInvitationList'>>(openInvitationPath, undefined, 'GET', signal)
          : undefined
        if (current()) {
          users.value = result.items
          tickets.value = [
            ...(issued?.items ?? []),
            ...(openInvites?.items ?? []).map((ticket) => ({
              ...ticket,
              username: '',
              purpose: 'invite' as const,
            })),
          ].sort((a, b) => a.expiresAt - b.expiresAt)
        }
        break
      }
    }
  } catch (e) {
    if (!controller.signal.aborted && current()) {
      if (e instanceof ApiError && [403, 404].includes(e.status)) {
        if (panel === 'targets') targets.value = []
        else if (panel === 'devices') devices.value = []
        else {
          users.value = []
          tickets.value = []
          secret.value = ''
        }
      }
      failure(e)
    }
  } finally {
    if (read === controller) loading.value = false
  }
}
async function mutate(work: () => Promise<unknown>, revokeCurrent = false) {
  if (busy.value || !props.panel) return
  busy.value = true
  error.value = ''
  try {
    const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(12000)])
    const identity = props.identity
    if (!props.identityWriteReady(identity, signal)) throw new Error('连接状态待核对，请恢复后重新操作。')
    await work()
    if (!props.identityCurrent(identity, lifetime.signal)) return
    if (revokeCurrent) emit('expired')
    else await refresh()
  } catch (e) {
    failure(e)
  } finally {
    busy.value = false
  }
}
function selectUserTab(tab: 'list' | 'create') {
  if (tab === userTab.value || locked.value) return
  userTab.value = tab
  secret.value = password.value = ''
  startReset(null)
  error.value = ''
}
function clearCredentials() {
  password.value = secret.value = ''
  if (createMode.value === 'invite') createRole.value = 'user'
}
function revokeTicket(id: string) {
  void mutate(async () => {
    await request(ticketPath + '/' + encodeURIComponent(id), undefined, 'DELETE')
    secret.value = ''
  })
}
async function showSecret(value: string, isLink = false, expiresAt: number | null = null) {
  const signal = AbortSignal.any([lifetime.signal, AbortSignal.timeout(10000)])
  const identity = props.identity
  const current = () => props.admin && props.panel === 'users' && props.identityCurrent(identity, signal)
  if (current() && (await props.verifySensitive(identity, signal)) && current()) {
    secret.value = value
    secretIsLink.value = isLink
    secretExpiry.value = expiresAt
    copied.value = false
  }
}
async function issueTicket(name: string, purpose: 'invite' | 'recovery') {
  if (purpose === 'invite' && !name) {
    const result = await request<Schema<'IssuedOpenInvitation'>>(openInvitationPath, {
      expiresInSeconds: inviteDuration.value,
    })
    await showSecret(invitationLink('', result.code), true, result.expiresAt)
    return
  }
  const result = await request<Schema<'IssuedTicket'>>(ticketPath, {
    username: name,
    purpose,
    ...(purpose === 'invite' ? { expiresInSeconds: inviteDuration.value } : {}),
  })
  await showSecret(
    purpose === 'invite' ? invitationLink(result.username, result.code) : result.code,
    purpose === 'invite',
    result.expiresAt,
  )
}
async function shareLink() {
  if (typeof navigator.share !== 'function') {
    copied.value = await copyText(secret.value)
    return
  }
  try {
    await navigator.share({ title: 'Codex RC 注册邀请', url: secret.value })
  } catch (e) {
    if (!(e instanceof Error && e.name === 'AbortError')) copied.value = await copyText(secret.value)
  }
}
function startReset(user: Schema<'UserView'> | null) {
  temporaryPassword.value = ''
  resetUser.value = user
}
async function forceTemporaryPassword() {
  const user = resetUser.value
  const value = temporaryPassword.value
  if (!user || busy.value || value.length < 12) return
  if (!window.confirm(`重设 ${user.username} 的密码并撤销其所有登录设备？`)) return
  temporaryPassword.value = ''
  await mutate(async () => {
    await request(paths.users + '/' + encodeURIComponent(user.id) + '/temporary-password', {
      password: value,
    })
    startReset(null)
  }, user.username === props.name)
}
function recovery(user: Schema<'UserView'>) {
  if (window.confirm('为此账号签发 15 分钟有效的恢复码？'))
    void mutate(() => issueTicket(user.username, 'recovery'))
}
function renameDevice(device: Schema<'DeviceView'>) {
  const name = window.prompt('设备名称', device.name || '')
  if (name?.trim())
    void mutate(() =>
      request(paths.devices + '/' + encodeURIComponent(device.id), { name: name.trim() }, 'PATCH'),
    )
}
async function createUser() {
  const name = username.value.trim()
  const value = password.value
  const role = createMode.value === 'invite' ? 'user' : createRole.value
  if (
    busy.value ||
    !props.admin ||
    userTab.value !== 'create' ||
    (createMode.value !== 'invite' && !name) ||
    (createMode.value === 'manual' && value.length < 12)
  )
    return
  if (
    role === 'admin' &&
    !window.confirm('创建新的平台管理员？该账号可管理 Web 用户，但不会获得他人的运行环境权限。')
  )
    return
  password.value = ''
  await mutate(async () => {
    if (!props.admin || props.panel !== 'users') return
    secret.value = ''
    if (createMode.value === 'invite') await issueTicket(name, 'invite')
    else if (createMode.value === 'random') {
      const result = await request<Schema<'GeneratedUser'>>(paths.users + '/generated', {
        username: name,
        platformRole: role,
      })
      await showSecret(result.initialPassword)
    } else await request(paths.users, { username: name, password: value, platformRole: role })
    username.value = ''
    createRole.value = 'user'
  })
}
function hasOtherReadyAdmin(user: Schema<'UserView'>) {
  return users.value.some(
    (other) =>
      other.id !== user.id && other.enabled && other.platformRole === 'admin' && !other.mustChangePassword,
  )
}
function canDisruptAccount(user: Schema<'UserView'>) {
  return user.platformRole === 'user' || hasOtherReadyAdmin(user)
}
function canToggleAccount(user: Schema<'UserView'>) {
  return !user.departed && (!user.enabled || canDisruptAccount(user))
}
function canDeleteAccount(user: Schema<'UserView'>) {
  return props.canOffboard && !user.departed && canDisruptAccount(user)
}
function canResetAccount(user: Schema<'UserView'>) {
  return props.accountRecovery && user.enabled && !user.departed && canDisruptAccount(user)
}
function canIssueRecovery(user: Schema<'UserView'>) {
  return props.accountTickets && user.enabled && !user.departed && user.platformRole === 'user'
}
function offboard(user: Schema<'UserView'>) {
  if (!canDeleteAccount(user)) return
  if (
    window.prompt(
      '删除账号将永久关闭账号、撤销设备与环境授权并移除已保存的目标凭据，不删除 Codex 会话历史。输入用户名确认。',
    ) !== user.username
  )
    return
  void mutate(
    () => request(paths.users + '/' + encodeURIComponent(user.id) + '/offboard', {}),
    user.username === props.name,
  )
}
function canChangeRole(user: Schema<'UserView'>) {
  if (user.departed || !user.enabled) return false
  if (user.platformRole === 'user') return !user.mustChangePassword
  return hasOtherReadyAdmin(user)
}
function selectUserAction(user: Schema<'UserView'>, event: Event) {
  const select = event.currentTarget as HTMLSelectElement
  const action = select.value
  select.value = ''
  if (locked.value || !props.admin || user.departed) return
  switch (action) {
    case 'toggle':
      if (canToggleAccount(user)) changeUser(user)
      break
    case 'delete':
      if (canDeleteAccount(user)) offboard(user)
      break
    case 'recovery':
      if (canIssueRecovery(user)) recovery(user)
      break
    case 'reset':
      if (canResetAccount(user)) startReset(user)
      break
  }
}
function changeRole(user: Schema<'UserView'>, event: Event) {
  const select = event.currentTarget as HTMLSelectElement
  const role = select.value
  // Keep the server-confirmed role visible until a successful refresh. A
  // cancelled confirmation or rejected update must not look like success.
  select.value = user.platformRole
  if (
    busy.value ||
    !props.admin ||
    !canChangeRole(user) ||
    (role !== 'admin' && role !== 'user') ||
    role === user.platformRole
  )
    return
  const label = role === 'admin' ? '平台管理员' : '普通用户'
  if (
    !window.confirm(
      `将 ${user.username} 设为${label}？该账号需重新登录和设置找回方式，原邀请及恢复码将失效；运行环境归属不变。`,
    )
  )
    return
  void mutate(
    () => request(paths.users + '/' + encodeURIComponent(user.id) + '/role', { platformRole: role }, 'PATCH'),
    user.username === props.name,
  )
}
function changeUser(user: Schema<'UserView'>) {
  if (busy.value || !props.admin || !canToggleAccount(user)) return
  if (!window.confirm(user.enabled ? '禁用此账号并撤销其登录设备？' : '重新启用此账号？')) return
  void mutate(
    () => {
      if (!props.admin || props.panel !== 'users') return Promise.resolve()
      return request(paths.users + '/' + encodeURIComponent(user.id), { enabled: !user.enabled }, 'PATCH')
    },
    user.enabled && user.username === props.name,
  )
}
function revoke(device: Schema<'DeviceView'>) {
  if (busy.value || !window.confirm('撤销此浏览器设备的访问授权？')) return
  void mutate(
    () => request(paths.devices + '/' + encodeURIComponent(device.id), undefined, 'DELETE'),
    device.id === props.deviceId,
  )
}
function environmentChanged() {
  void refresh()
  emit('changed')
}
function environmentStatus(value: Schema<'ConnectionStatus'>) {
  targets.value = targets.value.map((target) =>
    target.id === value.targetId
      ? { ...target, connectionState: value.state, lastVerifiedAt: value.lastVerifiedAt }
      : target,
  )
  environmentChanged()
}
function environmentFailure(value: unknown) {
  if (value instanceof ApiError && value.status === 404) environmentChanged()
  else failure(value)
}
function close() {
  if (!locked.value) emit('close')
}
watch(locked, (value) => emit('locked', value), { flush: 'sync' })
watch(
  () => [props.panel, props.admin],
  () => {
    targets.value = []
    devices.value = []
    users.value = []
    tickets.value = []
    secret.value = ''
    startReset(null)
    userTab.value = 'list'
    createMode.value = props.randomPassword ? 'random' : 'manual'
    createRole.value = 'user'
    inviteDuration.value = 86400
    username.value = password.value = ''
    settle(false)
    void refresh()
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  lifetime.abort()
  settle(false)
  bindRecentConfirmation(null)
})
</script>

<template>
  <WorkspacePanel
    v-if="panel && (panel !== 'users' || admin)"
    :title="labels[panel]"
    close-label="关闭管理面板"
    :mobile="mobile"
    :busy="locked"
    :blocked="!!pending"
    @close="close"
  >
    <template #tabs>
      <WorkspaceTabs
        v-if="panel !== 'users'"
        label="中心管理"
        :tabs="tabs"
        :active="panel"
        controls="workspace-central-tools"
        :disabled="locked"
        @select="emit('select', $event)"
      />
      <WorkspaceTabs
        v-else
        label="用户管理"
        :tabs="userTabs"
        :active="userTab"
        controls="workspace-central-tools"
        :disabled="locked"
        @select="selectUserTab"
      />
    </template>
    <div
      id="workspace-central-tools"
      class="central-tools-body"
      role="tabpanel"
      :aria-labelledby="'workspace-central-tools-tab-' + (panel === 'users' ? userTab : panel)"
    >
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="loading" class="muted" role="status">正在读取…</p>
      <EnvironmentManager
        v-if="panel === 'targets'"
        :targets="targets"
        :loading="loading"
        :locked="locked"
        :focus-target="focusTarget"
        @refresh="refresh"
        @changed="environmentChanged"
        @status="environmentStatus"
        @fail="environmentFailure"
        @view="emit('view', $event)"
      />
      <ConnectionTutorial v-else-if="panel === 'tutorial'" />
      <template v-else-if="panel === 'devices'">
        <div class="trusted-devices-heading">
          <div>
            <h3>浏览器登录设备</h3>
            <p class="muted small">管理已授权的网页登录设备，与 SSH 运行环境相互独立。</p>
          </div>
          <button class="outline" type="button" :disabled="loading || locked" @click="refresh">刷新</button>
        </div>
        <p v-if="!loading && !devices.length" class="trusted-devices-empty muted">暂无登录设备。</p>
        <article v-for="device in devices" :key="device.id" class="central-tool-row trusted-device-card">
          <div class="trusted-device-main">
            <span class="trusted-device-icon" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
                <rect x="3" y="4" width="18" height="12" rx="2" />
                <path d="M8 20h8m-4-4v4" stroke-linecap="round" />
              </svg>
            </span>
            <div class="trusted-device-info">
              <div class="trusted-device-title">
                <strong>{{ device.name || '浏览器设备' }}</strong>
                <span class="trusted-device-state" :class="{ online: device.active }">{{
                  device.id === deviceId ? '当前设备' : device.active ? '已登录' : '已过期'
                }}</span>
              </div>
              <p class="muted small">
                最近活动 {{ new Date((device.lastActiveAt ?? device.createdAt) * 1000).toLocaleString() }}
              </p>
            </div>
          </div>
          <div class="central-tool-actions">
            <button v-if="accountTickets" class="outline" :disabled="busy" @click="renameDevice(device)">
              命名
            </button>
            <button class="outline trusted-device-revoke" :disabled="busy" @click="revoke(device)">
              撤销
            </button>
          </div>
        </article>
      </template>
      <template v-else-if="admin">
        <template v-if="userTab === 'list'">
          <p v-if="!loading && !users.length" class="muted">暂无用户。</p>
          <div v-if="users.length" class="central-user-table-wrap">
            <table class="central-user-table">
              <colgroup>
                <col class="user-name-column" />
                <col class="user-role-column" />
                <col />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">用户名</th>
                  <th scope="col">权限</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="user in users" :key="user.id">
                  <th scope="row">
                    <strong>{{ user.username }}</strong>
                    <p class="muted small user-state">
                      {{ user.departed ? '已离职' : user.enabled ? '已启用' : '已禁用' }}
                      <template v-if="user.enabled && user.mustChangePassword"> · 下次登录须改密</template>
                    </p>
                  </th>
                  <td>
                    <select
                      class="user-role-select"
                      :aria-label="user.username + ' 的权限'"
                      :value="user.platformRole"
                      :disabled="locked || !canChangeRole(user)"
                      :title="
                        canChangeRole(user)
                          ? undefined
                          : !user.enabled || user.departed
                            ? '账号未启用'
                            : user.platformRole === 'admin'
                              ? '至少保留一名已完成密码设置的启用管理员'
                              : '该用户须先完成初始密码设置'
                      "
                      @change="changeRole(user, $event)"
                    >
                      <option value="user">普通用户</option>
                      <option value="admin">平台管理员</option>
                    </select>
                  </td>
                  <td>
                    <select
                      class="user-role-select user-action-select"
                      :aria-label="user.username + ' 的操作'"
                      :value="''"
                      :disabled="locked || user.departed"
                      :title="
                        user.platformRole === 'admin' && !hasOtherReadyAdmin(user)
                          ? '至少保留一名已完成密码设置的启用管理员'
                          : undefined
                      "
                      @change="selectUserAction(user, $event)"
                    >
                      <option value="">操作</option>
                      <option value="toggle" :disabled="!canToggleAccount(user)">
                        {{ user.enabled ? '禁用' : '启用' }}
                      </option>
                      <option v-if="canOffboard" value="delete" :disabled="!canDeleteAccount(user)">
                        删除账号
                      </option>
                      <option v-if="accountTickets" value="recovery" :disabled="!canIssueRecovery(user)">
                        签发恢复码
                      </option>
                      <option v-if="accountRecovery" value="reset" :disabled="!canResetAccount(user)">
                        重设临时密码
                      </option>
                    </select>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <form v-if="resetUser" class="central-user-form" @submit.prevent="forceTemporaryPassword">
            <h3>重设 {{ resetUser.username }} 的临时密码</h3>
            <label
              >新临时密码<input
                v-model="temporaryPassword"
                type="password"
                autocomplete="new-password"
                required
                minlength="12"
                maxlength="256"
            /></label>
            <p class="muted small">重设会撤销旧设备登录和找回凭据。用户下次登录必须修改密码。</p>
            <button class="primary" :disabled="busy">重设密码</button>
            <button type="button" class="outline" :disabled="busy" @click="startReset(null)">取消</button>
          </form>
        </template>
        <form v-else class="central-user-form" @submit.prevent="createUser">
          <label
            >用户角色<select
              v-model="createRole"
              :disabled="createMode === 'invite'"
              @change="clearCredentials"
            >
              <option value="user">普通用户</option>
              <option value="admin">平台管理员</option>
            </select></label
          >
          <label v-if="accountTickets"
            >开户方式<select v-model="createMode" @change="clearCredentials">
              <option v-if="!randomPassword" value="manual">指定初始密码</option>
              <option value="random">随机初始密码</option>
              <option value="invite" :disabled="createRole === 'admin'">定向邀请</option>
            </select></label
          >
          <template v-if="createMode === 'invite'">
            <label
              >邀请有效时长<select v-model="inviteDuration">
                <option v-for="duration in inviteDurations" :key="duration.seconds" :value="duration.seconds">
                  {{ duration.label }}
                </option>
              </select></label
            >
            <p class="muted small">邀请仅用于普通账号开户，注册完成后可由管理员调整角色。</p>
          </template>
          <label
            >用户名<input
              v-model="username"
              autocomplete="off"
              :required="createMode !== 'invite'"
              maxlength="40"
              :placeholder="createMode === 'invite' ? '留空则由受邀者自行设置' : '输入用户名'"
          /></label>
          <label v-if="createMode === 'manual'">
            初始密码<input
              v-model="password"
              type="password"
              autocomplete="new-password"
              required
              minlength="12"
              maxlength="256"
            />
          </label>
          <button
            class="primary"
            :disabled="
              busy ||
              (createMode !== 'invite' && !username.trim()) ||
              (createMode === 'manual' && password.length < 12)
            "
          >
            {{ createMode === 'invite' ? '创建邀请' : '创建用户' }}
          </button>
        </form>
        <div v-if="secret" class="central-user-form">
          <label
            >{{ secretIsLink ? '单次注册链接' : '请私下交给该用户（仅显示一次）' }}
            <input readonly :value="secret" @focus="($event.target as HTMLInputElement).select()" />
          </label>
          <p v-if="secretExpiry" class="muted small">
            有效至 {{ new Date(secretExpiry * 1000).toLocaleString() }}
          </p>
          <div class="central-tool-actions">
            <button v-if="secretIsLink" class="outline" @click="shareLink">分享注册链接</button>
            <button
              class="outline"
              @click="
                async () => {
                  copied = await copyText(secret)
                }
              "
            >
              {{ copied ? '已复制' : secretIsLink ? '复制链接' : '复制凭据' }}
            </button>
            <button class="outline" @click="secret = ''">隐藏</button>
          </div>
        </div>
        <h3 v-if="visibleTickets.length">{{ userTab === 'create' ? '待使用邀请' : '待使用恢复码' }}</h3>
        <article v-for="ticket in visibleTickets" :key="ticket.id" class="central-tool-row">
          <div>
            {{ ticket.username || '由受邀者设置用户名' }} ·
            {{ ticket.purpose === 'invite' ? '邀请' : '恢复' }} · 有效至
            {{ new Date(ticket.expiresAt * 1000).toLocaleString() }}
          </div>
          <button class="outline" :disabled="busy" @click="revokeTicket(ticket.id)">撤销凭据</button>
        </article>
      </template>
    </div>
  </WorkspacePanel>
  <CentralIdentityDialog
    v-if="pending"
    :username="name"
    :action="pending.action"
    @confirmed="settle(true)"
    @cancel="settle(false)"
    @expired="emit('expired')"
  />
</template>

<style scoped>
.central-tools-body,
.central-user-form {
  display: grid;
  gap: 12px;
}
.central-tool-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.central-tool-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: var(--surface);
  overflow-wrap: anywhere;
}
.trusted-devices-heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
}
.trusted-devices-heading h3 {
  font-size: 17px;
  margin: 0 0 4px;
}
.trusted-devices-heading > button {
  flex: none;
  min-height: 36px;
}
.trusted-device-card {
  background: var(--panel);
  border-radius: 10px;
}
.trusted-device-main {
  display: flex;
  align-items: center;
  gap: 11px;
  flex: 1 1 190px;
  min-width: 0;
}
.trusted-device-icon {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  flex: none;
  border-radius: 9px;
  color: var(--chat-link);
  background: var(--accent-bg);
  border: 1px solid var(--border);
}
.trusted-device-info {
  min-width: 0;
}
.trusted-device-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px 8px;
}
.trusted-device-title strong {
  font-size: 14px;
}
.trusted-device-state {
  font-size: 11px;
  padding: 3px 7px;
  border-radius: 5px;
  color: var(--muted);
  background: var(--surface-soft);
}
.trusted-device-state.online {
  color: var(--success);
  background: var(--success-bg);
}
.trusted-device-info p {
  margin: 4px 0 0;
}
.trusted-device-revoke {
  color: var(--danger);
  border-color: var(--danger-border);
}
.trusted-devices-empty {
  padding: 20px;
  border: 1px dashed var(--border);
  border-radius: 10px;
  text-align: center;
}
.central-user-table-wrap {
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: 9px;
  overflow: hidden;
}
.central-user-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  text-align: left;
  background: var(--panel);
}
.user-name-column {
  width: 27%;
}
.user-role-column {
  width: 27%;
}
.central-user-table th,
.central-user-table td {
  padding: 9px 10px;
  vertical-align: middle;
  overflow-wrap: anywhere;
}
.central-user-table thead th {
  font-size: 12px;
  color: var(--muted);
  background: var(--chat-table-bg);
  border-bottom: 1px solid var(--border);
}
.central-user-table tbody tr + tr {
  border-top: 1px solid var(--border);
}
.central-user-table tbody tr:hover {
  background: var(--accent-bg);
}
.central-user-table tbody th {
  font-weight: normal;
}
.user-state {
  margin: 4px 0 0;
}
.user-role-select {
  width: 100%;
  min-width: 0;
  padding: 6px 3px;
  font-size: 12px;
}
.user-action-select {
  max-width: 160px;
}
@media (max-width: 520px) {
  .user-name-column {
    width: 29%;
  }
  .user-role-column {
    width: 34%;
  }
  .central-user-table th,
  .central-user-table td {
    padding: 7px 4px;
  }
}
.central-user-form {
  max-width: 360px;
}
.central-user-form label {
  display: grid;
  gap: 4px;
}
.central-user-form input {
  min-width: 0;
  width: 100%;
}
</style>
